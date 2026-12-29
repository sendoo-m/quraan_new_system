import tempfile
from unittest.mock import patch

from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict
from django.test import Client
from django.urls import reverse

from core.tests import BaseData, make_user, years_ago
from accounts.models import User
from students.models import Student
from .media import editor_context, parse_media
from .models import AudioUpload, DailyFollowUp, FollowUpMedia


class AudioUploadTests(BaseData):
    def setUp(self):
        super().setUp()
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.storage = patch.object(AudioUpload._meta.get_field('file'), 'storage', FileSystemStorage(location=self.directory.name))
        self.storage.start()
        self.addCleanup(self.storage.stop)
        self.client.force_login(self.hs)
        self.url = reverse('evaluations:audio_upload')

    def clip(self, name='lesson.wav', content=None):
        # A small container fixture; no microphone or third-party recording is used.
        return SimpleUploadedFile(name, content or b'RIFF' + b'\x00' * 4 + b'WAVEfmt ' + b'\x00' * 16, content_type='audio/wav')

    def upload(self):
        response = self.client.post(self.url, {'file': self.clip()})
        self.assertEqual(response.status_code, 201)
        return response.json()['url']

    def test_upload_works_without_cloudinary_and_is_private(self):
        url = self.upload()
        self.assertEqual(AudioUpload.objects.count(), 1)
        self.assertEqual(AudioUpload.objects.get().owner_id, self.hs.pk)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'audio/wav')
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        response.close()
        self.client.force_login(self.gs2)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_parent_only_hears_recordings_linked_to_their_childs_hall(self):
        url = self.upload()
        followup = DailyFollowUp.objects.create(hall=self.hall, homework='Lesson', created_by=self.hs)
        FollowUpMedia.objects.create(followup=followup, kind='audio', url=url)
        child = Student.objects.create(first_name='Active', last_name='Child', parent=self.parent,
                                       hall=self.hall, status='active', date_of_birth=years_ago(7))
        self.client.force_login(self.parent)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        response.close()
        other_parent = make_user('other-parent', User.ROLE_PARENT)
        self.client.force_login(other_parent)
        self.assertEqual(self.client.get(url).status_code, 404)
        child.status = 'withdrawn'
        child.save()
        self.client.force_login(self.parent)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_parent_cannot_upload_and_csrf_is_enforced(self):
        self.client.force_login(self.parent)
        self.assertEqual(self.client.post(self.url, {'file': self.clip()}).status_code, 403)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.hs)
        self.assertEqual(client.post(self.url, {'file': self.clip()}).status_code, 403)

    def test_size_extension_and_signature_validation(self):
        for file in [self.clip('attack.html'), self.clip(content=b'<html>not audio</html>'),
                     SimpleUploadedFile('huge.wav', b'0' * (15 * 1024 * 1024 + 1))]:
            self.assertEqual(self.client.post(self.url, {'file': file}).status_code, 400)
        self.assertFalse(AudioUpload.objects.exists())

    def test_local_audio_cannot_be_attached_by_an_unrelated_user(self):
        url = self.upload()
        post = QueryDict('', mutable=True)
        post.setlist('media_kind', ['audio'])
        post.setlist('media_url', [url])
        items, errors = parse_media(post, user=self.hs)
        self.assertEqual(len(items), 1)
        self.assertFalse(errors)
        items, errors = parse_media(post, user=self.gs2)
        self.assertFalse(items)
        self.assertTrue(errors)

    def test_local_audio_validates_in_admin_and_editor_json_is_safe(self):
        url = self.upload()
        followup = DailyFollowUp.objects.create(hall=self.hall, homework='Lesson', created_by=self.hs)
        media = FollowUpMedia(followup=followup, kind='audio', url=url, title='</script><script>alert(1)</script>')
        media.full_clean()
        media.save()
        self.assertNotIn('</script>', editor_context(followup)['media_json'])

    def test_audio_editor_is_available_without_cloud_configuration(self):
        response = self.client.get(reverse('evaluations:add_followup'), {'hall': self.hall.pk})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="recBtn"')
        self.assertContains(response, 'id="audFile"')
        self.assertContains(response, 'js/audio-recorder.js')

    def test_audio_byte_ranges_and_head_support_mobile_playback(self):
        url = self.upload()
        response = self.client.get(url, HTTP_RANGE='bytes=0-3')
        self.assertEqual(response.status_code, 206)
        self.assertEqual(b''.join(response.streaming_content), b'RIFF')
        self.assertEqual(response['Accept-Ranges'], 'bytes')
        response.close()
        head = self.client.head(url)
        self.assertEqual(head.status_code, 200)
        self.assertEqual(head.content, b'')
        self.assertEqual(self.client.get(url, HTTP_RANGE='bytes=99999-').status_code, 416)

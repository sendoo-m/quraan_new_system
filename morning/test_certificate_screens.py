from datetime import datetime, time, timedelta

from django.urls import reverse
from django.utils import timezone

from certificates.defaults import THEMES
from certificates.models import CertificateTemplate, CertificateWording, IssuedCertificate
from .models import MonthlyCertificateBatch, ProgramEnrollment
from .services import issue_monthly
from .tests import MorningData


class MorningCertificateScreensTests(MorningData):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.manager)
        self.template = CertificateTemplate.all_objects.create(program_id='morning', name='Morning template', created_by=self.manager)
        self.summer_template = CertificateTemplate.objects.create(name='Summer private template')

    def test_home_reuses_summer_template_with_morning_actions(self):
        response = self.client.get(reverse('morning:certificates:home'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'certificates/home.html')
        self.assertContains(response, self.template.name)
        self.assertNotContains(response, self.summer_template.name)
        for name in ('design', 'issue', 'duplicate', 'publish', 'delete'):
            self.assertContains(response, reverse('morning:certificates:' + name, args=[self.template.pk]))
        self.assertNotContains(response, 'href="' + reverse('certificates:design', args=[self.template.pk]) + '"')
        self.assertContains(response, 'theme-swatch')

    def test_theme_creation_opens_same_designer_without_age_settings(self):
        response = self.client.post(reverse('morning:certificates:create'), {'theme': 'gold', 'name': 'Golden morning', 'orientation': 'portrait'})
        template = CertificateTemplate.all_objects.get(name='Golden morning')
        self.assertRedirects(response, reverse('morning:template_design', args=[template.pk]))
        self.assertEqual(template.program_id, 'morning')
        self.assertEqual(template.orientation, 'portrait')
        self.assertEqual(template.accent_color, THEMES['gold']['accent_color'])
        self.assertEqual(template.signatures[1]['title'], 'المعلم')
        response = self.client.get(response.url)
        self.assertTemplateUsed(response, 'certificates/designer.html')
        self.assertNotContains(response, 'name="min_age"')
        self.assertContains(response, reverse('morning:certificates:home'))

    def test_save_then_issue_opens_shared_issue_screen(self):
        url = reverse('morning:template_design', args=[self.template.pk])
        response = self.client.post(url, {'name': self.template.name, 'then': 'issue'})
        self.assertRedirects(response, reverse('morning:certificates:issue', args=[self.template.pk]))
        response = self.client.get(response.url)
        self.assertTemplateUsed(response, 'certificates/issue.html')
        self.assertTemplateUsed(response, 'morning/monthly_issue.html')
        self.assertTrue(response.context['form'].fields['template'].disabled)

    def test_duplicate_publish_and_delete_draft_do_not_touch_summer(self):
        url = reverse('morning:certificates:duplicate', args=[self.template.pk])
        response = self.client.post(url)
        clone = CertificateTemplate.all_objects.filter(program_id='morning').exclude(pk=self.template.pk).get()
        self.assertRedirects(response, reverse('morning:template_design', args=[clone.pk]))
        self.client.post(reverse('morning:certificates:publish', args=[clone.pk]), {'publish': '1'})
        clone.refresh_from_db()
        self.assertTrue(clone.is_published)
        self.client.post(reverse('morning:certificates:delete', args=[clone.pk]))
        self.assertFalse(CertificateTemplate.all_objects.filter(pk=clone.pk).exists())
        self.assertTrue(CertificateTemplate.objects.filter(pk=self.summer_template.pk).exists())

    def test_issued_month_is_protected_and_keeps_same_print_screen(self):
        child = self.child()
        month = (self.today.replace(day=1)-timedelta(days=1)).replace(day=1)
        ProgramEnrollment.objects.update(started_at=timezone.make_aware(datetime.combine(month, time.min)))
        issue_monthly(self.manager, month, self.template)
        batch = MonthlyCertificateBatch.objects.get()
        response = self.client.get(reverse('morning:certificates:home'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, reverse('morning:certificates:delete', args=[batch.template_id]))
        self.assertEqual(self.client.post(reverse('morning:certificates:delete', args=[batch.template_id])).status_code, 403)
        self.assertEqual(self.client.get(reverse('morning:certificates:design', args=[batch.template_id])).status_code, 403)
        response = self.client.get(reverse('morning:certificates:print_all', args=[batch.template_id]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'certificates/view.html')
        self.client.force_login(self.parent)
        response = self.client.get(reverse('morning:certificates:mine'))
        self.assertTemplateUsed(response, 'certificates/mine.html')
        self.assertContains(response, child.get_full_name())
        self.assertContains(response, reverse('morning:certificates:view', args=[IssuedCertificate.all_objects.get(student=child).pk]))

    def test_certificate_permissions_and_program_boundary(self):
        for name in ('duplicate', 'publish', 'delete', 'print_all', 'design', 'issue'):
            url = reverse('morning:certificates:' + name, args=[self.summer_template.pk])
            response = self.client.post(url) if name in ('duplicate', 'publish', 'delete') else self.client.get(url)
            self.assertEqual(response.status_code, 404)
        for user in (self.teacher, self.parent, self.gs1):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse('morning:certificates:home')).status_code, 403)
            self.assertEqual(self.client.post(reverse('morning:certificates:create'), {'name': 'Forbidden'}).status_code, 403)

    def test_wordings_used_by_summer_cannot_be_deleted_from_morning(self):
        wording = CertificateWording.objects.create(title='Shared', before_name='Before', after_name='After')
        self.summer_template.wording = wording
        self.summer_template.save()
        self.assertEqual(self.client.post(reverse('morning:certificates:wording_delete', args=[wording.pk])).status_code, 403)
        self.assertTrue(CertificateWording.objects.filter(pk=wording.pk).exists())

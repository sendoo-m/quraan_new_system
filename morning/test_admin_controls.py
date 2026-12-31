from datetime import datetime, time, timedelta

from django.urls import reverse
from django.utils import timezone

from attendance.models import StudentAttendance
from certificates.models import CertificateTemplate, IssuedCertificate
from evaluations.models import DailyFollowUp, StudentEvaluation
from .models import MonthlyCertificateBatch, MorningCertificateTarget, ProgramEnrollment
from .services import issue_monthly
from .tests import MorningData


class MorningAdminControlsTests(MorningData):
    def setUp(self):
        super().setUp()
        self.manager.is_staff = True
        self.manager.save()
        self.client.force_login(self.manager)
        self.student = self.child()
        self.template = CertificateTemplate.all_objects.create(program_id='morning', name='Morning design')
        self.summer_template = CertificateTemplate.objects.create(name='Summer design')

    def url(self, model, action='changelist', pk=None):
        return reverse('admin:morning_' + model + '_' + action, args=[pk] if pk else [])

    def issue(self):
        month = (self.today.replace(day=1)-timedelta(days=1)).replace(day=1)
        ProgramEnrollment.objects.filter(program_id='morning').update(started_at=timezone.make_aware(datetime.combine(month, time.min)))
        issue_monthly(self.manager, month, self.template)
        return IssuedCertificate.all_objects.get(program_id='morning')

    def test_morning_admin_lists_and_forms_are_available_to_director(self):
        for model in ('morningattendance', 'morningfollowup', 'morningevaluation', 'morningcertificate',
                      'morningissuedcertificate', 'morningcertificatetarget', 'monthlycertificatedesign',
                      'monthlycertificatebatch', 'monthlyaward', 'placementlog'):
            with self.subTest(model=model):
                self.assertEqual(self.client.get(self.url(model)).status_code, 200)
        for model in ('morningattendance', 'morningfollowup', 'morningevaluation', 'morningcertificate', 'morningcertificatetarget'):
            with self.subTest(add=model):
                self.assertEqual(self.client.get(self.url(model, 'add')).status_code, 200)

    def test_program_boundary_and_normalized_admin_phone_search(self):
        StudentAttendance.objects.create(student=self.pending, hall=self.hall, status='present')
        StudentAttendance.all_objects.create(program_id='morning', student=self.student, hall=self.mhall, status='late')
        response = self.client.get(self.url('morningattendance'), {'q': '٠١٠١١١١٢٢٢٢'})
        self.assertEqual(response.context['cl'].result_count, 1)
        response = self.client.get(self.url('morningcertificate'))
        self.assertContains(response, self.template.name)
        self.assertNotContains(response, self.summer_template.name)
        self.assertEqual(self.client.get(self.url('morningcertificate', 'change', self.summer_template.pk)).status_code, 302)

    def test_attendance_creation_correction_and_duplicate_validation(self):
        url = self.url('morningattendance', 'add')
        data = {'student': self.student.pk, 'date': self.today, 'status': 'late',
            'arrival_time': '07:00:00', 'departure_time': '07:40:00', 'notes': 'Corrected', '_save': 'Save'}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        record = StudentAttendance.all_objects.get(program_id='morning')
        self.assertEqual(record.hall_id, self.mhall.pk)
        self.assertEqual(record.recorded_by_id, self.manager.pk)
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'يوجد سجل لهذا الطالب')
        self.assertEqual(StudentAttendance.all_objects.filter(program_id='morning').count(), 1)
        response = self.client.post(self.url('morningattendance', 'change', record.pk),
            {'status': 'present', 'arrival_time': '06:45:00', 'departure_time': '07:45:00', 'notes': 'Updated', '_save': 'Save'})
        self.assertEqual(response.status_code, 302)
        record.refresh_from_db()
        self.assertEqual(record.status, 'present')

    def test_evaluation_and_followup_can_be_added_and_edited_in_admin(self):
        response = self.client.post(self.url('morningevaluation', 'add'), {'student': self.student.pk,
            'date': self.today, 'memorization_rating': 'good', 'behavior_rating': 'good', 'commitment_rating': 'good',
            'general_notes': 'Director review', '_save': 'Save'})
        self.assertEqual(response.status_code, 302)
        evaluation = StudentEvaluation.all_objects.get(program_id='morning')
        self.assertEqual(evaluation.hall_snapshot_id, self.mhall.pk)
        self.assertEqual(evaluation.academic_year_id, self.year.pk)
        response = self.client.post(self.url('morningfollowup', 'add'), {'hall': self.mhall.pk,
            'date': self.today, 'homework': 'Read', 'memorization_task': 'Review', '_save': 'Save',
            'media-TOTAL_FORMS': '0', 'media-INITIAL_FORMS': '0'})
        self.assertEqual(response.status_code, 302)
        followup = DailyFollowUp.all_objects.get(program_id='morning')
        self.assertEqual(self.client.get(self.url('morningfollowup', 'change', followup.pk)).status_code, 200)

    def test_admin_publish_and_hide_batches_preserve_issued_content(self):
        certificate = self.issue()
        original = certificate.student_name
        batch = MonthlyCertificateBatch.objects.get()
        self.client.post(self.url('monthlycertificatebatch'), {'action': 'unpublish', '_selected_action': [batch.pk]})
        certificate.template.refresh_from_db()
        self.assertFalse(certificate.template.is_published)
        self.client.post(self.url('morningcertificate'), {'action': 'publish', '_selected_action': [self.template.pk]})
        certificate.template.refresh_from_db()
        self.assertTrue(certificate.template.is_published)
        response = self.client.post(self.url('morningcertificate', 'change', certificate.template_id), {'name': 'Forbidden'})
        self.assertEqual(response.status_code, 403)
        certificate.refresh_from_db()
        self.assertEqual(certificate.student_name, original)

    def test_student_actions_do_not_change_summer_students(self):
        url = self.url('morningstudent')
        ids = [self.student.pk, self.pending.pk]
        self.client.post(url, {'action': 'deactivate_students', '_selected_action': ids})
        self.student.refresh_from_db()
        self.pending.refresh_from_db()
        self.assertEqual(self.student.status, 'inactive')
        self.assertEqual(self.pending.status, 'pending')
        self.client.post(url, {'action': 'activate_students', '_selected_action': [self.student.pk]})
        self.student.refresh_from_db()
        self.assertEqual(self.student.status, 'active')

    def test_create_admin_certificate_with_stage_and_grade(self):
        url = self.url('morningcertificate', 'add')
        response = self.client.get(url)
        prefix = response.context['inline_admin_formsets'][0].formset.prefix
        response = self.client.post(url, {'name': 'Admin grade design', 'orientation': 'landscape',
            'target_gender': 'm', 'title_text': 'شهادة تقدير', 'frame': 'islamic', 'bg_color': '#fffaf0',
            'accent_color': '#b8902a', 'text_color': '#3b2f16', 'name_color': '#0b5d4b',
            'font_title': 'Aref Ruqaa', 'font_body': 'Amiri', 'background_opacity': '100',
            f'{prefix}-TOTAL_FORMS': '1', f'{prefix}-INITIAL_FORMS': '0',
            f'{prefix}-0-stage': self.grade.stage_id, f'{prefix}-0-grade': self.grade.pk, '_save': 'Save'})
        self.assertEqual(response.status_code, 302)
        template = CertificateTemplate.all_objects.get(name='Admin grade design')
        self.assertEqual(template.program_id, 'morning')
        self.assertEqual(template.morning_target.grade_id, self.grade.pk)

    def test_staff_teachers_and_supervisors_cannot_enter_morning_admin(self):
        for user in (self.teacher, self.gs1, self.hs):
            user.is_staff = True
            user.save()
            self.client.force_login(user)
            for model in ('morningcertificate', 'morningattendance', 'morningevaluation', 'morningissuedcertificate'):
                self.assertEqual(self.client.get(self.url(model)).status_code, 403)

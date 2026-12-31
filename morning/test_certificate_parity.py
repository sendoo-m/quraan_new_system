from datetime import datetime, time, timedelta

from django.urls import reverse
from django.utils import timezone

from certificates.models import CertificateTemplate, IssuedCertificate
from .models import MonthlyAward, MonthlyExclusion, MorningCertificateTarget, ProgramEnrollment
from .services import issue_monthly
from .tests import MorningData


class MorningCertificateParityTests(MorningData):
    def setUp(self):
        super().setUp()
        self.first = self.child('أحمد محمد')
        self.second = self.child('محمود حسن')
        self.month = (self.today.replace(day=1)-timedelta(days=1)).replace(day=1)
        ProgramEnrollment.objects.filter(program_id='morning').update(started_at=timezone.make_aware(datetime.combine(self.month, time.min)))
        self.template = CertificateTemplate.all_objects.create(program_id='morning', name='Grade template')
        MorningCertificateTarget.objects.create(template=self.template, stage=self.grade.stage, grade=self.grade)
        self.client.force_login(self.manager)
        self.url = reverse('morning:certificates:issue', args=[self.template.pk])

    def test_shared_summer_issue_table_and_selected_draft_then_publish(self):
        response = self.client.get(self.url, {'month': self.month.strftime('%Y-%m')})
        self.assertTemplateUsed(response, 'certificates/issue.html')
        self.assertContains(response, 'id="isf"')
        self.assertContains(response, 'name="ids"')
        self.assertContains(response, 'إصدار للمحددين')
        self.assertContains(response, 'إصدار لجميع المطابقين')
        self.assertContains(response, 'name="mem_' + str(self.first.pk) + '"')
        payload = {'month': self.month.strftime('%Y-%m'), 'action': 'selected', 'ids': [self.first.pk],
            f'mem_{self.first.pk}': 'المنهج الدراسي المقرر', f'gender_{self.first.pk}': 'm'}
        self.assertEqual(self.client.post(self.url, payload).status_code, 302)
        certificate = IssuedCertificate.all_objects.get(program_id='morning')
        self.assertEqual(certificate.student_id, self.first.pk)
        self.assertEqual(certificate.memorization_text, 'المنهج الدراسي المقرر')
        self.assertFalse(certificate.template.is_published)
        self.client.post(self.url, {**payload, f'mem_{self.first.pk}': 'Do not overwrite'})
        certificate.refresh_from_db()
        self.assertEqual(certificate.memorization_text, 'المنهج الدراسي المقرر')
        self.client.post(reverse('morning:certificates:publish', args=[self.template.pk]), {'publish': '1'})
        response = self.client.get(reverse('morning:certificates:find'), {'q': self.first.mobile})
        self.assertEqual(len(response.context['results']), 1)
        print_url = reverse('morning:certificates:print_all', args=[self.template.pk])
        self.assertContains(self.client.get(print_url, {'month': self.month.strftime('%Y-%m')}), self.first.get_full_name())
        self.assertNotContains(self.client.get(print_url, {'month': '2020-01'}), self.first.get_full_name())

    def test_filtered_all_and_forged_selected_ids_are_checked_on_server(self):
        response = self.client.post(self.url, {'month': self.month.strftime('%Y-%m'), 'action': 'selected', 'ids': [self.pending.pk]})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(MonthlyAward.objects.exists())
        response = self.client.post(self.url, {'month': self.month.strftime('%Y-%m'), 'action': 'all', 'q': 'أحمد محمد', 'publish': '1'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(set(MonthlyAward.objects.values_list('student_id', flat=True)), {self.first.pk})

    def test_shared_distribution_prefers_grade_and_honors_month_exceptions(self):
        generic = CertificateTemplate.all_objects.create(program_id='morning', name='General')
        MonthlyExclusion.objects.create(student=self.first, month=self.month, reason='Manager', decided_by=self.manager)
        url = reverse('morning:certificates:distribute')
        response = self.client.get(url, {'month': self.month.strftime('%Y-%m')})
        self.assertTemplateUsed(response, 'certificates/distribute.html')
        self.assertEqual({row['t'].pk for row in response.context['rows']}, {self.template.pk})
        response = self.client.post(url, {'month': self.month.strftime('%Y-%m'), 'use': [generic.pk, self.template.pk], 'publish': '1'})
        self.assertEqual(response.status_code, 302)
        certificate = IssuedCertificate.all_objects.get(program_id='morning')
        self.assertEqual(certificate.student_id, self.second.pk)
        self.assertEqual(certificate.template.morning_monthly_design.source_id, self.template.pk)

    def test_phone_formats_names_program_selector_and_director_diagnostics(self):
        issue_monthly(self.manager, self.month, self.template)
        url = reverse('morning:certificates:find')
        for query in ('+20 101 234 5678', '00201012345678', '٠١٠١٢٣٤٥٦٧٨', '\u200e01012345678\u200f', 'أَحْمَد مُحَمَّد', 'أحمد،محمد'):
            with self.subTest(query=query):
                response = self.client.get(url, {'q': query})
                self.assertIn(self.first.pk, [c.student_id for c in response.context['results']])
                self.assertIsNotNone(response.context['diagnostics'])
        summer = CertificateTemplate.objects.create(name='Summer', is_published=True)
        certificate = IssuedCertificate.objects.create(student=self.pending, template=summer, student_name=self.pending.get_full_name(), gender='m')
        response = self.client.get(url, {'q': self.parent.phone, 'program': 'all'})
        self.assertIn(certificate.pk, [c.pk for c in response.context['results']])
        self.client.logout()
        self.assertIsNone(self.client.get(url).context['diagnostics'])

    def test_current_month_participants_are_visible_when_no_previous_month_enrollment(self):
        ProgramEnrollment.objects.filter(program_id='morning').update(started_at=timezone.now())
        response = self.client.get(self.url)
        self.assertEqual(response.context['month'], self.today.replace(day=1))
        self.assertEqual(response.context['candidate_count'], 2)
        self.assertFalse(response.context['completed_month'])

    def test_certificate_status_command_diagnoses_hidden_records_without_personal_data(self):
        from django.core.management import call_command
        from io import StringIO
        issue_monthly(self.manager, self.month, self.template, publish=False)
        output = StringIO()
        call_command('certificate_status', program='morning', stdout=output)
        self.assertIn('ALL_CERTIFICATES_HIDDEN', output.getvalue())
        self.assertNotIn(self.parent.phone, output.getvalue())
        self.assertNotIn(self.first.get_full_name(), output.getvalue())

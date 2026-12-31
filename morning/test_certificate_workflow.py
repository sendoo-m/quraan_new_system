from datetime import datetime, time, timedelta

from django.core.management import call_command
from io import StringIO
from django.urls import reverse
from django.utils import timezone

from accounts.models import SiteSettings
from certificates.models import CertificateTemplate, IssuedCertificate
from students.models import Student
from .models import (GradeLevel, MonthlyAward, MonthlyCertificateBatch, MonthlyCertificateDesign,
    MonthlyExclusion, MorningCertificateTarget, ProgramEnrollment)
from .services import issue_monthly
from .tests import MorningData


class MorningCertificateWorkflowTests(MorningData):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.manager)
        self.month = (self.today.replace(day=1)-timedelta(days=1)).replace(day=1)
        self.first = self.child('أحمد محمد علي')
        self.second = self.child('محمود أحمد حسن')
        self.other_grade = GradeLevel.objects.filter(stage=self.grade.stage).exclude(pk=self.grade.pk).first()
        self.other_hall = self.make_hall('Other grade', grade=self.other_grade)
        self.third = Student.all_objects.create(program_id='morning', parent=self.parent,
            first_name='علي محمود حسن', last_name='Family', gender='m', date_of_birth=self.first.date_of_birth,
            mobile='01012345678', emergency_phone='01012345679')
        from .services import join_morning
        join_morning(self.manager, self.third, self.other_grade, 'curriculum')
        self.third.refresh_from_db()
        ProgramEnrollment.objects.filter(program_id='morning').update(
            started_at=timezone.make_aware(datetime.combine(self.month, time.min)))
        self.template = CertificateTemplate.all_objects.create(program_id='morning', name='First grade')
        MorningCertificateTarget.objects.create(template=self.template, stage=self.grade.stage, grade=self.grade)

    def issue_url(self, template=None):
        return reverse('morning:certificates:issue', args=[(template or self.template).pk])

    def test_designer_validates_and_copies_stage_grade_without_changing_summer(self):
        url = reverse('morning:template_design', args=[self.template.pk])
        response = self.client.get(url)
        self.assertContains(response, 'name="target_stage"')
        self.assertContains(response, 'name="target_grade"')
        invalid_stage = GradeLevel.objects.exclude(stage=self.grade.stage).first().stage
        response = self.client.post(url, {'name': 'Do not save', 'target_stage': invalid_stage.pk, 'target_grade': self.grade.pk})
        self.assertEqual(response.status_code, 200)
        self.assertIn('target_grade', response.context['morning_target_form'].errors)
        self.template.refresh_from_db()
        self.assertEqual(self.template.name, 'First grade')
        response = self.client.post(url, {'name': 'Saved', 'target_stage': self.grade.stage_id,
            'target_grade': self.grade.pk, 'target_gender': 'm', 'then': 'issue'})
        self.assertRedirects(response, self.issue_url())
        self.template.refresh_from_db()
        self.assertEqual(self.template.morning_target.grade_id, self.grade.pk)
        response = self.client.post(reverse('morning:certificates:duplicate', args=[self.template.pk]))
        clone = CertificateTemplate.all_objects.get(name='Saved (نسخة)')
        self.assertEqual(clone.morning_target.grade_id, self.grade.pk)
        self.assertEqual(clone.target_gender, 'm')

    def test_two_grade_designs_issue_in_one_month_without_duplicates(self):
        other = CertificateTemplate.all_objects.create(program_id='morning', name='Other grade')
        MorningCertificateTarget.objects.create(template=other, stage=self.grade.stage, grade=self.other_grade)
        self.assertEqual(issue_monthly(self.manager, self.month, self.template), 2)
        self.assertEqual(issue_monthly(self.manager, self.month, other), 1)
        self.assertEqual(MonthlyCertificateBatch.objects.count(), 1)
        self.assertEqual(MonthlyCertificateDesign.objects.count(), 2)
        self.assertEqual(MonthlyAward.objects.count(), 3)
        self.assertEqual(issue_monthly(self.manager, self.month, self.template), 0)
        self.assertEqual(issue_monthly(self.manager, self.month, other), 0)
        self.assertEqual(IssuedCertificate.all_objects.count(), 3)
        self.template.refresh_from_db()
        self.assertTrue(self.template.is_published)
        other_cert = IssuedCertificate.all_objects.get(student=self.third)
        self.assertEqual(other_cert.template.morning_target.grade_id, self.other_grade.pk)
        self.assertEqual(self.client.get(reverse('morning:template_design', args=[other_cert.template_id])).status_code, 403)
        response = self.client.get(reverse('morning:certificates:home'))
        self.assertNotContains(response, reverse('morning:certificates:delete', args=[other_cert.template_id]))

    def test_target_is_frozen_for_month_and_historical_enrollment_grade_is_used(self):
        issue_monthly(self.manager, self.month, self.template)
        target = self.template.morning_target
        target.grade = self.other_grade
        target.save()
        self.template.refresh_from_db()
        self.assertEqual(issue_monthly(self.manager, self.month, self.template), 0)
        self.assertFalse(MonthlyAward.objects.filter(student=self.third).exists())
        response = self.client.get(self.issue_url(), {'month': self.month.strftime('%Y-%m')})
        self.assertEqual(response.context['candidate_count'], 2)

    def test_historical_morning_grade_still_matches_after_summer_transfer(self):
        from .services import join_summer
        join_summer(self.manager, self.first, [])
        self.first.refresh_from_db()
        self.assertEqual(self.first.program_id, 'summer')
        self.assertEqual(issue_monthly(self.manager, self.month, self.template), 2)
        self.assertTrue(MonthlyAward.objects.filter(student=self.first).exists())

    def test_whole_stage_target_issues_all_its_grades_and_gender_is_enforced(self):
        target = self.template.morning_target
        target.grade = None
        target.save()
        self.template.target_gender = 'f'
        self.template.save()
        self.assertEqual(issue_monthly(self.manager, self.month, self.template), 0)
        self.assertFalse(MonthlyCertificateBatch.objects.exists())
        self.template.target_gender = 'm'
        self.template.save()
        self.assertEqual(issue_monthly(self.manager, self.month, self.template), 3)

    def test_monthly_command_all_templates_prefers_grade_over_general_design(self):
        generic = CertificateTemplate.all_objects.create(program_id='morning', name='General monthly')
        output = StringIO()
        call_command('monthly_certificates', month=self.month.strftime('%Y-%m'), all_templates=True,
            actor=self.manager.username, stdout=output)
        self.assertEqual(MonthlyAward.objects.count(), 3)
        first = IssuedCertificate.all_objects.get(student=self.first)
        self.assertEqual(first.template.morning_monthly_design.source_id, self.template.pk)
        third = IssuedCertificate.all_objects.get(student=self.third)
        self.assertEqual(third.template.morning_monthly_design.source_id, generic.pk)
        call_command('monthly_certificates', month=self.month.strftime('%Y-%m'), all_templates=True,
            actor=self.manager.username, stdout=output)
        self.assertEqual(MonthlyAward.objects.count(), 3)

    def test_preview_search_matches_name_parent_phone_mobile_and_emergency(self):
        for query in ('أحمد محمد', self.parent.phone, '٠١٠١٢٣٤٥٦٧٨', self.first.emergency_phone):
            response = self.client.get(self.issue_url(), {'month': self.month.strftime('%Y-%m'), 'q': query})
            self.assertEqual(response.status_code, 200)
            self.assertIn(self.first.pk, [row['student'].pk for row in response.context['rows']])
        response = self.client.get(self.issue_url(), {'month': self.month.strftime('%Y-%m'), 'q': 'علي محمود حسن'})
        self.assertEqual(response.context['rows'], [])

    def test_bulk_exception_stage_grade_selection_and_saved_exclusions_survive_issue(self):
        url = reverse('morning:exclusion_create')
        query = {'month': self.month.strftime('%Y-%m'), 'stage': self.grade.stage_id, 'grade': self.grade.pk}
        response = self.client.get(url, query)
        self.assertEqual({r['student'].pk for r in response.context['rows']}, {self.first.pk, self.second.pk})
        self.assertContains(response, 'المربع المحدد = استثناء الطالب')
        response = self.client.post(url, {**query, 'bulk': '1', 'students': [self.second.pk], 'reason': 'Director decision'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(MonthlyExclusion.objects.filter(student=self.second, month=self.month).exists())
        response = self.client.post(self.issue_url(), {'month': self.month.strftime('%Y-%m')})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(MonthlyExclusion.objects.filter(student=self.second, month=self.month).exists())
        self.assertEqual(set(MonthlyAward.objects.values_list('student_id', flat=True)), {self.first.pk})
        response = self.client.get(url, query)
        self.assertTrue(response.context['locked'])
        response = self.client.post(url, {**query, 'bulk': '1', 'students': [self.first.pk], 'reason': 'Too late'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(MonthlyExclusion.objects.filter(student=self.first).exists())

    def test_bulk_all_results_across_pages_and_forged_student_rejected(self):
        settings = SiteSettings.get_settings()
        settings.page_size = 1
        settings.save()
        url = reverse('morning:exclusion_create')
        data = {'bulk': '1', 'month': self.month.strftime('%Y-%m'), 'stage': self.grade.stage_id,
            'grade': self.grade.pk, 'reason': 'Selected grade'}
        response = self.client.post(url, {**data, 'students': [self.first.pk, self.third.pk]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(MonthlyExclusion.objects.count(), 0)
        response = self.client.post(url, {**data, 'all_results': '1'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(set(MonthlyExclusion.objects.values_list('student_id', flat=True)), {self.first.pk, self.second.pk})

    def test_public_search_finds_published_morning_by_all_phones_and_partial_name(self):
        issue_monthly(self.manager, self.month, self.template)
        self.client.logout()
        for name in ('certificates:find', 'morning:certificates:find'):
            for query in (self.parent.phone, '٠١٠١٢٣٤٥٦٧٨', self.first.emergency_phone, 'أحمد محمد'):
                with self.subTest(page=name, query=query):
                    response = self.client.get(reverse(name), {'q': query})
                    self.assertIn(self.first.pk, [c.student_id for c in response.context['results']])
            response = self.client.get(reverse(name), {'q': '!!! !!!'})
            self.assertEqual(response.context['results'], [])
            self.assertTrue(response.context['error'])

    def test_publish_hide_and_print_source_apply_to_its_monthly_snapshots(self):
        issue_monthly(self.manager, self.month, self.template)
        url = reverse('morning:certificates:publish', args=[self.template.pk])
        self.client.post(url, {'publish': '0'})
        response = self.client.get(reverse('morning:certificates:find'), {'q': self.parent.phone})
        self.assertEqual(response.context['results'], [])
        self.client.post(url, {'publish': '1'})
        response = self.client.get(reverse('morning:certificates:find'), {'q': self.parent.phone})
        self.assertEqual(len(response.context['results']), 2)
        response = self.client.get(reverse('morning:certificates:print_all', args=[self.template.pk]))
        self.assertContains(response, self.first.get_full_name())
        response = self.client.get(reverse('morning:certificates:home'))
        source = next(t for t in response.context['templates'] if t.pk == self.template.pk)
        self.assertEqual(source.n, 2)

    def test_global_search_has_both_programs_but_morning_search_and_drafts_are_scoped(self):
        issue_monthly(self.manager, self.month, self.template)
        published = CertificateTemplate.objects.create(name='Summer published', is_published=True)
        summer = IssuedCertificate.objects.create(template=published, student=self.pending,
            student_name=self.pending.get_full_name(), gender='m')
        draft = CertificateTemplate.all_objects.create(program_id='morning', name='Draft', is_published=False)
        IssuedCertificate.all_objects.create(program_id='morning', template=draft, student=self.third,
            student_name=self.third.get_full_name(), gender='m')
        self.client.logout()
        global_results = self.client.get(reverse('certificates:find'), {'q': self.parent.phone}).context['results']
        self.assertIn(summer.pk, [c.pk for c in global_results])
        morning_results = self.client.get(reverse('morning:certificates:find'), {'q': self.parent.phone}).context['results']
        self.assertEqual({c.program_id for c in morning_results}, {'morning'})
        self.assertEqual(len(morning_results), 2)

    def test_empty_cohort_creates_no_batch_and_staff_actions_are_director_only(self):
        MorningCertificateTarget.objects.filter(template=self.template).update(grade=GradeLevel.objects.exclude(
            pk__in=[self.grade.pk, self.other_grade.pk]).filter(stage=self.grade.stage).first())
        self.template.refresh_from_db()
        self.assertEqual(issue_monthly(self.manager, self.month, self.template), 0)
        self.assertFalse(MonthlyCertificateBatch.objects.exists())
        for user in (self.teacher, self.parent, self.gs1):
            self.client.force_login(user)
            for name in ('morning:monthly', 'morning:exclusion_create'):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)

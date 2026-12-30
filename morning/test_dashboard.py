from datetime import time, timedelta
from django.test import Client
from django.urls import reverse
from accounts.models import RolePermission, SiteSettings
from halls.models import Hall
from quran.models import Surah
from .models import (AcademicYear, EducationStage, GradeLevel, MonthlyCertificateBatch,
    MonthlyExclusion, MorningCurriculum, MorningHallProfile, MorningStudentProfile,
    MorningTeacherAttendance, Program, PromotionLog, TrackChangeLog)
from .tests import MorningData


class MorningDashboardTests(MorningData):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.manager)

    def test_management_pages_use_app_dashboard_and_have_no_admin_links(self):
        child = self.child()
        for name, args in [('settings', []), ('years', []), ('year_create', []), ('year_edit', [self.year.pk]),
            ('stages', []), ('stage_create', []), ('stage_edit', [self.grade.stage_id]), ('grades', []),
            ('grade_create', []), ('grade_edit', [self.grade.pk]), ('curricula', []), ('curriculum_create', []),
            ('halls', []), ('hall_create', []), ('hall_edit', [self.mhall.pk]), ('hall_detail', [self.mhall.pk]), ('students', []),
            ('student_detail', [child.pk]), ('student_edit', [child.pk]), ('student_track', [child.pk]),
            ('promotions', []), ('exclusions', []), ('exclusion_create', []), ('teacher_attendance', []),
            ('teacher_attendance_create', []), ('logs', []), ('monthly', [])]:
            with self.subTest(page=name):
                response = self.client.get(reverse('morning:' + name, args=args))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, 'base.html')
                self.assertNotContains(response, 'href="/admin/morning/')
                self.assertContains(response, reverse('morning:settings'))
        for kind in ('enrollments', 'placements', 'tracks'):
            self.assertEqual(self.client.get(reverse('morning:logs'), {'kind': kind}).status_code, 200)

    def test_general_settings_links_to_morning_dashboard(self):
        response = self.client.get(reverse('settings:site'))
        self.assertContains(response, reverse('morning:settings'))
        self.assertNotContains(response, '/admin/morning/program/')

    def test_settings_save_only_morning_values(self):
        summer = Program.objects.get(pk='summer')
        settings = SiteSettings.get_settings()
        before = (summer.starts_at, summer.study_days, settings.summer_enabled, settings.attendance_start_time)
        response = self.client.post(reverse('morning:settings'), {'name': 'Morning new',
            'study_days': ['saturday', 'monday', 'thursday'], 'starts_at': '06:30', 'ends_at': '07:45',
            'late_minutes': 10, 'morning_enabled': 'on'})
        self.assertRedirects(response, reverse('morning:settings'))
        program = Program.objects.get(pk='morning')
        self.assertEqual(program.starts_at, time(6, 30))
        self.assertEqual(program.study_days, ['saturday', 'monday', 'thursday'])
        self.assertEqual(program.late_minutes, 10)
        summer.refresh_from_db()
        settings.refresh_from_db()
        self.assertEqual(before, (summer.starts_at, summer.study_days, settings.summer_enabled, settings.attendance_start_time))

    def test_invalid_settings_show_errors_without_changes(self):
        before = Program.objects.get(pk='morning').starts_at
        response = self.client.post(reverse('morning:settings'), {'name': 'Morning', 'starts_at': '09:00',
            'ends_at': '07:45', 'late_minutes': 0, 'study_days': ['sunday']})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.assertEqual(Program.objects.get(pk='morning').starts_at, before)

    def test_year_create_edit_and_activate_keep_single_current_year(self):
        data = {'name': 'Next', 'starts_on': self.today+timedelta(days=60), 'ends_on': self.today+timedelta(days=300), 'semester': 2}
        self.assertEqual(self.client.post(reverse('morning:year_create'), data).status_code, 302)
        year = AcademicYear.objects.get(name='Next')
        self.assertFalse(year.is_current)
        url = reverse('morning:year_activate', args=[year.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertEqual(list(AcademicYear.objects.filter(is_current=True)), [year])
        data['name'] = 'Next renamed'
        self.assertEqual(self.client.post(reverse('morning:year_edit', args=[year.pk]), data).status_code, 302)
        year.refresh_from_db()
        self.assertTrue(year.is_current)

    def test_year_missing_or_reversed_dates_do_not_crash(self):
        for data in [{'name': 'Bad', 'semester': 1}, {'name': 'Bad', 'starts_on': self.today, 'ends_on': self.today-timedelta(days=1), 'semester': 1}]:
            response = self.client.post(reverse('morning:year_create'), data)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['form'].errors)
        self.assertFalse(AcademicYear.objects.filter(name='Bad').exists())

    def test_stage_and_grade_editor_reject_cycle(self):
        self.assertEqual(self.client.post(reverse('morning:stage_create'), {'name': 'Stage test', 'order': 9}).status_code, 302)
        stage = EducationStage.objects.get(name='Stage test')
        response = self.client.post(reverse('morning:grade_create'), {'name': 'Grade test', 'stage': stage.pk, 'order': 1, 'next_grade': self.grade.pk})
        self.assertEqual(response.status_code, 302)
        grade = GradeLevel.objects.get(name='Grade test')
        response = self.client.post(reverse('morning:grade_edit', args=[self.grade.pk]), {
            'name': self.grade.name, 'stage': self.grade.stage_id, 'order': self.grade.order, 'next_grade': grade.pk})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.grade.refresh_from_db()
        self.assertNotEqual(self.grade.next_grade_id, grade.pk)

    def test_curriculum_create_edit_and_registration_lookup(self):
        surahs = list(Surah.objects.order_by('pk')[:2])
        data = {'academic_year': self.year.pk, 'grade': self.grade.pk, 'semester': 1,
                'surahs': [s.pk for s in surahs], 'notes': 'Term one'}
        self.assertEqual(self.client.post(reverse('morning:curriculum_create'), data).status_code, 302)
        item = MorningCurriculum.objects.get(academic_year=self.year, grade=self.grade)
        self.assertEqual(item.surahs.count(), 2)
        response = self.client.get(reverse('morning:curriculum'), {'grade': self.grade.pk})
        self.assertIn(surahs[0].name_arabic, response.json()['text'])
        data['surahs'] = [surahs[1].pk]
        self.assertEqual(self.client.post(reverse('morning:curriculum_edit', args=[item.pk]), data).status_code, 302)
        self.assertEqual(item.surahs.count(), 1)
        self.assertEqual(self.client.post(reverse('morning:curriculum_create'), data).status_code, 200)
        self.assertEqual(MorningCurriculum.objects.count(), 1)

    def test_hall_edit_preserves_historical_cohort_and_capacity(self):
        child = self.child()
        url = reverse('morning:hall_edit', args=[self.mhall.pk])
        data = {'name': 'Renamed hall', 'location': 'New', 'teacher': self.teacher.pk, 'max_students': 5,
            'academic_year': self.year.pk, 'stage': self.grade.next_grade.stage_id,
            'grade': self.grade.next_grade_id, 'gender': 'f', 'track': 'advanced', 'is_active': 'on'}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.mhall.refresh_from_db()
        self.assertEqual(self.mhall.name, 'Renamed hall')
        self.assertEqual(self.mhall.morning_profile.grade_id, self.grade.pk)
        self.assertEqual(self.mhall.morning_profile.gender, 'm')
        self.assertEqual(self.mhall.morning_profile.track, 'curriculum')
        self.assertEqual(self.client.get(reverse('morning:hall_edit', args=[self.hall.pk])).status_code, 404)

    def test_hall_create_works_in_dashboard(self):
        response = self.client.post(reverse('morning:hall_create'), {'name': 'Added', 'location': 'A',
            'teacher': self.teacher.pk, 'max_students': 10, 'academic_year': self.year.pk,
            'stage': self.grade.stage_id, 'grade': self.grade.pk, 'gender': 'm', 'track': 'curriculum', 'is_active': 'on'})
        self.assertRedirects(response, reverse('morning:halls'))
        hall = Hall.all_objects.get(name='Added')
        self.assertEqual(hall.program_id, 'morning')
        self.assertEqual(hall.morning_profile.grade_id, self.grade.pk)

    def test_hall_detail_uses_existing_hall_screen_and_keeps_teacher_scope(self):
        child = self.child()
        url = reverse('morning:hall_detail', args=[self.mhall.pk])
        response = self.client.get(url)
        self.assertTemplateUsed(response, 'halls/detail.html')
        self.assertContains(response, child.get_full_name())
        self.assertEqual(self.client.get(reverse('morning:hall_detail', args=[self.hall.pk])).status_code, 404)
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_director_track_changes_are_logged_from_dashboard(self):
        child = self.child()
        advanced = self.make_hall('Advanced', track='advanced')
        response = self.client.post(reverse('morning:student_track', args=[child.pk]), {'track': 'advanced', 'reason': 'مستوى الطالب مناسب'})
        self.assertRedirects(response, reverse('morning:student_detail', args=[child.pk]))
        child.refresh_from_db()
        self.assertEqual(child.hall_id, advanced.pk)
        self.assertEqual(TrackChangeLog.objects.get(student=child).actor_id, self.manager.pk)

    def test_bulk_actions_do_not_touch_summer_or_graduated_students(self):
        child = self.child()
        response = self.client.post(reverse('morning:student_bulk'), {'students': [child.pk, self.pending.pk, 'bad'], 'action': 'deactivate'})
        self.assertEqual(response.status_code, 302)
        child.refresh_from_db()
        self.pending.refresh_from_db()
        self.assertEqual(child.status, 'inactive')
        self.assertEqual(self.pending.status, 'pending')
        self.client.post(reverse('morning:student_bulk'), {'students': [child.pk], 'action': 'activate'})
        child.refresh_from_db()
        self.assertEqual(child.status, 'active')

    def test_teacher_reads_only_own_students_and_attendance(self):
        child = self.child()
        other_hall = self.make_hall('Other', teacher=self.other_teacher)
        other = self.child('OtherChild')
        other.hall = other_hall
        other.save()
        self.client.force_login(self.teacher)
        response = self.client.get(reverse('morning:students'))
        self.assertContains(response, child.get_full_name())
        self.assertNotContains(response, other.get_full_name())
        self.assertEqual(self.client.get(reverse('morning:student_detail', args=[other.pk])).status_code, 404)
        MorningTeacherAttendance.objects.create(teacher=self.teacher, date=self.today, recorded_by=self.teacher)
        MorningTeacherAttendance.objects.create(teacher=self.other_teacher, date=self.today, recorded_by=self.other_teacher)
        response = self.client.get(reverse('morning:teacher_attendance'))
        self.assertEqual(len(response.context['records']), 1)

    def test_management_permissions_cannot_be_extended_to_teachers_or_parents(self):
        RolePermission.objects.create(role='teacher', resource='students', action='change')
        for user in (self.teacher, self.parent, self.gs1):
            self.client.force_login(user)
            for name in ('settings', 'years', 'grades', 'curricula', 'promotions', 'exclusions', 'teacher_attendance_create', 'logs'):
                with self.subTest(user=user.role, page=name):
                    self.assertEqual(self.client.get(reverse('morning:' + name)).status_code, 403)
            self.assertEqual(self.client.post(reverse('morning:student_bulk'), {'action': 'deactivate', 'students': [self.pending.pk]}).status_code, 403)

    def test_promotions_require_preview_and_detect_stale_plan(self):
        child = self.child()
        self.finish_year()
        target = AcademicYear.objects.create(name='Next', starts_on=self.today+timedelta(days=60), ends_on=self.today+timedelta(days=300))
        data = {'from_year': self.year.pk, 'to_year': target.pk}
        url = reverse('morning:promotions')
        response = self.client.post(url, {**data, 'action': 'execute'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PromotionLog.objects.count(), 0)
        response = self.client.post(url, {**data, 'action': 'preview'})
        token = response.context['preview_token']
        self.assertTrue(token)
        self.assertEqual(PromotionLog.objects.count(), 0)
        child.status = 'inactive'
        child.save()
        response = self.client.post(url, {**data, 'action': 'execute', 'preview_token': token})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PromotionLog.objects.count(), 0)
        response = self.client.post(url, {**data, 'action': 'preview'})
        token = response.context['preview_token']
        self.assertEqual(self.client.post(url, {**data, 'action': 'execute', 'preview_token': token}).status_code, 302)
        self.assertEqual(PromotionLog.objects.count(), 1)
        self.assertEqual(self.client.post(url, {**data, 'action': 'execute', 'preview_token': token}).status_code, 200)
        self.assertEqual(PromotionLog.objects.count(), 1)

    def test_exclusions_can_be_prepared_and_published_batches_are_locked(self):
        child = self.child()
        month = (self.today.replace(day=1)-timedelta(days=1)).replace(day=1)
        data = {'student': child.pk, 'month': month, 'reason': 'قرار المدير'}
        self.assertEqual(self.client.post(reverse('morning:exclusion_create'), data).status_code, 302)
        item = MonthlyExclusion.objects.get()
        self.assertEqual(item.decided_by_id, self.manager.pk)
        from certificates.models import CertificateTemplate
        template = CertificateTemplate.all_objects.create(program_id='morning', name='Issued monthly')
        MonthlyCertificateBatch.objects.create(month=month, template=template, created_by=self.manager)
        response = self.client.post(reverse('morning:exclusion_edit', args=[item.pk]), {**data, 'reason': 'Changed'})
        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.reason, 'قرار المدير')
        self.client.post(reverse('morning:exclusion_remove', args=[item.pk]))
        self.assertTrue(MonthlyExclusion.objects.filter(pk=item.pk).exists())

    def test_teacher_attendance_can_be_corrected_only_by_director(self):
        data = {'teacher': self.teacher.pk, 'date': self.today, 'status': 'late',
                'check_in': '07:15', 'check_out': '07:45', 'late_minutes': 30}
        self.assertEqual(self.client.post(reverse('morning:teacher_attendance_create'), data).status_code, 302)
        record = MorningTeacherAttendance.objects.get()
        self.assertEqual(record.recorded_by_id, self.manager.pk)
        self.assertEqual(record.check_in, time(7, 15))
        self.client.post(reverse('morning:teacher_attendance_edit', args=[record.pk]), {**data, 'teacher': self.other_teacher.pk, 'status': 'present', 'late_minutes': 0})
        record.refresh_from_db()
        self.assertEqual(record.teacher_id, self.teacher.pk)
        self.assertEqual(record.status, 'present')
        self.assertEqual(self.client.post(reverse('morning:teacher_attendance_create'), data).status_code, 200)

    def test_pagination_applies_to_new_management_lists(self):
        settings = SiteSettings.get_settings()
        settings.page_size = 1
        settings.save()
        response = self.client.get(reverse('morning:stages'))
        self.assertEqual(len(response.context['rows']), 1)
        self.assertTrue(response.context['AUTO_PAGES'][0]['page'].has_next())

    def test_mutations_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.manager)
        self.assertEqual(client.post(reverse('morning:year_activate', args=[self.year.pk])).status_code, 403)

    def test_promotion_pagination_previews_all_students_and_executes_whole_plan(self):
        self.child('One')
        self.child('Two')
        settings = SiteSettings.get_settings()
        settings.page_size = 1
        settings.save()
        self.finish_year()
        target = AcademicYear.objects.create(name='Next', starts_on=self.today+timedelta(days=60), ends_on=self.today+timedelta(days=300))
        data = {'from_year': self.year.pk, 'to_year': target.pk, 'preview_page': 2}
        url = reverse('morning:promotions')
        response = self.client.post(url, data)
        self.assertEqual(response.context['plan_count'], 2)
        self.assertEqual(len(response.context['plan_page']), 1)
        self.assertEqual(response.context['plan_page'].number, 2)
        token = response.context['preview_token']
        self.assertEqual(self.client.post(url, {**data, 'action': 'execute', 'preview_token': token}).status_code, 302)
        self.assertEqual(PromotionLog.objects.count(), 2)

    def test_student_edit_keeps_enrollment_and_rejects_summer_files(self):
        child = self.child()
        en = child.program_enrollments.get()
        response = self.client.post(reverse('morning:student_edit', args=[child.pk]), {
            'first_name': 'Updated', 'last_name': child.last_name, 'date_of_birth': child.date_of_birth,
            'gender': child.gender, 'mobile': '01012345678', 'emergency_phone': '01088888888', 'notes': 'note'})
        self.assertEqual(response.status_code, 302)
        child.refresh_from_db()
        self.assertEqual(child.first_name, 'Updated')
        self.assertEqual(child.hall_id, self.mhall.pk)
        self.assertEqual(child.program_enrollments.get().pk, en.pk)
        self.finish_year()
        from .services import join_summer
        join_summer(self.parent, child, [])
        self.assertEqual(self.client.get(reverse('morning:student_edit', args=[child.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('morning:student_detail', args=[child.pk])).status_code, 200)

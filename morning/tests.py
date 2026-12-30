from datetime import date, datetime, time, timedelta
from io import StringIO
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from accounts.models import RolePermission, SiteSettings, User
from attendance.models import StudentAttendance, StaffAttendance
from certificates.models import CertificateTemplate, IssuedCertificate
from core.tests import BaseData, make_user, years_ago
from evaluations.models import DailyFollowUp, StudentEvaluation
from halls.models import Hall, ALL_DAYS
from students.models import Student
from .models import (AcademicYear, GradeLevel, MonthlyAward, MonthlyExclusion, MorningHallProfile,
    MorningStudentProfile, MorningTeacherAttendance, PlacementLog, Program, ProgramEnrollment,
    PromotionLog, TrackChangeLog)
from .scope import program_scope
from .services import change_track, issue_monthly, join_morning, join_summer, promote


class MorningData(BaseData):
    def setUp(self):
        super().setUp()
        settings = SiteSettings.get_settings()
        settings.morning_enabled = True
        settings.save()
        self.today = timezone.localdate()
        Program.objects.filter(pk='morning').update(study_days=[self.today.strftime('%A').lower()])
        self.year = AcademicYear.objects.create(name='Current', starts_on=self.today-timedelta(days=250), ends_on=self.today+timedelta(days=50), is_current=True)
        self.teacher = make_user('morning_teacher', 'teacher')
        self.other_teacher = make_user('other_teacher', 'teacher')
        self.grade = GradeLevel.objects.filter(stage__name='ابتدائي', order=0).get()
        self.mhall = self.make_hall('M1')

    def make_hall(self, name, track='curriculum', capacity=2, teacher=None, grade=None, year=None, gender='m'):
        hall = Hall.all_objects.create(program_id='morning', name=name, location='A', teacher=teacher or self.teacher, max_students=capacity)
        MorningHallProfile.objects.create(hall=hall, grade=grade or self.grade, academic_year=year or self.year, gender=gender, track=track)
        return hall

    def child(self, name='Child', age=7, gender='m'):
        student = Student.all_objects.create(program_id='morning', first_name=name, last_name='Family', parent=self.parent,
            date_of_birth=years_ago(age), gender=gender, mobile='01012345678', emergency_phone='01012345679')
        join_morning(self.parent, student, self.grade, 'curriculum')
        student.refresh_from_db()
        return student

    def finish_year(self):
        self.year.ends_on = self.today - timedelta(days=1)
        self.year.save()


class MorningTests(MorningData):
    def test_summer_default_manager_and_rules_unchanged(self):
        child = self.child(age=3)
        self.assertEqual(Student.objects.count(), 1)
        self.assertEqual(Hall.objects.count(), 1)
        self.assertIsNone(child.age_group_id)
        self.assertEqual(child.hall_id, self.mhall.pk)
        self.assertFalse(self.hall.accepts_student(child)[0])
        self.assertEqual(len(ALL_DAYS), 3)
        with program_scope('morning'):
            self.assertEqual(Student.objects.count(), 1)
            self.assertEqual(Hall.objects.count(), 1)
        self.assertTrue(self.hall.accepts_student(self.pending)[0])

    def test_assignment_balances_and_never_exceeds_capacity(self):
        second = self.make_hall('M2', capacity=1)
        a, b, c, d = [self.child(str(i)) for i in range(4)]
        self.assertEqual([a.hall_id, b.hall_id, c.hall_id], [self.mhall.pk, second.pk, self.mhall.pk])
        self.assertEqual(d.status, 'pending')
        self.assertIsNone(d.hall_id)
        self.assertEqual(self.mhall.get_current_students_count(), 2)

    def test_different_gender_grade_track_and_year_are_not_assigned(self):
        child = self.child(gender='f')
        self.assertIsNone(child.hall_id)
        self.assertEqual(child.status, 'pending')

    def test_join_has_no_spurious_summer_identity_or_enrollment(self):
        child = self.child()
        self.assertEqual(Student.all_objects.filter(pk=child.pk).count(), 1)
        self.assertEqual(child.program_enrollments.count(), 1)
        en = child.program_enrollments.get()
        self.assertEqual(en.program_id, 'morning')
        self.assertEqual(en.grade_id, self.grade.pk)

    def test_existing_summer_child_joins_morning_without_duplicate(self):
        original = self.pending.pk
        join_morning(self.parent, self.pending, self.grade, 'curriculum')
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.pk, original)
        self.assertEqual(self.pending.program_id, 'morning')
        self.assertEqual(self.pending.program_enrollments.count(), 2)
        self.assertIsNotNone(self.pending.program_enrollments.get(program_id='summer').ended_at)

    def test_summer_transition_preserves_morning_records_and_identity(self):
        child = self.child()
        en = child.program_enrollments.get()
        attendance = StudentAttendance.all_objects.create(program_id='morning', student=child, hall=self.mhall, status='late')
        self.finish_year()
        enrollment = join_summer(self.parent, child, [], '01088888888')
        child.refresh_from_db()
        en.refresh_from_db()
        attendance.refresh_from_db()
        self.assertEqual(Student.all_objects.count(), 2)
        self.assertEqual(child.program_id, 'summer')
        self.assertEqual(child.hall_id, self.hall.pk)
        self.assertEqual(child.parent_id, self.parent.pk)
        self.assertEqual(child.emergency_phone, '01088888888')
        self.assertEqual(attendance.program_id, 'morning')
        self.assertEqual(attendance.hall_id, self.mhall.pk)
        self.assertIsNotNone(en.ended_at)
        self.assertEqual(en.hall_id, self.mhall.pk)
        self.assertEqual(child.morning_profile.grade_id, self.grade.pk)
        self.assertEqual(join_summer(self.parent, child, []).pk, enrollment.pk)

    def test_parent_cannot_transfer_before_year_end_or_bypass_summer_age(self):
        child = self.child()
        with self.assertRaises(ValidationError):
            join_summer(self.parent, child, [])
        self.finish_year()
        child.date_of_birth = years_ago(1)
        child.save()
        with self.assertRaises(ValidationError):
            join_summer(self.parent, child, [])
        child.refresh_from_db()
        self.assertEqual(child.program_id, 'morning')

    def test_parent_cannot_use_another_parents_child(self):
        child = self.child()
        other = make_user('another_parent', 'parent')
        with self.assertRaises(PermissionDenied):
            join_summer(other, child, [])
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse('morning:join_summer', args=[child.pk])).status_code, 403)

    def test_switch_requires_service_and_import_cannot_overwrite_program(self):
        child = self.child()
        child.program_id = 'summer'
        with self.assertRaises(ValidationError):
            child.save()
        from students.resources import StudentResource
        with self.assertRaises(ValidationError):
            StudentResource().get_instance(None, {'id': child.pk})

    def test_track_change_is_director_only_and_keeps_log_and_placements(self):
        child = self.child()
        advanced = self.make_hall('Advanced', track='advanced')
        for actor in (self.parent, self.teacher, self.gs1):
            with self.assertRaises(PermissionDenied):
                change_track(actor, child, 'advanced', 'reason')
        change_track(self.manager, child, 'advanced', 'مستوى مناسب')
        child.refresh_from_db()
        self.assertEqual(child.hall_id, advanced.pk)
        log = TrackChangeLog.objects.get(student=child)
        self.assertEqual(log.old_hall_id, self.mhall.pk)
        self.assertEqual(log.new_hall_id, advanced.pk)
        self.assertEqual(child.program_enrollments.get().placements.count(), 2)

    def test_supervisors_with_extra_permissions_are_denied_morning(self):
        child = self.child()
        RolePermission.objects.create(role=self.gs1.role, resource='students', action='change')
        RolePermission.objects.create(role=self.gs1.role, resource='evaluations', action='view')
        self.client.force_login(self.gs1)
        for url in [reverse('morning:dashboard'), reverse('morning:portal'), reverse('morning:history', args=[child.program_enrollments.get().pk])]:
            self.assertEqual(self.client.get(url).status_code, 403)
        from accounts.permissions import user_can_access_student, user_can_access_hall
        self.assertFalse(user_can_access_student(self.gs1, child))
        self.assertFalse(user_can_access_hall(self.gs1, self.mhall))

    def test_teacher_cannot_access_other_hall_or_monthly_controls(self):
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(reverse('morning:hall_day', args=[self.mhall.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('morning:monthly')).status_code, 403)

    def test_late_attendance_is_recorded_automatically_and_idempotently(self):
        child = self.child()
        self.client.force_login(self.teacher)
        Program.objects.filter(pk='morning').update(study_days=[self.today.strftime('%A').lower()])
        late = timezone.make_aware(datetime.combine(self.today, time(9, 5)))
        url = reverse('morning:hall_day', args=[self.mhall.pk])
        with patch('morning.views.timezone.localtime', return_value=late):
            response = self.client.post(url, {'action': 'present', 'students': [child.pk, self.pending.pk]})
        self.assertEqual(response.status_code, 302)
        record = StudentAttendance.all_objects.get(program_id='morning', student=child)
        self.assertEqual(record.arrival_time, time(9, 5))
        self.assertEqual(record.status, 'late')
        self.client.post(url, {'action': 'present', 'students': [child.pk]})
        record.refresh_from_db()
        self.assertEqual(record.arrival_time, time(9, 5))
        self.assertFalse(StudentAttendance.objects.filter(student=self.pending).exists())

    def test_program_attendance_does_not_collide_same_day(self):
        child = self.child()
        StudentAttendance.all_objects.create(student=child, hall=self.mhall, program_id='morning', date=self.today)
        self.finish_year()
        join_summer(self.parent, child, [])
        StudentAttendance.objects.create(student=child, hall=self.hall, date=self.today)
        self.assertEqual(StudentAttendance.all_objects.filter(student=child).count(), 2)

    def test_teacher_can_attend_both_programs_same_day(self):
        self.client.force_login(self.teacher)
        StaffAttendance.objects.create(staff=self.teacher, date=self.today)
        self.client.post(reverse('morning:teacher_clock'), {'action': 'in'})
        self.assertTrue(MorningTeacherAttendance.objects.get(teacher=self.teacher).check_in)
        self.assertEqual(StaffAttendance.objects.filter(staff=self.teacher).count(), 1)

    def test_promotion_dry_run_then_execution_and_rerun(self):
        child = self.child()
        self.finish_year()
        target = AcademicYear.objects.create(name='Next', starts_on=self.today+timedelta(days=1), ends_on=self.today+timedelta(days=300))
        newhall = self.make_hall('NextHall', grade=self.grade.next_grade, year=target)
        output = StringIO()
        call_command('promote_students', from_year=self.year.name, to_year=target.name, dry_run=True, stdout=output)
        self.assertIn('DRY RUN', output.getvalue())
        self.assertEqual(PromotionLog.objects.count(), 0)
        self.assertEqual(promote(self.year, target), 1)
        child.refresh_from_db()
        self.assertEqual(child.morning_profile.grade_id, self.grade.next_grade_id)
        self.assertEqual(child.hall_id, newhall.pk)
        self.assertEqual(promote(self.year, target), 0)
        self.assertEqual(PromotionLog.objects.count(), 1)

    def test_promotion_while_in_summer_preserves_summer_hall(self):
        child = self.child()
        self.finish_year()
        join_summer(self.parent, child, [])
        target = AcademicYear.objects.create(name='Next', starts_on=self.today+timedelta(days=1), ends_on=self.today+timedelta(days=300))
        self.assertEqual(promote(self.year, target), 1)
        child.refresh_from_db()
        self.assertEqual(child.program_id, 'summer')
        self.assertEqual(child.hall_id, self.hall.pk)
        self.assertEqual(child.morning_profile.grade_id, self.grade.next_grade_id)
        join_morning(self.parent, child, self.grade, 'advanced', target)
        child.refresh_from_db()
        self.assertEqual(child.morning_profile.grade_id, self.grade.next_grade_id)
        self.assertEqual(child.morning_profile.track, 'curriculum')

    def test_final_grade_archives_without_deleting_history(self):
        child = self.child()
        final = GradeLevel.objects.get(is_final=True)
        MorningStudentProfile.objects.filter(student=child).update(grade=final)
        self.finish_year()
        target = AcademicYear.objects.create(name='Next', starts_on=self.today+timedelta(days=1), ends_on=self.today+timedelta(days=300))
        promote(self.year, target)
        child.refresh_from_db()
        self.assertEqual(child.status, 'archived')
        self.assertIsNotNone(child.archived_at)
        self.assertTrue(ProgramEnrollment.objects.filter(student=child).exists())

    def test_monthly_certificates_director_exclusions_and_rerun(self):
        child = self.child()
        excluded = self.child('Excluded')
        month = (self.today.replace(day=1) - timedelta(days=1)).replace(day=1)
        ProgramEnrollment.objects.update(started_at=timezone.make_aware(datetime.combine(month, time.min)))
        template = CertificateTemplate.all_objects.create(program_id='morning', name='Monthly', created_by=self.manager)
        MonthlyExclusion.objects.create(student=excluded, month=month, reason='قرار المدير', decided_by=self.manager)
        with self.assertRaises(PermissionDenied):
            issue_monthly(self.teacher, month, template)
        self.assertEqual(issue_monthly(self.manager, month, template), 1)
        cert = IssuedCertificate.all_objects.get(student=child)
        self.assertTrue(cert.template.is_published)
        self.assertEqual(cert.program_id, 'morning')
        self.assertEqual(issue_monthly(self.manager, month, template), 0)
        self.assertEqual(MonthlyAward.objects.count(), 1)
        self.assertEqual(IssuedCertificate.objects.count(), 0)
        with self.assertRaises(ValidationError):
            issue_monthly(self.manager, self.today.replace(day=1), template)

    def test_parent_portal_groups_and_history_remains_after_switch(self):
        child = self.child()
        en = child.program_enrollments.get()
        self.client.force_login(self.parent)
        self.assertEqual(self.client.get(reverse('dashboard:parent')).status_code, 302)
        response = self.client.get(reverse('morning:portal'))
        self.assertContains(response, child.get_full_name())
        self.assertContains(response, self.pending.get_full_name())
        self.finish_year()
        join_summer(self.parent, child, [])
        self.assertEqual(self.client.get(reverse('morning:history', args=[en.pk])).status_code, 200)

    def test_new_registration_is_atomic_and_duplicate_protected(self):
        self.client.force_login(self.parent)
        data = {'first_name': 'New', 'last_name': 'Student', 'date_of_birth': years_ago(7), 'gender': 'm',
            'mobile': '01012345678', 'emergency_phone': '01012345679', 'stage': self.grade.stage_id,
            'grade': self.grade.pk, 'track': 'curriculum'}
        url = reverse('morning:join')
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertEqual(Student.all_objects.filter(first_name='New', last_name='Student').count(), 1)

    def test_pages_render_and_curriculum_registration_and_followup(self):
        child = self.child()
        for user, urls in [(self.manager, [reverse('morning:dashboard'), reverse('morning:portal'), reverse('morning:monthly'), reverse('morning:hall_create'), reverse('morning:template_create'), reverse('morning:reports')]),
                           (self.teacher, [reverse('morning:followup', args=[self.mhall.pk]), reverse('morning:evaluate', args=[child.pk]), reverse('morning:hall_day', args=[self.mhall.pk])]),
                           (self.parent, [reverse('morning:join_summer', args=[child.pk]), reverse('morning:join_existing', args=[child.pk])])]:
            self.client.force_login(user)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 200, url)
        self.client.force_login(self.teacher)
        url = reverse('morning:followup', args=[self.mhall.pk])
        self.assertEqual(self.client.post(url, {'homework': 'homework', 'memorization_task': 'task'}).status_code, 302)
        self.assertTrue(DailyFollowUp.all_objects.filter(program_id='morning', hall=self.mhall).exists())
        self.assertEqual(DailyFollowUp.objects.count(), 0)

    def test_morning_admin_is_director_only_and_proxies_are_scoped(self):
        child = self.child()
        self.manager.is_staff = True
        self.manager.save()
        self.client.force_login(self.manager)
        for name in ('morning_morningstudent_changelist', 'morning_morninghall_changelist', 'morning_morningstudentprofile_changelist', 'morning_program_changelist'):
            self.assertEqual(self.client.get(reverse('admin:' + name)).status_code, 200)
        response = self.client.get(reverse('admin:morning_morningstudent_changelist'))
        self.assertContains(response, child.get_full_name())
        self.assertNotContains(response, self.pending.get_full_name())
        for name, pk in [('morning_morninghall_change', self.mhall.pk), ('morning_morningstudent_change', child.pk)]:
            self.assertEqual(self.client.get(reverse('admin:' + name, args=[pk])).status_code, 200)
        self.gs1.is_staff = True
        self.gs1.is_superuser = True
        self.gs1.save()
        self.client.force_login(self.gs1)
        self.assertEqual(self.client.get(reverse('admin:morning_morningstudent_changelist')).status_code, 403)

    def test_reports_and_search_do_not_mix_programs(self):
        child = self.child('MorningOnly')
        StudentAttendance.objects.create(student=self.pending, hall=self.hall, status='absent')
        StudentAttendance.all_objects.create(program_id='morning', student=child, hall=self.mhall, status='present')
        self.client.force_login(self.manager)
        response = self.client.get(reverse('morning:reports'))
        self.assertEqual(response.context['counts']['total'], 1)
        response = self.client.get(reverse('morning:quick_search'), {'q': 'Morning'})
        self.assertEqual(len(response.json()['results']), 1)
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(reverse('morning:quick_search'), {'q': 'Morning'}).json()['results'], [])

    def test_audio_upload_is_scoped_and_remains_private_after_summer_transition(self):
        import tempfile
        from django.core.files.storage import FileSystemStorage
        from django.core.files.uploadedfile import SimpleUploadedFile
        from evaluations.models import AudioUpload, FollowUpMedia
        child = self.child()
        self.client.force_login(self.teacher)
        with tempfile.TemporaryDirectory() as folder, patch.object(AudioUpload._meta.get_field('file'), 'storage', FileSystemStorage(location=folder)):
            file = SimpleUploadedFile('recording.wav', b'RIFF' + b'\x00'*4 + b'WAVEfmt ' + b'\x00'*16, content_type='audio/wav')
            response = self.client.post(reverse('morning:audio_upload'), {'file': file})
            self.assertEqual(response.status_code, 201)
            url = response.json()['url']
            self.assertEqual(AudioUpload.all_objects.get().program_id, 'morning')
            self.assertEqual(AudioUpload.objects.count(), 0)
            followup = DailyFollowUp.all_objects.create(program_id='morning', hall=self.mhall, homework='Read', date=self.today)
            FollowUpMedia.objects.create(followup=followup, kind='audio', url=url)
            self.finish_year()
            join_summer(self.parent, child, [])
            self.client.force_login(self.parent)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            response.close()
            RolePermission.objects.create(role=self.gs1.role, resource='evaluations', action='view')
            self.client.force_login(self.gs1)
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_monthly_template_uses_existing_designer_and_issued_copy_is_immutable(self):
        template = CertificateTemplate.all_objects.create(program_id='morning', name='Monthly')
        self.client.force_login(self.manager)
        url = reverse('morning:template_design', args=[template.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url, {'name': 'New design'}).status_code, 302)
        template.refresh_from_db()
        self.assertEqual(template.name, 'New design')
        self.child()
        month = (self.today.replace(day=1)-timedelta(days=1)).replace(day=1)
        ProgramEnrollment.objects.update(started_at=timezone.make_aware(datetime.combine(month, time.min)))
        issue_monthly(self.manager, month, template)
        from .models import MonthlyCertificateBatch
        batch = MonthlyCertificateBatch.objects.get()
        self.assertEqual(self.client.get(reverse('morning:template_design', args=[batch.template_id])).status_code, 403)
        self.assertEqual(self.client.get(reverse('morning:batch_print', args=[batch.pk])).status_code, 200)
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse('morning:batch_print', args=[batch.pk])).status_code, 403)

    def test_final_grade_promotion_while_in_summer_archives_morning_only(self):
        child = self.child()
        MorningStudentProfile.objects.filter(student=child).update(grade=GradeLevel.objects.get(is_final=True))
        self.finish_year()
        join_summer(self.parent, child, [])
        target = AcademicYear.objects.create(name='Next', starts_on=self.today+timedelta(days=1), ends_on=self.today+timedelta(days=300))
        promote(self.year, target)
        child.refresh_from_db()
        self.assertEqual(child.program_id, 'summer')
        self.assertEqual(child.status, 'active')
        self.assertEqual(child.hall_id, self.hall.pk)
        enrollment = child.program_enrollments.get(program_id='morning')
        self.assertEqual(enrollment.status, 'archived')
        self.assertIsNotNone(enrollment.archived_at)

    def test_closed_registration_and_disabled_program_cannot_be_bypassed(self):
        settings = SiteSettings.get_settings()
        settings.allow_registration = False
        settings.save()
        with self.assertRaises(ValidationError):
            join_morning(self.parent, self.pending, self.grade, 'curriculum')
        settings.allow_registration = True
        settings.morning_enabled = False
        settings.save()
        with self.assertRaises(ValidationError):
            join_morning(self.parent, self.pending, self.grade, 'curriculum')

    def test_parent_can_join_summer_after_promotion_before_next_school_year_starts(self):
        child = self.child()
        self.finish_year()
        target = AcademicYear.objects.create(name='Next', starts_on=self.today+timedelta(days=60), ends_on=self.today+timedelta(days=300))
        self.make_hall('NextHall', grade=self.grade.next_grade, year=target)
        promote(self.year, target)
        join_summer(self.parent, child, [])
        child.refresh_from_db()
        self.assertEqual(child.program_id, 'summer')
        self.assertEqual(child.hall_id, self.hall.pk)
        self.assertEqual(child.morning_profile.academic_year_id, target.pk)
        self.assertEqual(child.morning_profile.grade_id, self.grade.next_grade_id)

    def test_renaming_academic_year_does_not_duplicate_or_break_enrollment(self):
        child = self.child()
        enrollment = child.program_enrollments.get()
        self.year.name = 'Renamed'
        self.year.save()
        enrollment_again = join_morning(self.parent, child, self.grade, 'curriculum')
        self.assertEqual(enrollment_again.pk, enrollment.pk)
        self.assertEqual(child.program_enrollments.count(), 1)

    def test_summer_staff_roster_excludes_morning_only_teachers(self):
        self.client.force_login(self.manager)
        url = reverse('attendance:staff_mark')
        response = self.client.get(url)
        ids = [row['user'].pk for row in response.context['staff_data']]
        self.assertNotIn(self.teacher.pk, ids)
        self.assertIn(self.other_teacher.pk, ids)  # preserves unassigned summer staff
        self.client.post(url, {'staff_ids': [str(self.teacher.pk)], 'attendance_action': 'present'})
        self.assertFalse(StaffAttendance.objects.filter(staff=self.teacher).exists())

    def test_legacy_summer_history_uses_original_registration_date_on_first_switch(self):
        past = self.today-timedelta(days=20)
        Student.all_objects.filter(pk=self.pending.pk).update(registration_date=past)
        self.pending.refresh_from_db()
        StudentAttendance.objects.create(student=self.pending, hall=self.hall, date=past)
        join_morning(self.parent, self.pending, self.grade, 'curriculum')
        summer = self.pending.program_enrollments.get(program_id='summer')
        self.assertEqual(timezone.localtime(summer.started_at).date(), past)
        self.client.force_login(self.parent)
        response = self.client.get(reverse('morning:history', args=[summer.pk]))
        self.assertEqual(len(response.context['attendances']), 1)

    def test_summer_after_graduation_retains_closed_morning_hall_and_end_date(self):
        child = self.child()
        MorningStudentProfile.objects.filter(student=child).update(grade=GradeLevel.objects.get(is_final=True))
        self.finish_year()
        target = AcademicYear.objects.create(name='Next', starts_on=self.today+timedelta(days=1), ends_on=self.today+timedelta(days=300))
        promote(self.year, target)
        enrollment = child.program_enrollments.get()
        closed_at = enrollment.ended_at
        join_summer(self.parent, child, [])
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.ended_at, closed_at)
        self.assertEqual(enrollment.status, 'archived')
        self.assertEqual(enrollment.hall_id, self.mhall.pk)
        self.assertEqual(child.program_enrollments.filter(program_id='morning').count(), 1)

    def test_failed_registration_does_not_leave_an_orphan_student(self):
        AcademicYear.objects.filter(pk=self.year.pk).update(is_current=False)
        self.client.force_login(self.parent)
        data = {'first_name': 'Orphan', 'last_name': 'Student', 'date_of_birth': years_ago(7), 'gender': 'm',
            'mobile': '01012345678', 'emergency_phone': '01012345679', 'stage': self.grade.stage_id,
            'grade': self.grade.pk, 'track': 'curriculum'}
        self.assertEqual(self.client.post(reverse('morning:join'), data).status_code, 200)
        self.assertFalse(Student.all_objects.filter(first_name='Orphan').exists())

    def test_old_summer_registration_detects_existing_morning_child(self):
        child = self.child()
        from students.forms import StudentRegistrationForm
        form = StudentRegistrationForm({'first_name': child.first_name, 'last_name': child.last_name,
            'date_of_birth': child.date_of_birth, 'gender': child.gender}, parent=self.parent)
        self.assertFalse(form.is_valid())

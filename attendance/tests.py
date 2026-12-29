from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import SiteSettings, User
from halls.models import Hall
from students.models import Student
from .models import StaffAttendance, StudentAttendance


@override_settings(TIME_ZONE='Africa/Cairo')
class AttendanceClockTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        SiteSettings.get_settings()
        cls.manager = User.objects.create(username='manager', role='general_manager')
        cls.teacher = User.objects.create(username='teacher', role='teacher')
        cls.other_teacher = User.objects.create(username='teacher2', role='teacher')
        cls.parent = User.objects.create(username='parent', role='parent')
        cls.hall = Hall.objects.create(name='Hall')
        cls.students = [Student.objects.create(
            first_name=f'Student{i}', last_name='Test', parent=cls.parent,
            hall=cls.hall, status='active', date_of_birth=date(2018, 1, 1)
        ) for i in range(2)]

    def setUp(self):
        self.client.force_login(self.manager)
        self.clock = patch('django.utils.timezone.now', return_value=datetime(
            2026, 12, 29, 10, 37, 42, tzinfo=dt_timezone.utc))
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.today = timezone.localdate()
        self.expected_time = time(12, 37)
        self.student_url = reverse('attendance:take', args=[self.hall.pk])
        self.staff_url = reverse('attendance:staff_mark')

    def student_record(self, student=None, **kwargs):
        return StudentAttendance.objects.create(
            student=student or self.students[0], hall=self.hall, date=self.today,
            **kwargs)

    def staff_payload(self, **kwargs):
        return {'staff_ids': [str(self.teacher.pk), str(self.other_teacher.pk)],
                'date': self.today.isoformat(), **kwargs}

    def test_single_arrival_only_records_selected_student(self):
        response = self.client.post(self.student_url, {
            'attendance_action': f'arrive:{self.students[0].pk}'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(StudentAttendance.objects.count(), 1)
        rec = StudentAttendance.objects.get()
        self.assertEqual(rec.arrival_time, self.expected_time)
        self.assertIsNone(rec.departure_time)

    def test_bulk_arrival_keeps_existing_times_and_stamps_new_students(self):
        rec = self.student_record(status='present', arrival_time=time(9, 5))
        self.client.post(self.student_url, {'attendance_action': 'present_all'})
        rec.refresh_from_db()
        self.assertEqual(rec.arrival_time, time(9, 5))
        self.assertEqual(StudentAttendance.objects.get(
            student=self.students[1]).arrival_time, self.expected_time)

    def test_bulk_departure_skips_absent_and_never_recorded_students(self):
        rec = self.student_record(status='late', arrival_time=time(11))
        self.client.post(self.student_url, {'attendance_action': 'depart_all'})
        rec.refresh_from_db()
        self.assertEqual(rec.status, 'late')
        self.assertEqual(rec.arrival_time, time(11))
        self.assertEqual(rec.departure_time, self.expected_time)
        self.assertEqual(StudentAttendance.objects.count(), 1)
        rec.status = 'absent'
        rec.arrival_time = rec.departure_time = None
        rec.save()
        self.client.post(self.student_url, {'attendance_action': 'depart_all'})
        rec.refresh_from_db()
        self.assertIsNone(rec.departure_time)

    def test_single_departure_and_repeat_preserve_recorded_times(self):
        rec = self.student_record(status='present', arrival_time=time(10), departure_time=time(12))
        self.client.post(self.student_url, {'attendance_action': f'depart:{rec.student_id}'})
        rec.refresh_from_db()
        self.assertEqual(rec.departure_time, time(12))

    def test_manual_save_stamps_present_but_not_absent(self):
        self.client.post(self.student_url, {
            f'status_{self.students[0].pk}': 'present',
            f'status_{self.students[1].pk}': 'absent'})
        self.assertEqual(StudentAttendance.objects.get(
            student=self.students[0]).arrival_time, self.expected_time)
        self.assertIsNone(StudentAttendance.objects.get(student=self.students[1]).arrival_time)

    def test_student_action_cannot_access_another_hall(self):
        other = Hall.objects.create(name='Other')
        self.students[1].hall = other
        self.students[1].save()
        self.client.post(self.student_url, {'attendance_action': f'arrive:{self.students[1].pk}'})
        self.assertFalse(StudentAttendance.objects.exists())
        self.client.force_login(self.parent)
        self.assertEqual(self.client.post(self.student_url, {
            'attendance_action': 'present_all'}).status_code, 403)

    def test_staff_bulk_arrival_and_departure(self):
        self.client.post(self.staff_url, self.staff_payload(attendance_action='present_all'))
        self.assertEqual(StaffAttendance.objects.count(), 2)
        self.assertEqual(set(StaffAttendance.objects.values_list('check_in', flat=True)), {self.expected_time})
        self.client.post(self.staff_url, self.staff_payload(attendance_action='depart_all'))
        self.assertEqual(set(StaffAttendance.objects.values_list('check_out', flat=True)), {self.expected_time})

    def test_staff_single_action_ignores_other_staff_and_invalid_ids(self):
        payload = self.staff_payload(attendance_action=f'arrive:{self.teacher.pk}')
        payload['staff_ids'] += ['bad', str(self.parent.pk), str(self.teacher.pk)]
        self.client.post(self.staff_url, payload)
        self.assertEqual(StaffAttendance.objects.count(), 1)
        self.assertEqual(StaffAttendance.objects.get().staff_id, self.teacher.pk)

    def test_staff_departure_does_not_invent_attendance(self):
        self.client.post(self.staff_url, self.staff_payload(attendance_action='depart_all'))
        self.assertFalse(StaffAttendance.objects.exists())

    def test_past_staff_date_does_not_get_current_time(self):
        payload = self.staff_payload(attendance_action='present_all')
        payload['date'] = (self.today - timedelta(days=1)).isoformat()
        self.client.post(self.staff_url, payload)
        self.assertEqual(set(StaffAttendance.objects.values_list('check_in', flat=True)), {None})

    def test_duplicate_mobile_and_desktop_fields_and_manual_times(self):
        payload = self.staff_payload()
        payload[f'check_in_{self.teacher.pk}'] = ['08:15', '']
        payload[f'notes_{self.teacher.pk}'] = ['Note', '']
        self.client.post(self.staff_url, payload)
        rec = StaffAttendance.objects.get(staff=self.teacher)
        self.assertEqual(rec.check_in, time(8, 15))
        self.assertEqual(rec.notes, 'Note')

    def test_local_calendar_date_is_used_near_utc_midnight(self):
        with patch('django.utils.timezone.now', return_value=datetime(
                2026, 12, 29, 23, 15, tzinfo=dt_timezone.utc)):
            self.client.post(self.student_url, {'attendance_action': 'present_all'})
        self.assertEqual(set(StudentAttendance.objects.values_list('date', flat=True)), {date(2026, 12, 30)})
        self.assertEqual(set(StudentAttendance.objects.values_list('arrival_time', flat=True)), {time(1, 15)})

    def test_attendance_pages_render_clock_controls(self):
        for url in [self.student_url, self.staff_url]:
            response = self.client.get(url)
            self.assertEqual(response.headers['Referrer-Policy'], 'strict-origin-when-cross-origin')
            self.assertContains(response, 'data-auto-attendance="true"')
            self.assertContains(response, 'js/attendance.js')
            self.assertContains(response, 'value="depart_all"')

"""
اختبارات الإصلاحات الأساسية — شغّلها بـ:  python manage.py test
"""
from datetime import date

from django.test import TestCase
from django.urls import reverse

from accounts.models import User, SiteSettings, GeneralSupervisorHallAssignment
from accounts.permissions import user_can_access_student
from attendance.models import StudentAttendance
from halls.models import Hall, ScheduleTemplate, ScheduleTemplateEntry, Subject
from quran.models import Surah
from students.models import AgeGroup, Student


def make_user(username, role, password='Pass-1234', **extra):
    u = User(username=username, role=role, first_name=username, **extra)
    u.set_password(password)
    u.save()
    return u


def years_ago(n):
    t = date.today()
    return t.replace(year=t.year - n)


class BaseData(TestCase):
    fixtures = ['surahs']

    @classmethod
    def setUpTestData(cls):
        SiteSettings.get_settings()
        cls.manager = make_user('boss', User.ROLE_GENERAL_MANAGER)
        cls.gs1 = make_user('gs1', User.ROLE_GENERAL_SUPERVISOR)
        cls.gs2 = make_user('gs2', User.ROLE_GENERAL_SUPERVISOR)
        cls.hs = make_user('hs', User.ROLE_HALL_SUPERVISOR)
        cls.parent = make_user('dad', User.ROLE_PARENT, phone='01011112222')
        cls.group = AgeGroup.objects.create(name='صغار', min_age=5, max_age=10)
        cls.hall = Hall.objects.create(name='قاعة 1', location='أ', age_group=cls.group,
                                       max_students=2, supervisor=cls.hs)
        GeneralSupervisorHallAssignment.objects.create(hall=cls.hall, supervisor=cls.gs1)
        GeneralSupervisorHallAssignment.objects.create(hall=cls.hall, supervisor=cls.gs2)
        cls.pending = Student.objects.create(first_name='عمر', last_name='خالد', parent=cls.parent,
                                             date_of_birth=years_ago(7))


class LoginTests(BaseData):
    def test_login_with_phone_and_arabic_digits(self):
        r = self.client.post(reverse('accounts:login'), {'username': '٠١٠١١١١٢٢٢٢', 'password': 'Pass-1234'})
        self.assertRedirects(r, reverse('accounts:dashboard'), fetch_redirect_response=False)

    def test_login_next_is_safe(self):
        r = self.client.post(reverse('accounts:login'),
                             {'username': 'dad', 'password': 'Pass-1234', 'next': 'https://evil.com/'})
        self.assertEqual(r['Location'], reverse('accounts:dashboard'))
        self.client.logout()
        r = self.client.post(reverse('accounts:login'),
                             {'username': 'dad', 'password': 'Pass-1234', 'next': '/dashboard/parent/'})
        self.assertEqual(r['Location'], '/dashboard/parent/')

    def test_wrong_password_and_inactive_message(self):
        r = self.client.post(reverse('accounts:login'), {'username': 'dad', 'password': 'x'})
        self.assertContains(r, 'غير صحيحة')
        make_user('off', User.ROLE_TEACHER, is_active=False)
        r = self.client.post(reverse('accounts:login'), {'username': 'off', 'password': 'Pass-1234'})
        self.assertContains(r, 'موقوف')

    def test_superuser_becomes_general_manager(self):
        su = User.objects.create_superuser('root', 'r@x.com', 'Pass-1234')
        self.assertEqual(su.role, User.ROLE_GENERAL_MANAGER)


class PermissionTests(BaseData):
    def test_unassigned_student_access(self):
        self.assertTrue(user_can_access_student(self.manager, self.pending))
        self.assertTrue(user_can_access_student(self.parent, self.pending))
        self.assertFalse(user_can_access_student(self.hs, self.pending))

    def test_manager_can_manual_assign_pending_student(self):
        self.client.force_login(self.manager)
        r = self.client.post(reverse('students:manual_assign', args=[self.pending.pk]), {'hall_id': self.hall.pk})
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.hall, self.hall)

    def test_general_supervisor_cannot_assign_to_foreign_hall(self):
        other = Hall.objects.create(name='قاعة غريبة', location='ب', age_group=self.group)
        s = Student.objects.create(first_name='زيد', last_name='خالد', parent=self.parent,
                                   date_of_birth=years_ago(7), hall=self.hall, status='active')
        self.client.force_login(self.gs1)
        self.client.post(reverse('students:manual_assign', args=[s.pk]), {'hall_id': other.pk})
        s.refresh_from_db()
        self.assertEqual(s.hall, self.hall)

    def test_hall_save_by_supervisor_keeps_colleagues(self):
        self.client.force_login(self.gs1)
        r = self.client.get(reverse('halls:update', args=[self.hall.pk]))
        form = r.context['form']
        data = {k: ('' if v is None else v) for k, v in form.initial.items()
                if k in form.fields and not isinstance(v, (list, tuple)) and not hasattr(v, 'all')}
        data.update(name='قاعة 1', location='أ', age_group=self.group.pk, max_students=2,
                    current_juz=30, required_completed_juz_count=0, is_active='on',
                    supervisor=self.hs.pk, general_supervisors=[self.gs1.pk])
        data = {k: (v.pk if hasattr(v, 'pk') else v) for k, v in data.items()}
        self.client.post(reverse('halls:update', args=[self.hall.pk]), data)
        ids = set(self.hall.general_supervisor_assignments.values_list('supervisor_id', flat=True))
        self.assertEqual(ids, {self.gs1.pk, self.gs2.pk})


class PublicRegisterTests(BaseData):
    def payload(self, **over):
        d = {
            'parent-first_name': 'حسام', 'parent-last_name': 'محمود', 'parent-username': 'hossam',
            'parent-phone': '٠١٠٩٨٧٦٥٤٣٢', 'parent-password': 'Quran2026!', 'parent-password_confirm': 'Quran2026!',
            'student-first_name': 'مالك', 'student-last_name': 'حسام محمود',
            'student-date_of_birth': years_ago(8).isoformat(),
            'student-memorized_surahs': list(Surah.objects.filter(juz=30).values_list('pk', flat=True)),
        }
        d.update(over)
        return d

    def test_parent_name_not_overwritten_by_student_name(self):
        r = self.client.post(reverse('home'), self.payload())
        self.assertRedirects(r, reverse('dashboard:parent'), fetch_redirect_response=False)
        p = User.objects.get(username='hossam')
        self.assertEqual((p.first_name, p.last_name, p.phone), ('حسام', 'محمود', '01098765432'))
        child = p.children.get()
        self.assertEqual(child.first_name, 'مالك')
        self.assertEqual(child.get_completed_juz_count(), 1)

    def test_invalid_student_creates_no_parent(self):
        r = self.client.post(reverse('home'), self.payload(**{'student-date_of_birth': years_ago(40).isoformat()}))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username='hossam').exists())

    def test_weak_password_rejected(self):
        r = self.client.post(reverse('home'), self.payload(**{'parent-password': '123456', 'parent-password_confirm': '123456'}))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username='hossam').exists())

    def test_logged_in_parent_redirected_to_add_child(self):
        self.client.force_login(self.parent)
        self.assertRedirects(self.client.get(reverse('home')), reverse('students:register'),
                             fetch_redirect_response=False)


class RobustnessTests(BaseData):
    def test_bad_query_params_do_not_500(self):
        self.client.force_login(self.manager)
        for url in ['/attendance/report/?hall=abc', '/halls/all-schedules/?hall=x&template=y',
                    '/evaluations/followup/add/?hall=zz']:
            r = self.client.get(url)
            self.assertLess(r.status_code, 500, url)

    def test_attendance_rejects_bad_status_and_time(self):
        s = Student.objects.create(first_name='بلال', last_name='حسن', parent=self.parent,
                                   date_of_birth=years_ago(7), hall=self.hall, status='active')
        self.client.force_login(self.manager)
        r = self.client.post(reverse('attendance:take', args=[self.hall.pk]),
                             {f'status_{s.pk}': 'HACKED', f'arrival_time_{s.pk}': '25:99'})
        self.assertLess(r.status_code, 500)
        a = StudentAttendance.objects.get(student=s)
        self.assertEqual(a.status, StudentAttendance.STATUS_ABSENT)
        self.assertIsNone(a.arrival_time)

    def test_schedule_template_clash_is_validation_error(self):
        tmpl = ScheduleTemplate.objects.create(name='موحد')
        subj = Subject.objects.create(name='تحفيظ')
        ScheduleTemplateEntry.objects.create(template=tmpl, subject=subj, day='sunday',
                                             start_time='16:00', end_time='17:00')
        self.client.force_login(self.manager)
        r = self.client.post(reverse('halls:template_entry_add', args=[tmpl.pk]),
                             {'day': 'sunday', 'subject': subj.pk, 'start_time': '16:30', 'end_time': '17:30'})
        self.assertLess(r.status_code, 500)
        self.assertEqual(tmpl.entries.count(), 1)


class ParentHallChangeTests(BaseData):
    def test_parent_cannot_move_child_into_unsuitable_hall(self):
        strict = Hall.objects.create(name='قاعة الختمة', location='ج', age_group=self.group,
                                     required_completed_juz_count=10)
        s = Student.objects.create(first_name='نوح', last_name='خالد', parent=self.parent,
                                   date_of_birth=years_ago(7), hall=self.hall, status='active')
        self.client.force_login(self.parent)
        r = self.client.post(reverse('dashboard:parent_student_edit', args=[s.pk]), {
            'first_name': s.first_name, 'last_name': s.last_name,
            'date_of_birth': s.date_of_birth.isoformat(), 'selected_hall': strict.pk,
        })
        self.assertEqual(r.status_code, 200)
        s.refresh_from_db()
        self.assertEqual(s.hall, self.hall)


class DashboardUrlTests(BaseData):
    def test_dashboard_with_trailing_slash_redirects_by_role(self):
        self.client.force_login(self.parent)
        r = self.client.get('/dashboard/')
        self.assertRedirects(r, reverse('dashboard:parent'), fetch_redirect_response=False)

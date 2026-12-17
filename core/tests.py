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

    def setUp(self):
        from students.age_policy import clear_cache
        clear_cache()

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
            'student-first_name': 'مالك', 'student-last_name': 'حسام محمود', 'student-gender': 'm',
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

    def test_single_full_name_field_is_split(self):
        data = self.payload()
        for k in ('parent-first_name', 'parent-last_name', 'student-first_name', 'student-last_name'):
            data.pop(k)
        data.update({'parent-full_name': 'عمرو محمد طوسون', 'student-full_name': '  أدهم  عمرو محمد طوسون '})
        r = self.client.post(reverse('home'), data)
        self.assertRedirects(r, reverse('dashboard:parent'), fetch_redirect_response=False)
        p = User.objects.get(username='hossam')
        self.assertEqual((p.first_name, p.last_name), ('عمرو', 'محمد طوسون'))
        child = p.children.get()
        self.assertEqual((child.first_name, child.last_name), ('أدهم', 'عمرو محمد طوسون'))

    def test_full_name_too_short_is_rejected(self):
        data = self.payload(**{'student-full_name': 'أدهم'})
        r = self.client.post(reverse('home'), data)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username='hossam').exists())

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
            'first_name': s.first_name, 'last_name': s.last_name, 'gender': 'm',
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


class UnifiedScheduleTests(BaseData):
    """الجدول الموحد: إنشاء، حفظ الحصص، اختيار القاعات، الصلاحيات."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.quran = Subject.objects.create(name='حفظ')
        cls.tajweed = Subject.objects.create(name='تجويد')
        cls.hall2 = Hall.objects.create(name='قاعة 2', location='ب', age_group=cls.group)
        GeneralSupervisorHallAssignment.objects.create(hall=cls.hall2, supervisor=cls.gs2)

    def grid(self, tmpl, rows):
        data = {'start': [], 'end': [], 'cell_sunday': [], 'cell_tuesday': [], 'cell_thursday': []}
        for start, end, sun, tue, thu in rows:
            data['start'].append(start); data['end'].append(end)
            data['cell_sunday'].append(sun); data['cell_tuesday'].append(tue); data['cell_thursday'].append(thu)
        return self.client.post(reverse('halls:unified_grid', args=[tmpl.pk]), data)

    def test_full_flow_and_ordering(self):
        self.client.force_login(self.manager)
        self.client.post(reverse('halls:unified_create'), {'name': 'الموحد'})
        tmpl = ScheduleTemplate.objects.get(name='الموحد')
        q, t = str(self.quran.pk), str(self.tajweed.pk)
        self.grid(tmpl, [('17:00', '17:45', t, t, ''), ('16:00', '16:45', q, q, q)])
        self.assertEqual(tmpl.entries.count(), 5)
        periods = tmpl.get_periods()
        self.assertEqual([str(p['start'])[:5] for p in periods], ['16:00', '17:00'])
        self.assertIsNone(periods[1]['cells']['thursday'])

        self.client.post(reverse('halls:unified_halls', args=[tmpl.pk]), {'halls': [self.hall.pk, self.hall2.pk]})
        self.hall.refresh_from_db()
        self.assertEqual(self.hall.schedule_template, tmpl)
        days = [e.day for e in self.hall.get_effective_sessions()]
        self.assertEqual(days, sorted(days, key=['sunday', 'tuesday', 'thursday'].index))
        r = self.client.get(reverse('halls:unified_detail', args=[tmpl.pk]))
        self.assertEqual(r.status_code, 200)

    def test_overlap_rejected_and_nothing_saved(self):
        self.client.force_login(self.manager)
        tmpl = ScheduleTemplate.objects.create(name='س')
        q = str(self.quran.pk)
        self.grid(tmpl, [('16:00', '16:45', q, q, q)])
        self.grid(tmpl, [('16:00', '16:45', q, q, q), ('16:30', '17:00', q, '', '')])
        self.assertEqual(tmpl.entries.count(), 3)  # بقي الحفظ السابق كما هو
        self.grid(tmpl, [('17:00', '16:00', q, '', '')])
        self.assertEqual(tmpl.entries.count(), 3)

    def test_default_template_is_unique_and_preselected(self):
        a = ScheduleTemplate.objects.create(name='أ', is_default=True)
        b = ScheduleTemplate.objects.create(name='ب', is_default=True)
        a.refresh_from_db()
        self.assertFalse(a.is_default)
        self.assertEqual(ScheduleTemplate.get_default(), b)
        from halls.forms import HallForm
        self.assertEqual(HallForm(user=self.manager).initial.get('schedule_template'), b.pk)

    def test_supervisor_scope(self):
        tmpl = ScheduleTemplate.objects.create(name='س')
        self.client.force_login(self.gs1)  # gs1 مسؤول عن hall فقط
        self.client.post(reverse('halls:unified_halls', args=[tmpl.pk]), {'halls': [self.hall.pk, self.hall2.pk]})
        self.assertEqual(list(tmpl.halls.all()), [self.hall])
        # لا يستطيع حذف الجدول
        self.client.post(reverse('halls:unified_settings', args=[tmpl.pk]), {'action': 'delete'})
        self.assertTrue(ScheduleTemplate.objects.filter(pk=tmpl.pk).exists())
        # جدول تتبعه قاعة خارج صلاحياته لا يُعدّل
        self.hall2.schedule_template = tmpl; self.hall2.save()
        self.grid(tmpl, [('16:00', '16:45', str(self.quran.pk), '', '')])
        self.assertEqual(tmpl.entries.count(), 0)
        # المشرف على قاعة ومعلم لا يصلون للصفحة
        self.client.force_login(self.hs)
        r = self.client.get(reverse('halls:unified'))
        self.assertNotEqual(r.status_code, 200)

    def test_convert_hall_schedule(self):
        from datetime import time
        from halls.models import HallSchedule
        HallSchedule.objects.create(hall=self.hall, subject=self.quran, day='sunday',
                                    start_time=time(16), end_time=time(16, 45))
        self.client.force_login(self.manager)
        self.client.post(reverse('halls:unified_from_hall', args=[self.hall.pk]))
        self.hall.refresh_from_db()
        self.assertIsNotNone(self.hall.schedule_template)
        self.assertEqual(self.hall.schedule_template.entries.count(), 1)


class AdvancedClassificationTests(BaseData):
    """من حفظ بعد آخر جزء في التصنيف (افتراضياً جزء 23 — الزمر) يذهب لقاعة مستوى أعلى."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.group.max_age = 15; cls.group.save()
        cls.normal = Hall.objects.create(name='عادية', location='أ', age_group=cls.group,
                                         current_juz=22, required_completed_juz_count=0)
        cls.adv = Hall.objects.create(name='مستوى أعلى', location='أ', age_group=cls.group,
                                      current_juz=25, required_completed_juz_count=5, is_advanced=True)

    def student_with(self, juz_from):
        s = Student.objects.create(first_name='ط', last_name='ب', parent=self.parent, date_of_birth=years_ago(9))
        s.memorized_surahs.set(Surah.objects.filter(juz__gte=juz_from))
        return s

    def test_threshold(self):
        from students.utils import auto_assign_hall, is_beyond_classification
        self.assertFalse(is_beyond_classification(7, 23))
        self.assertTrue(is_beyond_classification(8, 23))
        beyond = self.student_with(23)      # أتمّ 30..23 (8 أجزاء) → بعد الزمر
        hall, _ = auto_assign_hall(beyond)
        self.assertEqual(hall, self.adv)

    def test_beyond_never_goes_to_normal_hall(self):
        from students.utils import auto_assign_hall
        self.adv.is_active = False; self.adv.save()
        s = self.student_with(23)
        hall, msg = auto_assign_hall(s)
        self.assertIsNone(hall)
        self.assertIn('مستوى أعلى', msg)
        self.assertEqual(s.status, Student.STATUS_REJECTED)

    def test_setting_changes_threshold(self):
        from students.utils import auto_assign_hall
        st = SiteSettings.get_settings(); st.classification_last_juz = 25; st.save()
        s = self.student_with(25)           # أتمّ 30..25 → بعد جزء الشورى
        hall, _ = auto_assign_hall(s)
        self.assertEqual(hall, self.adv)

    def test_migration_marks_named_halls(self):
        from importlib import import_module
        from django.apps import apps
        h = Hall.objects.create(name='جزء "مستوى أعلى من الحفظ" قاعة 9', location='أ')
        import_module('halls.migrations.0007_hall_is_advanced').mark_existing_advanced_halls(apps, None)
        h.refresh_from_db()
        self.assertTrue(h.is_advanced)


class RegistrationRulesTests(BaseData):
    """منع التكرار، حد السن 3 سنوات ونصف بتاريخ احتساب السن، والحذف من الكشوف."""

    def form(self, **kw):
        from students.forms import StudentRegistrationForm
        data = {'first_name': 'عبدالله', 'last_name': 'محمد أحمد', 'date_of_birth': years_ago(7), 'gender': 'm'}
        data.update(kw)
        return StudentRegistrationForm(data=data)

    def test_duplicate_name_variants_blocked(self):
        Student.objects.create(first_name='عبد الله', last_name='محمد احمد', parent=self.parent,
                               date_of_birth=years_ago(7))
        f = self.form()
        self.assertFalse(f.is_valid())
        self.assertIn('مسجل بالفعل', str(f.errors))
        # تاريخ ميلاد مختلف = طفل آخر
        self.assertTrue(self.form(date_of_birth=years_ago(8)).is_valid(), self.form(date_of_birth=years_ago(8)).errors)

    def test_min_age_three_and_half_at_reference_date(self):
        st = SiteSettings.get_settings()
        st.min_age_months = 42
        ref = date(date.today().year + 1, 7, 1)          # بداية التسجيل: 1 يوليو القادم
        st.age_reference_date = ref
        st.save()
        # 3 سنوات و7 أشهر في 1 يوليو → مقبول (حتى لو كان عمره اليوم أقل من 3 سنوات)
        self.assertTrue(self.form(date_of_birth=date(ref.year - 4, 12, 1)).is_valid())
        # 3 سنوات و5 أشهر → مرفوض برسالة توضح السن
        f = self.form(date_of_birth=date(ref.year - 3, 2, 1))
        self.assertFalse(f.is_valid())
        self.assertIn('3 سنوات ونصف', str(f.errors))
        # الطالب يُصنَّف بسنه في تاريخ الاحتساب
        s = Student(first_name='ع', last_name='ب', date_of_birth=date(ref.year - 4, 12, 1))
        self.assertEqual(s.calculate_age(), 3)

    def test_remove_and_restore_updates_counts(self):
        s = Student.objects.create(first_name='زيد', last_name='علي', parent=self.parent,
                                   date_of_birth=years_ago(7), hall=self.hall, status=Student.STATUS_ACTIVE)
        self.client.force_login(self.manager)
        r = self.client.get(reverse('students:list'))
        before = r.context['count_current']
        self.client.post(reverse('students:remove', args=[s.pk]), {'reason': 'absence'})
        s.refresh_from_db()
        self.assertEqual(s.status, Student.STATUS_WITHDRAWN)
        self.assertIsNone(s.hall)
        r = self.client.get(reverse('students:list'))
        self.assertEqual(r.context['count_current'], before - 1)
        self.assertNotIn(s, list(r.context['students']))
        self.client.post(reverse('students:restore', args=[s.pk]))
        s.refresh_from_db()
        self.assertEqual((s.status, s.hall), (Student.STATUS_ACTIVE, self.hall))

    def test_supervisor_cannot_remove_foreign_student(self):
        other = Hall.objects.create(name='غريبة', location='ب', age_group=self.group)
        s = Student.objects.create(first_name='زيد', last_name='علي', parent=self.parent,
                                   date_of_birth=years_ago(7), hall=other, status=Student.STATUS_ACTIVE)
        self.client.force_login(self.gs1)
        self.client.post(reverse('students:remove', args=[s.pk]))
        s.refresh_from_db()
        self.assertEqual(s.status, Student.STATUS_ACTIVE)

    def test_duplicates_page_and_merge(self):
        p2 = make_user('dad2', User.ROLE_PARENT, phone='01099998888', last_name='')
        p2.first_name = self.parent.first_name; p2.save()
        Student.objects.create(first_name='مريم', last_name='س', parent=p2, date_of_birth=years_ago(6))
        self.client.force_login(self.manager)
        r = self.client.get(reverse('students:duplicates'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.context['parent_groups']), 1)
        self.client.post(reverse('students:merge_parents'), {'keep': self.parent.pk, 'drop': p2.pk})
        p2.refresh_from_db()
        self.assertFalse(p2.is_active)
        self.assertTrue(self.parent.children.filter(first_name='مريم').exists())


class DuplicatesBulkTests(BaseData):
    def _twins(self, parent2=None):
        a = Student.objects.create(first_name='يوسف', last_name='خالد علي', parent=self.parent,
                                   date_of_birth=years_ago(8), hall=self.hall, status=Student.STATUS_ACTIVE)
        b = Student.objects.create(first_name='يوسف', last_name='خالد على', parent=parent2 or self.parent,
                                   date_of_birth=a.date_of_birth, hall=self.hall, status=Student.STATUS_ACTIVE)
        return a, b

    def test_page_lists_groups_with_suggested_keeper(self):
        a, b = self._twins()
        StudentAttendance.objects.create(student=b, hall=self.hall, date=date(2026, 7, 1), status='present')
        self.client.force_login(self.manager)
        r = self.client.get(reverse('students:duplicates'))
        self.assertEqual(r.status_code, 200)
        g = r.context['student_groups'][0]
        self.assertEqual(g['keeper'], b)          # الأكثر بيانات
        self.assertTrue(g['same_parent'])

    def test_bulk_merge_moves_data_and_removes_copy(self):
        a, b = self._twins()
        StudentAttendance.objects.create(student=a, hall=self.hall, date=date(2026, 7, 1), status='present')
        StudentAttendance.objects.create(student=b, hall=self.hall, date=date(2026, 7, 1), status='absent')  # تعارض
        StudentAttendance.objects.create(student=b, hall=self.hall, date=date(2026, 7, 2), status='present')
        b.memorized_surahs.add(*Surah.objects.filter(juz=30)[:3])
        self.client.force_login(self.manager)
        r = self.client.post(reverse('students:duplicates_bulk_students'),
                             {'action': 'merge', 'sg': ['1'], 'skeep-1': a.pk, 'sdrop-1': [a.pk, b.pk]})
        self.assertEqual(r.status_code, 302)
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual(a.attendances.count(), 2)                       # 2 يوليو اتنقل، و1 يوليو فضل الأصلي
        self.assertEqual(a.attendances.get(date=date(2026, 7, 1)).status, 'present')
        self.assertEqual(a.memorized_surahs.count(), 3)
        self.assertEqual((b.status, b.removal_reason), (Student.STATUS_WITHDRAWN, 'duplicate'))
        self.assertEqual(a.status, Student.STATUS_ACTIVE)

    def test_unselected_groups_untouched_and_delete_is_manager_only(self):
        a, b = self._twins()
        self.client.force_login(self.manager)
        self.client.post(reverse('students:duplicates_bulk_students'),
                         {'action': 'remove', 'skeep-1': a.pk, 'sdrop-1': [b.pk]})   # المجموعة مش متحددة
        b.refresh_from_db()
        self.assertEqual(b.status, Student.STATUS_ACTIVE)
        self.client.force_login(self.gs1)
        self.client.post(reverse('students:duplicates_bulk_students'),
                         {'action': 'delete', 'sg': ['1'], 'skeep-1': a.pk, 'sdrop-1': [b.pk]})
        self.assertTrue(Student.objects.filter(pk=b.pk).exists())

    def test_bulk_merge_parents_merges_shared_child(self):
        p2 = make_user('dad2', User.ROLE_PARENT, phone='', last_name='')
        p2.first_name = self.parent.first_name; p2.save()
        a, b = self._twins(parent2=p2)
        Student.objects.create(first_name='مريم', last_name='س', parent=p2, date_of_birth=years_ago(6))
        StudentAttendance.objects.create(student=b, hall=self.hall, date=date(2026, 7, 3), status='present')
        self.client.force_login(self.manager)
        r = self.client.get(reverse('students:duplicates'))
        self.assertFalse(r.context['parent_groups'][0]['phones_differ'])
        self.client.post(reverse('students:duplicates_bulk_parents'),
                         {'pg': ['1'], 'pkeep-1': self.parent.pk, 'pdrop-1': [p2.pk]})
        p2.refresh_from_db(); b.refresh_from_db()
        self.assertFalse(p2.is_active)
        self.assertTrue(self.parent.children.filter(first_name='مريم').exists())
        self.assertEqual(b.status, Student.STATUS_WITHDRAWN)               # يوسف اتدمج مش اتمسح
        self.assertEqual(a.attendances.count(), 1)


class FollowUpMediaTests(BaseData):
    """وسائط المتابعة: روابط فقط (يوتيوب/درايف/Cloudinary) وتلاوات — لا رفع على سيرفر الموقع."""

    def test_parse_and_save_and_parent_sees_it(self):
        from django.http import QueryDict
        from evaluations.media import parse_media, save_media
        from evaluations.models import DailyFollowUp
        q = QueryDict(mutable=True)
        for k, vals in {
            'media_kind': ['youtube', 'youtube', 'image', 'audio', 'recitation', 'image'],
            'media_url': ['https://youtu.be/dQw4w9WgXcQ', 'https://example.com/x', 'https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/view?usp=sharing',
                          'https://res.cloudinary.com/demo/video/upload/a.webm', '', 'http://insecure.com/a.jpg'],
            'media_title': ['درس', '', 'لوحة', 'تسجيل', '', ''],
            'media_surah': ['', '', '', '', '67', ''],
            'media_from': ['', '', '', '', '1', ''],
            'media_to': ['', '', '', '', '999', ''],
            'media_reciter': ['', '', '', '', 'husary_muallim', ''],
        }.items():
            q.setlist(k, vals)
        items, errors = parse_media(q)
        self.assertEqual([i['kind'] for i in items], ['youtube', 'image', 'audio', 'recitation'])
        self.assertEqual(len(errors), 2)
        self.assertEqual(items[3]['ayah_to'], 30)       # سورة الملك 30 آية
        fu = DailyFollowUp.objects.create(hall=self.hall, homework='حفظ', created_by=self.hs)
        save_media(fu, items)
        self.assertEqual(fu.media.count(), 4)
        img = fu.media.get(kind='image')
        self.assertIn('drive.google.com/thumbnail?id=1AbCdEfGhIjKlMnOpQrStUvWxYz', img.image_src)

        child = Student.objects.create(first_name='يحيى', last_name='ب', parent=self.parent,
                                       date_of_birth=years_ago(7), hall=self.hall, status=Student.STATUS_ACTIVE)
        self.client.force_login(self.parent)
        r = self.client.get(reverse('dashboard:parent'))
        self.assertContains(r, 'data-yt="dQw4w9WgXcQ"')
        self.assertContains(r, 'rq-player')
        self.assertContains(r, 'res.cloudinary.com/demo/video/upload/a.webm')

    def test_supervisor_saves_media_with_followup(self):
        self.client.force_login(self.hs)
        r = self.client.get(reverse('evaluations:add_followup') + f'?hall={self.hall.pk}')
        self.assertContains(r, 'mediaEditor')
        self.client.post(reverse('evaluations:add_followup'), {
            'hall': self.hall.pk, 'homework': 'مراجعة', 'memorization_task': '', 'extra_notes': '',
            'media_kind': ['recitation'], 'media_url': [''], 'media_title': ['ورد اليوم'],
            'media_surah': ['78'], 'media_from': ['1'], 'media_to': ['16'], 'media_reciter': ['alafasy'],
        })
        from evaluations.models import DailyFollowUp
        fu = DailyFollowUp.objects.get(hall=self.hall)
        m = fu.media.get()
        self.assertEqual((m.surah_number, m.ayah_from, m.ayah_to, m.reciter), (78, 1, 16, 'alafasy'))


class CertificateTests(BaseData):
    """الشهادات: الصيغ، الإصدار، الصلاحيات، والبحث العام"""

    def setUp(self):
        super().setUp()
        from certificates.models import CertificateTemplate, CertificateWording
        from certificates.defaults import BUILTIN_WORDINGS
        for t, b, a in BUILTIN_WORDINGS:  # بيانات الترحيل لا تبقى في قاعدة الاختبار دائماً
            CertificateWording.objects.get_or_create(title=t, is_builtin=True, defaults={'before_name': b, 'after_name': a})
        self.girl = Student.objects.create(first_name='مريم', last_name='خالد', parent=self.parent,
                                           date_of_birth=years_ago(7), hall=self.hall, status=Student.STATUS_ACTIVE)
        self.girl.memorized_surahs.set(Surah.objects.filter(number__gte=78))  # جزء عمّ
        self.client.force_login(self.manager)
        self.client.post(reverse('certificates:create'), {'theme': 'gold', 'name': 'صيف'})
        self.tpl = CertificateTemplate.objects.get(name='صيف')

    def test_text_helpers(self):
        from certificates.text import fill, guess_gender, memorization_text, hijri_year, count_ar
        self.assertEqual(fill('{أتمّ|أتمّت} {الحفظ}', {'الحفظ': 'جزء عمّ'}, 'f'), 'أتمّت جزء عمّ')
        self.assertEqual(fill('{أتمّ|أتمّت}', {}, 'm'), 'أتمّ')
        self.assertEqual(guess_gender('فاطمة'), 'f')
        self.assertEqual(guess_gender('حمزة'), 'm')
        self.assertEqual(guess_gender('مريم'), 'f')
        self.assertEqual(memorization_text(self.girl), 'جزء عمّ')
        self.assertEqual(hijri_year(date(2026, 12, 15)), 1448)
        self.assertEqual(count_ar(10, 'سورة', 'سورتين', 'سور', 'سورة'), '10 سور')
        self.assertEqual(count_ar(11, 'سورة', 'سورتين', 'سور', 'سورة'), '11 سورة')

    def test_designer_save_and_issue(self):
        import json
        r = self.client.get(reverse('certificates:design', args=[self.tpl.pk]))
        self.assertEqual(r.status_code, 200)
        layout = {'landscape': {'name': {'x': 40, 'y': 50, 'w': 60, 'size': 44, 'align': 'center', 'show': True}}}
        r = self.client.post(reverse('certificates:design', args=[self.tpl.pk]), {
            'name': 'صيف', 'orientation': 'portrait', 'bg_color': '#ffffff', 'accent_color': '#123456',
            'text_color': '#000000', 'name_color': '#0f766e', 'frame': 'classic', 'font_title': 'Amiri',
            'font_body': 'Amiri', 'title_text': 'شهادة تفوق', 'before_name': 'تمنح {الطالب|الطالبة}',
            'after_name': '{لإتمامه|لإتمامها} حفظ {الحفظ}', 'sig_count': '3', 'sig_title_1': 'المدير',
            'layout': json.dumps(layout), 'background_opacity': '70'})
        self.assertEqual(r.status_code, 302)
        self.tpl.refresh_from_db()
        self.assertEqual(self.tpl.orientation, 'portrait')
        self.assertEqual(len(self.tpl.signatures), 3)
        self.assertEqual(self.tpl.layout['landscape']['name']['x'], 40)
        self.assertTrue(self.tpl.layout['portrait']['sig3']['show'])
        self.assertFalse(self.tpl.layout['portrait']['sig4']['show'])

        r = self.client.post(reverse('certificates:issue', args=[self.tpl.pk]), {'action': 'all', 'publish': '1'})
        self.assertEqual(r.status_code, 302)
        c = self.girl.certificates.get()
        self.assertEqual(c.gender, 'f')
        self.assertEqual(c.memorization_text, 'جزء عمّ')
        self.assertEqual(c.hall_name, 'قاعة 1')
        r = self.client.get(reverse('certificates:view', args=[c.pk]))
        self.assertContains(r, 'لإتمامها حفظ جزء عمّ')
        self.assertContains(r, 'تمنح الطالبة')
        # إعادة الإصدار تحدّث نفس الشهادة برقمها ورمزها
        code = c.code
        self.client.post(reverse('certificates:issue', args=[self.tpl.pk]),
                         {'action': 'selected', 'ids': [self.girl.pk], f'mem_{self.girl.pk}': 'جزأي عمّ وتبارك'})
        c.refresh_from_db()
        self.assertEqual((c.code, c.memorization_text), (code, 'جزأي عمّ وتبارك'))

    def _issue(self, publish):
        from certificates.models import IssuedCertificate
        self.tpl.is_published = publish
        self.tpl.save()
        return IssuedCertificate.objects.create(template=self.tpl, student=self.girl, student_name='مريم خالد',
                                                gender='f', memorization_text='جزء عمّ', hall_name='قاعة 1')

    def test_parent_sees_only_published(self):
        c = self._issue(publish=False)
        self.client.force_login(self.parent)
        self.assertEqual(self.client.get(reverse('certificates:view', args=[c.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('certificates:public_view', args=[c.code])).status_code, 404)
        self.tpl.is_published = True
        self.tpl.save()
        self.assertEqual(self.client.get(reverse('certificates:view', args=[c.pk])).status_code, 200)
        self.assertContains(self.client.get(reverse('certificates:mine')), 'مريم خالد')
        # ولي أمر آخر لا يرى شهادة ليست لابنه
        self.client.force_login(make_user('other', User.ROLE_PARENT, phone='01099998888'))
        self.assertEqual(self.client.get(reverse('certificates:view', args=[c.pk])).status_code, 404)

    def test_public_find(self):
        c = self._issue(publish=True)
        self.client.logout()
        url = reverse('certificates:find')
        self.assertContains(self.client.get(url, {'q': '٠١٠١١١١٢٢٢٢'}), c.code)      # الهاتف بأرقام عربية
        self.assertContains(self.client.get(url, {'q': 'مريم  خالد'}), c.code)       # الاسم بعد التوحيد
        self.assertNotContains(self.client.get(url, {'q': 'مريم'}), c.code)          # كلمة واحدة لا تكفي
        self.assertNotContains(self.client.get(url, {'q': '01000000000'}), c.code)
        r = self.client.get(reverse('certificates:public_view', args=[c.code]))
        self.assertContains(r, 'شهادة موثّقة')

    def test_staff_only_designer(self):
        self.client.force_login(self.parent)
        r = self.client.get(reverse('certificates:home'))
        self.assertNotEqual(r.status_code, 200)
        self.client.force_login(self.hs)
        self.assertNotEqual(self.client.get(reverse('certificates:design', args=[self.tpl.pk])).status_code, 200)

    def test_custom_wording(self):
        from certificates.models import CertificateWording
        r = self.client.post(reverse('certificates:wording_add'),
                             {'title': 'صيغتي', 'before': 'إلى', 'after': '{حفظ|حفظت} {الحفظ}'})
        self.assertTrue(r.json()['ok'])
        w = CertificateWording.objects.get(title='صيغتي')
        self.client.post(reverse('certificates:wording_delete', args=[w.pk]))
        self.assertFalse(CertificateWording.objects.filter(pk=w.pk).exists())
        builtin = CertificateWording.objects.filter(is_builtin=True).first()
        self.assertEqual(self.client.post(reverse('certificates:wording_delete', args=[builtin.pk])).status_code, 404)

    def test_age_templates_apply_automatically(self):
        """حالة المستخدم: نموذج 3-6 سنوات ونموذج 9-13 سنة، وكلاهما صدر للجميع بالخطأ"""
        from certificates.models import CertificateTemplate, IssuedCertificate
        mk = lambda fn, age: Student.objects.create(first_name=fn, last_name='علي', parent=self.parent,
                                                     date_of_birth=years_ago(age), hall=self.hall, status=Student.STATUS_ACTIVE)
        small, mid, big = mk('آدم', 5), mk('عمر', 8), mk('زينب', 11)
        small_t = CertificateTemplate.objects.create(name='صغار', min_age=3, max_age=6, is_published=True)
        big_t = CertificateTemplate.objects.create(name='كبار', min_age=9, max_age=13, is_published=True)
        for t in (small_t, big_t):
            for st in (small, mid, big, self.girl):
                IssuedCertificate.objects.create(template=t, student=st, student_name=st.get_full_name(), memorization_text='x')
        # فتح صفحة الشهادات يطبّق القواعد تلقائيًا
        self.assertEqual(self.client.get(reverse('certificates:home')).status_code, 200)
        self.assertEqual(list(IssuedCertificate.objects.filter(student=small).values_list('template__name', flat=True)), ['صغار'])
        self.assertEqual(list(IssuedCertificate.objects.filter(student=big).values_list('template__name', flat=True)), ['كبار'])
        self.assertFalse(IssuedCertificate.objects.filter(student=mid, template__in=[small_t, big_t]).exists())   # 8 سنوات: لا يناسب أيًّا منهما
        # الإصدار من نموذج له قاعدة لا يصل لمن خارج الفئة
        self.client.post(reverse('certificates:issue', args=[small_t.pk]), {'action': 'all'})
        self.assertFalse(IssuedCertificate.objects.filter(student=big, template=small_t).exists())
        # نموذج جديد بسن 7-8 يُطبَّق فور حفظه من المصمم
        r = self.client.get(reverse('certificates:design', args=[self.tpl.pk]))
        self.assertEqual(r.status_code, 200)
        self.client.post(reverse('certificates:design', args=[self.tpl.pk]), {
            'name': 'وسط', 'orientation': 'landscape', 'title_text': 'شهادة', 'min_age': '7', 'max_age': '8',
            'layout': '{}', 'signatures': '[]'})
        self.tpl.refresh_from_db()
        self.assertEqual((self.tpl.min_age, self.tpl.max_age), (7, 8))
        self.assertTrue(IssuedCertificate.objects.filter(student=mid, template=self.tpl).exists())
        self.assertEqual(IssuedCertificate.objects.filter(student=self.girl, template__in=[small_t, big_t, self.tpl]).get().template, self.tpl)
        # ولي الأمر يرى لكل ابن شهادة سنه فقط
        self.client.force_login(self.parent)
        self.assertEqual(self.client.get(reverse('certificates:mine')).status_code, 200)

    def test_distribute_by_age_and_gender(self):
        from certificates.models import CertificateTemplate, IssuedCertificate
        boy = Student.objects.create(first_name='يوسف', last_name='خالد', parent=self.parent, gender='m',
                                     date_of_birth=years_ago(12), hall=self.hall, status=Student.STATUS_ACTIVE)
        self.assertEqual(self.girl.gender, 'f')  # خُمّن من الاسم عند الحفظ
        girls = CertificateTemplate.objects.create(name='بنات', target_gender='f')
        young = CertificateTemplate.objects.create(name='صغار', max_age=10)
        self.tpl.min_age = 11  # «صيف»: من 11 سنة لكل الأنواع
        self.tpl.save()
        self.girl.certificates.all().delete()
        r = self.client.post(reverse('certificates:distribute'), {'use': [girls.pk, young.pk, self.tpl.pk]})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(IssuedCertificate.objects.get(student=self.girl).template, girls)   # النوع أدق من السن
        self.assertEqual(IssuedCertificate.objects.get(student=boy).template, self.tpl)
        # إلغاء نموذج البنات من التوزيع ينقل شهادتها للنموذج المناسب لسنها (7 سنوات)
        self.client.post(reverse('certificates:distribute'), {'use': [young.pk, self.tpl.pk]})
        self.assertEqual(IssuedCertificate.objects.filter(student=self.girl, template__in=[young, self.tpl]).get().template, young)
        self.assertEqual(self.client.get(reverse('certificates:distribute')).status_code, 200)


class RepeatedNameTests(BaseData):
    def test_split_and_strip_helpers(self):
        from accounts.utils import split_full_name, strip_repeated_first_name
        self.assertEqual(split_full_name('أدهم عمرو محمد طوسون'), ('أدهم', 'عمرو محمد طوسون'))
        self.assertEqual(split_full_name('عبد الله محمد أحمد'), ('عبد الله', 'محمد أحمد'))
        self.assertEqual(strip_repeated_first_name('أدهم', 'أدهم عمرو محمد طوسون'), 'عمرو محمد طوسون')
        self.assertEqual(strip_repeated_first_name('Eleen', 'eleen ibrahem mohamed'), 'ibrahem mohamed')
        self.assertEqual(strip_repeated_first_name('ادهم', 'أدهم عمرو'), 'عمرو')          # همزات مختلفة
        self.assertEqual(strip_repeated_first_name('عبدالله', 'عبد الله محمد'), 'محمد')   # مسافة داخل الاسم
        self.assertEqual(strip_repeated_first_name('كارما', 'كارما'), 'كارما')             # مفيش باقي
        self.assertEqual(strip_repeated_first_name('أدهم', 'عمرو محمد'), 'عمرو محمد')

    def test_fix_command_fixes_students_and_parents_named_after_child(self):
        import os, tempfile
        from django.core.management import call_command
        dad = make_user('dad9', User.ROLE_PARENT, phone='01012121212')
        dad.first_name, dad.last_name = 'أدهم', 'عمرو محمد طوسون'   # اتسمّى باسم ابنه في الاستيراد
        dad.save()
        kid = Student.objects.create(first_name='أدهم', last_name='أدهم عمرو محمد طوسون', parent=dad,
                                     date_of_birth=years_ago(8))
        ok = Student.objects.create(first_name='زيد', last_name='خالد علي', parent=self.parent,
                                    date_of_birth=years_ago(8))
        report = os.path.join(tempfile.mkdtemp(), 'names.xlsx')
        call_command('fix_repeated_names', report=report, stdout=open(os.devnull, 'w'))
        kid.refresh_from_db(); dad.refresh_from_db(); ok.refresh_from_db()
        self.assertEqual(kid.get_full_name(), 'أدهم عمرو محمد طوسون')
        self.assertEqual((dad.first_name, dad.last_name), ('عمرو', 'محمد طوسون'))
        self.assertEqual(ok.last_name, 'خالد علي')
        call_command('fix_repeated_names', undo=report, stdout=open(os.devnull, 'w'))
        kid.refresh_from_db(); dad.refresh_from_db()
        self.assertEqual(kid.last_name, 'أدهم عمرو محمد طوسون')
        self.assertEqual(dad.first_name, 'أدهم')

    def test_fix_command_handles_child_registered_twice(self):
        import os, tempfile
        from django.core.management import call_command
        right = Student.objects.create(first_name='معاذ', last_name='حسن محمود', parent=self.parent,
                                       date_of_birth=years_ago(9), hall=self.hall, status=Student.STATUS_ACTIVE)
        twin = Student.objects.create(first_name='معاذ', last_name='معاذ حسن محمود', parent=self.parent,
                                      date_of_birth=years_ago(9), hall=self.hall, status=Student.STATUS_ACTIVE)
        report = os.path.join(tempfile.mkdtemp(), 'names.xlsx')
        call_command('fix_repeated_names', report=report, stdout=open(os.devnull, 'w'))   # كان بيقع هنا
        right.refresh_from_db(); twin.refresh_from_db()
        self.assertEqual(right.status, Student.STATUS_ACTIVE)
        self.assertEqual((twin.status, twin.removal_reason, twin.hall), (Student.STATUS_WITHDRAWN, 'duplicate', None))
        self.assertEqual(twin.last_hall, self.hall)
        call_command('fix_repeated_names', undo=report, stdout=open(os.devnull, 'w'))
        twin.refresh_from_db()
        self.assertEqual((twin.status, twin.hall, twin.last_name), (Student.STATUS_ACTIVE, self.hall, 'معاذ حسن محمود'))

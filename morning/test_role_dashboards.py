from datetime import time

from django.urls import reverse

from attendance.models import StudentAttendance
from core.tests import make_user, years_ago
from evaluations.models import DailyFollowUp, StudentEvaluation
from students.models import Student
from .dashboard import dashboard_context
from .models import Program
from .tests import MorningData


class RoleDashboardTests(MorningData):
    def open(self, name, user=None, **query):
        self.client.force_login(user or self.manager)
        return self.client.get(reverse('morning:' + name), query)

    def roster_ids(self, response):
        return {p.student_id for p in response.context['profiles']}

    def attendance(self, student, status='present', **extra):
        return StudentAttendance.all_objects.create(program_id='morning', student=student,
            hall=student.hall, date=self.today, status=status, **extra)

    def test_manager_counters_open_matching_filtered_lists_and_reports(self):
        active = self.child('Active')
        pending = self.child('Waiting', gender='f')
        self.pending.status = 'active'
        self.pending.hall = self.hall
        self.pending.save()
        self.attendance(active, 'late')
        response = self.open('dashboard')
        self.assertTemplateUsed(response, 'dashboard/_hero.html')
        self.assertTemplateUsed(response, 'dashboard/_hall_tasks.html')
        kpis = response.context['kpis']
        self.assertEqual([item['value'] for item in kpis], [1, 1, '100%', 1])
        self.assertEqual(self.roster_ids(self.client.get(kpis[0]['url'])), {active.pk})
        self.assertEqual(self.roster_ids(self.client.get(kpis[1]['url'])), {pending.pk})
        report = self.client.get(kpis[2]['url'])
        self.assertEqual(report.context['counts']['present'], 1)
        self.assertEqual({h.pk for h in self.client.get(kpis[3]['url']).context['halls']}, {self.mhall.pk})
        for action in response.context['NAV_QUICK']:
            with self.subTest(action=action['label']):
                self.assertEqual(self.client.get(action['url']).status_code, 200)

    def test_teacher_tasks_search_and_reports_are_scoped_to_own_halls(self):
        own = self.child('Own')
        foreign = self.child('Foreign')
        other_hall = self.make_hall('Other', teacher=self.other_teacher)
        Student.all_objects.filter(pk=foreign.pk).update(hall=other_hall)
        foreign.refresh_from_db()
        self.attendance(foreign)
        response = self.open('dashboard', self.teacher)
        self.assertEqual(response.context['summary']['students'], 1)
        self.assertEqual(response.context['summary']['present'], 0)
        self.assertEqual([r['hall'].pk for r in response.context['rows']], [self.mhall.pk])
        self.assertEqual(list(response.context['not_evaluated_today']), [own])
        self.assertEqual(self.roster_ids(self.client.get(response.context['kpis'][2]['url'])), {own.pk})
        self.assertEqual(self.open('quick_search', self.teacher, q='Foreign').json()['results'], [])
        self.assertEqual(self.open('reports', self.teacher).context['counts']['total'], 0)
        self.assertEqual(self.open('students', self.teacher, hall=other_hall.pk).context['profiles'].paginator.count, 0)
        for action in response.context['NAV_QUICK']:
            self.assertEqual(self.client.get(action['url']).status_code, 200)

    def test_recording_work_updates_pending_tasks_and_filtered_destinations(self):
        first, second = self.child('First'), self.child('Second')
        initial = dashboard_context(self.teacher)
        self.assertEqual(initial['summary']['att_pending'], 1)
        self.assertEqual(initial['summary']['fu_pending'], 1)
        self.attendance(first)
        response = self.open('students', self.teacher, task='attendance_pending')
        self.assertEqual(self.roster_ids(response), {second.pk})
        row = dashboard_context(self.teacher)['rows'][0]
        self.assertEqual((row['att_done'], row['students']), (1, 2))
        self.assertFalse(row['att_complete'])
        self.attendance(second, 'absent')
        DailyFollowUp.all_objects.create(program_id='morning', hall=self.mhall,
            date=self.today, homework='Review', created_by=self.teacher)
        StudentEvaluation.all_objects.create(program_id='morning', student=first,
            date=self.today, hall_snapshot=self.mhall, teacher=self.teacher,
            memorization_rating='good', behavior_rating='good', commitment_rating='good')
        snapshot = dashboard_context(self.teacher)
        self.assertEqual(snapshot['summary']['att_pending'], 0)
        self.assertEqual(snapshot['summary']['fu_pending'], 0)
        self.assertEqual(snapshot['not_evaluated_count'], 1)
        self.assertEqual(snapshot['kpis'][3]['value'], '50%')
        response = self.open('students', self.teacher, hall=self.mhall.pk, task='not_evaluated')
        self.assertEqual(self.roster_ids(response), {second.pk})
        self.assertContains(response, reverse('morning:evaluate', args=[second.pk]))
        self.assertEqual(len(self.open('attendance_select', self.teacher, task='attendance_pending').context['rows']), 0)
        self.assertEqual(len(self.open('followup_select', self.teacher, task='followup_pending').context['rows']), 0)

    def test_non_study_days_and_expired_year_do_not_generate_daily_tasks(self):
        self.child()
        Program.objects.filter(pk='morning').update(study_days=[])
        snapshot = dashboard_context(self.teacher)
        self.assertEqual(snapshot['summary']['att_pending'], 0)
        self.assertEqual(snapshot['summary']['fu_pending'], 0)
        self.assertEqual(snapshot['not_evaluated_count'], 0)
        Program.objects.filter(pk='morning').update(study_days=[self.today.strftime('%A').lower()])
        self.finish_year()
        snapshot = dashboard_context(self.teacher)
        self.assertFalse(snapshot['is_study_day'])
        self.assertEqual(snapshot['not_evaluated_count'], 0)

    def test_previous_hall_attendance_cannot_complete_current_roster(self):
        first, second = self.child('First'), self.child('Second')
        self.attendance(first)
        other_hall = self.make_hall('Other', teacher=self.other_teacher)
        Student.all_objects.filter(pk=first.pk).update(hall=other_hall)
        row = dashboard_context(self.teacher)['rows'][0]
        self.assertEqual(row['students'], 1)
        self.assertEqual(row['att_done'], 0)
        self.assertFalse(row['att_complete'])
        other_hall.teacher = self.teacher
        other_hall.save()
        response = self.open('students', self.teacher, hall=other_hall.pk, task='attendance_pending')
        self.assertEqual(self.roster_ids(response), {first.pk})

    def test_search_matches_full_name_phone_and_returns_accessible_details(self):
        child = self.child('Ahmed')
        for query in ('Ahmed Family', child.mobile, self.parent.phone, self.mhall.name):
            response = self.open('quick_search', self.teacher, q=query)
            results = response.json()['results']
            self.assertEqual(len(results), 1)
            self.assertEqual(self.client.get(results[0]['url']).status_code, 200)
        self.assertEqual(self.open('quick_search', self.teacher, q='A').json()['results'], [])

    def test_parent_portal_filters_own_children_and_preserves_summary(self):
        child = self.child('Ahmed')
        self.attendance(child, arrival_time=time(6, 50))
        other = make_user('other_parent', 'parent')
        Student.all_objects.create(program_id='morning', parent=other, first_name='Hidden',
            last_name='Family', date_of_birth=years_ago(8))
        response = self.open('portal', self.parent, program='morning', q='Ahmed Family')
        self.assertEqual(response.context['summary'], {'total': 2, 'morning': 1, 'summer': 1, 'pending': 1})
        self.assertEqual([c.pk for c in response.context['children']], [child.pk])
        self.assertContains(response, '06:50')
        self.assertContains(response, 'id="qsInput"')
        for action in response.context['shortcuts']:
            self.assertEqual(self.client.get(action['url']).status_code, 200)
        results = self.open('quick_search', self.parent, q='Family').json()['results']
        self.assertEqual(len(results), 1)
        self.assertEqual(self.client.get(results[0]['url']).status_code, 200)
        self.assertEqual(self.open('quick_search', self.parent, q='Hidden').json()['results'], [])
        results = self.open('quick_search', self.parent, q=self.pending.first_name).json()['results']
        self.assertEqual(len(results), 1)
        self.assertEqual(self.client.get(results[0]['url']).status_code, 200)
        response = self.open('portal', self.parent, status='pending')
        self.assertEqual([c.pk for c in response.context['children']], [self.pending.pk])

    def test_dashboard_and_search_keep_morning_supervisor_restrictions(self):
        for user in (self.gs1, self.hs):
            for name in ('dashboard', 'attendance_select', 'followup_select', 'evaluation_select', 'quick_search'):
                with self.subTest(user=user.username, page=name):
                    self.assertEqual(self.open(name, user, q='Child').status_code, 403)
        self.assertEqual(self.open('dashboard', self.parent).status_code, 403)

    def test_manager_registration_requires_parent_and_keeps_permanent_identity(self):
        data = {'first_name': 'New', 'last_name': 'Child', 'date_of_birth': years_ago(8),
            'gender': 'm', 'mobile': '01012345678', 'emergency_phone': '01012345679',
            'stage': self.grade.stage_id, 'grade': self.grade.pk, 'track': 'curriculum'}
        self.client.force_login(self.manager)
        response = self.client.post(reverse('morning:join'), data)
        self.assertIn('parent', response.context['form'].errors)
        self.assertFalse(Student.all_objects.filter(first_name='New').exists())
        data['parent'] = self.parent.pk
        response = self.client.post(reverse('morning:join'), data)
        self.assertEqual(response.status_code, 302)
        child = Student.all_objects.get(first_name='New')
        self.assertEqual(child.parent_id, self.parent.pk)
        self.assertEqual(child.hall_id, self.mhall.pk)
        self.client.post(reverse('morning:join'), data)
        self.assertEqual(Student.all_objects.filter(first_name='New').count(), 1)
        self.assertEqual(self.open('join', self.teacher).status_code, 403)

    def test_task_pagination_preserves_filters(self):
        self.child('First')
        second = self.child('Second')
        from accounts.models import SiteSettings
        settings = SiteSettings.get_settings()
        settings.page_size = 1
        settings.save()
        response = self.open('students', self.teacher, task='not_evaluated', hall=self.mhall.pk, page=2)
        self.assertEqual(self.roster_ids(response), {second.pk})
        next_link = response.context['AUTO_PAGES'][0]['previous']
        self.assertIn('task=not_evaluated', next_link)
        self.assertIn('hall=' + str(self.mhall.pk), next_link)

    def test_summer_dashboard_and_navigation_keep_summer_destinations(self):
        self.child()
        self.client.force_login(self.manager)
        response = self.client.get(reverse('dashboard:manager'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'dashboard/_hero.html')
        for action in response.context['NAV_QUICK']:
            self.assertFalse(action['url'].startswith('/morning/'))

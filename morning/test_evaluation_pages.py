from datetime import timedelta

from django.urls import reverse

from accounts.models import SiteSettings
from evaluations.models import DailyFollowUp, FollowUpMedia, StudentEvaluation
from students.models import Student
from .tests import MorningData


class MorningEvaluationPageTests(MorningData):
    def setUp(self):
        super().setUp()
        self.student = self.child('Ahmed')
        self.client.force_login(self.teacher)

    def evaluation(self, student=None, **extra):
        student = student or self.student
        data = dict(program_id='morning', student=student, hall_snapshot=student.hall,
            academic_year=self.year, teacher=self.teacher, date=self.today,
            memorization_rating='good', behavior_rating='excellent', commitment_rating='good')
        data.update(extra)
        return StudentEvaluation.all_objects.create(**data)

    def followup(self, **extra):
        data = dict(program_id='morning', hall=self.mhall, date=self.today,
            homework='Review homework', memorization_task='Read', created_by=self.teacher)
        data.update(extra)
        return DailyFollowUp.all_objects.create(**data)

    def test_both_sections_visible_in_navigation_for_teacher_and_manager(self):
        for user in (self.teacher, self.manager):
            self.client.force_login(user)
            response = self.client.get(reverse('morning:dashboard'))
            urls = {item['url'] for _, items in response.context['NAV_GROUPS'] for item in items}
            self.assertIn(reverse('morning:evaluations'), urls)
            self.assertIn(reverse('morning:followups'), urls)
            for name in ('evaluations', 'followups', 'evaluation_select', 'followup_select'):
                self.assertEqual(self.client.get(reverse('morning:' + name)).status_code, 200)

    def test_save_evaluation_then_show_update_and_filter_it(self):
        url = reverse('morning:evaluate', args=[self.student.pk])
        data = dict(memorization_rating='excellent', behavior_rating='good', commitment_rating='good',
            memorization_notes='Memorization detail', general_notes='Keep reviewing', is_distinguished='on')
        response = self.client.post(url, data)
        self.assertRedirects(response, reverse('morning:evaluate_hall', args=[self.mhall.pk]))
        item = StudentEvaluation.all_objects.get(student=self.student, program_id='morning')
        self.assertEqual(item.hall_snapshot_id, self.mhall.pk)
        response = self.client.get(reverse('morning:evaluations'), {'q': 'Ahmed Family', 'distinguished': 'True'})
        self.assertEqual(list(response.context['evaluations']), [item])
        detail = self.client.get(reverse('morning:evaluation_detail', args=[item.pk]))
        self.assertContains(detail, 'Memorization detail')
        self.assertContains(detail, 'Keep reviewing')
        self.assertTrue(detail.context['can_edit'])
        data['general_notes'] = 'Updated notes'
        self.client.post(url, data)
        self.assertEqual(StudentEvaluation.all_objects.filter(student=self.student).count(), 1)
        item.refresh_from_db()
        self.assertEqual(item.general_notes, 'Updated notes')

    def test_hall_page_has_evaluated_and_pending_students_and_filters(self):
        second = self.child('Second')
        item = self.evaluation()
        url = reverse('morning:evaluate_hall', args=[self.mhall.pk])
        response = self.client.get(url)
        self.assertEqual((response.context['total'], response.context['evaluated'], response.context['pending']), (2, 1, 1))
        self.assertContains(response, reverse('morning:evaluation_detail', args=[item.pk]))
        self.assertContains(response, reverse('morning:evaluate', args=[second.pk]))
        pending = self.client.get(url, {'state': 'pending'})
        self.assertEqual([row['student'].pk for row in pending.context['rows']], [second.pk])
        done = self.client.get(url, {'state': 'done', 'q': 'Ahmed Family'})
        self.assertEqual([row['student'].pk for row in done.context['rows']], [self.student.pk])

    def test_followup_create_read_media_and_edit_today_without_duplicate(self):
        url = reverse('morning:followup', args=[self.mhall.pk])
        data = {'homework': 'Review lesson', 'memorization_task': 'Read carefully', 'extra_notes': 'Notes'}
        response = self.client.post(url, data)
        item = DailyFollowUp.all_objects.get(program_id='morning', hall=self.mhall, date=self.today)
        self.assertRedirects(response, reverse('morning:followup_detail', args=[item.pk]))
        FollowUpMedia.objects.create(followup=item, kind='image', url='/media/lesson.png', title='Lesson image')
        detail = self.client.get(reverse('morning:followup_detail', args=[item.pk]))
        self.assertContains(detail, 'Review lesson')
        self.assertContains(detail, 'Lesson image')
        self.assertTemplateUsed(detail, 'evaluations/_media_view.html')
        data['homework'] = 'New homework'
        self.client.post(url, data)
        self.assertEqual(DailyFollowUp.all_objects.filter(hall=self.mhall).count(), 1)
        response = self.client.get(reverse('morning:followups'), {'q': 'New homework'})
        self.assertEqual([f.pk for f in response.context['followups']], [item.pk])

    def test_date_hall_and_rating_filters_and_pagination(self):
        older = self.evaluation(date=self.today-timedelta(days=1), needs_attention=True)
        self.evaluation()
        self.followup(date=self.today-timedelta(days=1))
        current = self.followup()
        response = self.client.get(reverse('morning:evaluations'), {'end': older.date, 'needs_attention': 'True', 'rating': 'good'})
        self.assertEqual(list(response.context['evaluations']), [older])
        response = self.client.get(reverse('morning:followups'), {'start': self.today, 'hall': self.mhall.pk})
        self.assertEqual(list(response.context['followups']), [current])
        settings = SiteSettings.get_settings()
        settings.page_size = 1
        settings.save()
        response = self.client.get(reverse('morning:evaluations'), {'hall': self.mhall.pk, 'page': 2})
        self.assertEqual(list(response.context['evaluations']), [older])
        self.assertIn('hall=' + str(self.mhall.pk), response.context['AUTO_PAGES'][0]['previous'])
        for name, key in [('evaluations', 'evaluations'), ('followups', 'followups')]:
            response = self.client.get(reverse('morning:' + name), {'start': self.today, 'end': older.date})
            self.assertTrue(response.context['filter_form'].errors)
            self.assertEqual(list(response.context[key]), [])

    def test_teacher_cannot_access_other_halls_or_summer_records(self):
        other_hall = self.make_hall('Other', teacher=self.other_teacher)
        foreign_eval = self.evaluation(hall_snapshot=other_hall)
        foreign_followup = self.followup(hall=other_hall)
        summer_eval = self.evaluation(student=self.pending, program_id='summer', hall_snapshot=self.hall)
        summer_followup = self.followup(program_id='summer', hall=self.hall)
        for name, ids in [('evaluation_detail', [foreign_eval.pk, summer_eval.pk]),
                          ('followup_detail', [foreign_followup.pk, summer_followup.pk]),
                          ('evaluate_hall', [other_hall.pk, self.hall.pk])]:
            for pk in ids:
                self.assertEqual(self.client.get(reverse('morning:' + name, args=[pk])).status_code, 404)
        self.assertEqual(list(self.client.get(reverse('morning:evaluations')).context['evaluations']), [])
        self.assertEqual(list(self.client.get(reverse('morning:followups')).context['followups']), [])
        response = self.client.get(reverse('morning:evaluations'), {'hall': other_hall.pk})
        self.assertTrue(response.context['filter_form'].errors)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(reverse('morning:evaluations')).context['counts']['total'], 1)
        self.assertEqual(self.client.get(reverse('morning:followups')).context['counts']['total'], 1)

    def test_old_evaluation_notes_are_not_exposed_after_transfer_to_new_teacher(self):
        item = self.evaluation(general_notes='Private previous classroom notes')
        new_hall = self.make_hall('New', teacher=self.other_teacher)
        Student.all_objects.filter(pk=self.student.pk).update(hall=new_hall)
        self.client.force_login(self.other_teacher)
        response = self.client.get(reverse('morning:evaluate_hall', args=[new_hall.pk]))
        self.assertEqual(response.context['evaluated'], 1)
        self.assertNotContains(response, 'Private previous classroom notes')
        self.assertEqual(response.context['rows'][0]['edit_url'], '')
        self.assertEqual(self.client.get(reverse('morning:evaluate', args=[self.student.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('morning:evaluation_detail', args=[item.pk])).status_code, 404)
        self.client.force_login(self.manager)
        response = self.client.post(reverse('morning:evaluate', args=[self.student.pk]),
            {'memorization_rating': 'excellent', 'behavior_rating': 'good', 'commitment_rating': 'good'})
        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.hall_snapshot_id, self.mhall.pk)

    def test_parent_and_supervisors_cannot_open_staff_screens(self):
        item, followup = self.evaluation(), self.followup()
        pages = [('evaluations', []), ('followups', []), ('evaluation_detail', [item.pk]),
            ('followup_detail', [followup.pk]), ('evaluate_hall', [self.mhall.pk])]
        for user in (self.parent, self.hs, self.gs1):
            self.client.force_login(user)
            for name, args in pages:
                self.assertEqual(self.client.get(reverse('morning:' + name, args=args)).status_code, 403)
        self.client.force_login(self.parent)
        enrollment = self.student.program_enrollments.get(program_id='morning')
        response = self.client.get(reverse('morning:history', args=[enrollment.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Review homework')

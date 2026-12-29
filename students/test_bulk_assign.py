from django.urls import reverse
from core.tests import BaseData, years_ago
from accounts.models import RolePermission, User
from halls.models import Hall
from .models import Student


class BulkAssignmentTests(BaseData):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.manager)
        self.url = reverse('students:bulk_assign')

    def child(self, **kwargs):
        return Student.objects.create(first_name=f'New{Student.objects.count()}', last_name='Child', parent=self.parent,
                                      date_of_birth=years_ago(7), **kwargs)

    def test_selected_students_are_assigned_without_touching_others(self):
        other = self.child(status='pending')
        self.client.post(self.url, {'student_ids': [self.pending.pk, self.pending.pk, 'invalid']})
        self.pending.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(self.pending.hall_id, self.hall.pk)
        self.assertIsNone(other.hall_id)

    def test_all_filtered_spans_pages_and_respects_capacity(self):
        self.hall.max_students = 3
        self.hall.save()
        for _ in range(22):
            self.child(status='pending')
        self.client.post(self.url + '?status=pending', {'all_filtered': '1'})
        self.assertEqual(Student.objects.filter(hall=self.hall, status='active').count(), 3)
        self.assertEqual(Student.objects.filter(status='rejected').count(), 20)

    def test_existing_assignments_and_withdrawn_students_are_skipped(self):
        active = self.child(hall=self.hall, status='active')
        withdrawn = self.child(status='withdrawn')
        self.client.post(self.url, {'student_ids': [active.pk, withdrawn.pk]})
        active.refresh_from_db()
        withdrawn.refresh_from_db()
        self.assertEqual(active.hall_id, self.hall.pk)
        self.assertEqual(withdrawn.status, 'withdrawn')

    def test_supervisor_cannot_target_unassigned_hall_or_other_students(self):
        self.hall.max_students = 0
        self.hall.save()
        outside_hall = Hall.objects.create(name='Outside', age_group=self.group, max_students=10)
        outside_student = self.child(hall=outside_hall, status='pending')
        self.client.force_login(self.gs1)
        self.client.post(self.url, {'student_ids': [self.pending.pk, outside_student.pk]})
        self.pending.refresh_from_db()
        outside_student.refresh_from_db()
        self.assertIsNone(self.pending.hall_id)
        self.assertEqual(outside_student.hall_id, outside_hall.pk)

    def test_teacher_needs_explicit_change_grant(self):
        teacher = User.objects.create(username='bulk-teacher', role='teacher')
        self.client.force_login(teacher)
        self.assertEqual(self.client.post(self.url, {'all_filtered': '1'}).status_code, 403)
        RolePermission.objects.create(role='teacher', resource='students', action='change')
        self.client.post(self.url, {'student_ids': [self.pending.pk]})
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, 'active')

    def test_filters_limit_all_selected_scope(self):
        self.pending.first_name = 'Chosen'
        self.pending.save()
        other = self.child(status='pending')
        self.client.post(self.url + '?q=Chosen&status=pending', {'all_filtered': '1'})
        other.refresh_from_db()
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, 'active')
        self.assertIsNone(other.hall_id)

    def test_general_action_auto_assignment_returns_to_the_list(self):
        response = self.client.post(reverse('students:bulk_action'), {
            'action': 'auto_assign', 'student_ids': [self.pending.pk]})
        self.assertRedirects(response, reverse('students:list'))
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, 'active')

    def test_deactivate_selected_students_preserves_hall_and_other_students(self):
        chosen = self.child(status='active', hall=self.hall)
        other = self.child(status='active', hall=self.hall)
        self.client.post(reverse('students:bulk_action'), {'action': 'deactivate', 'student_ids': [chosen.pk]})
        chosen.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(chosen.status, 'inactive')
        self.assertEqual(chosen.hall_id, self.hall.pk)
        self.assertEqual(other.status, 'active')

    def test_activation_obeys_capacity_and_requires_placement(self):
        self.hall.max_students = 1
        self.hall.save()
        first = self.child(status='inactive', hall=self.hall)
        second = self.child(status='inactive', hall=self.hall)
        self.client.post(reverse('students:bulk_action'), {
            'action': 'activate', 'student_ids': [first.pk, second.pk, self.pending.pk]})
        self.assertEqual(Student.objects.filter(hall=self.hall, status='active').count(), 1)
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, 'pending')

    def test_remove_retains_history_and_can_only_permanently_delete_withdrawn(self):
        from attendance.models import StudentAttendance
        child = self.child(status='active', hall=self.hall)
        record = StudentAttendance.objects.create(student=child, hall=self.hall)
        self.client.post(reverse('students:bulk_action'), {'action': 'remove', 'student_ids': [child.pk]})
        child.refresh_from_db()
        self.assertEqual(child.status, 'withdrawn')
        self.assertIsNone(child.hall_id)
        self.assertEqual(child.last_hall_id, self.hall.pk)
        self.assertTrue(StudentAttendance.objects.filter(pk=record.pk).exists())
        self.client.post(reverse('students:bulk_action') + '?status=withdrawn', {'action': 'delete', 'student_ids': [child.pk, self.pending.pk]})
        self.assertFalse(Student.objects.filter(pk=child.pk).exists())
        self.assertTrue(Student.objects.filter(pk=self.pending.pk).exists())

    def test_change_permission_does_not_allow_bulk_removal(self):
        teacher = User.objects.create(username='status-teacher', role='teacher')
        RolePermission.objects.create(role='teacher', resource='students', action='change')
        self.client.force_login(teacher)
        self.assertEqual(self.client.post(reverse('students:bulk_action'), {
            'action': 'remove', 'student_ids': [self.pending.pk]}).status_code, 403)
        self.assertEqual(self.client.post(reverse('students:bulk_action'), {
            'action': 'deactivate', 'student_ids': [self.pending.pk]}).status_code, 302)

    def test_list_has_row_checkboxes_and_actions_inside_table(self):
        response = self.client.get(reverse('students:list'))
        html = response.content.decode()
        self.assertIn('form="studentBulkForm"', html)
        self.assertIn('class="form-check-input select-student-page"', html)
        self.assertIn('value="deactivate"', html)
        self.assertGreater(html.index('id="studentBulkForm"'), html.index('<div class="sl-table-card">'))
        self.assertIn('data-total="', html)

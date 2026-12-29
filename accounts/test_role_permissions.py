from django.urls import reverse
from core.tests import BaseData, make_user, years_ago
from halls.models import Hall
from students.models import Student
from .models import RolePermission, User


class RolePermissionTests(BaseData):
    def grant(self, role, resource, action):
        return RolePermission.objects.create(role=role, resource=resource, action=action)

    def test_existing_roles_and_flags_are_unchanged(self):
        self.client.force_login(self.hs)
        self.assertEqual(self.client.get(reverse('attendance:students')).status_code, 200)
        self.assertEqual(self.client.get(reverse('settings:role_permissions')).status_code, 403)
        self.assertFalse(RolePermission.objects.exists())

    def test_granted_view_does_not_allow_writes(self):
        self.grant(User.ROLE_TEACHER, 'students', 'view')
        teacher = make_user('teacher-extra', User.ROLE_TEACHER)
        self.client.force_login(teacher)
        response = self.client.get(reverse('students:list'))
        self.assertContains(response, self.pending.first_name)
        self.assertEqual(self.client.post(reverse('students:assign_hall', args=[self.pending.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('students:bulk_assign'), {'all_filtered': '1'}).status_code, 403)
        self.assertEqual(self.client.post(reverse('students:delete', args=[self.pending.pk])).status_code, 403)

    def test_view_grant_does_not_extend_supervisor_write_scope(self):
        hall = Hall.objects.create(name='Unassigned hall', age_group=self.group)
        child = Student.objects.create(first_name='Outside', last_name='Scope', parent=self.parent,
                                       hall=hall, status='active', date_of_birth=years_ago(7))
        self.grant(User.ROLE_GENERAL_SUPERVISOR, 'students', 'view')
        self.client.force_login(self.gs1)
        self.assertContains(self.client.get(reverse('students:list')), 'Outside')
        response = self.client.get(reverse('students:update', args=[child.pk]))
        self.assertRedirects(response, reverse('students:list'), fetch_redirect_response=False)
        self.client.post(reverse('students:assign_hall', args=[child.pk]))
        child.refresh_from_db()
        self.assertEqual(child.hall_id, hall.pk)

    def test_grant_applies_to_existing_and_future_role_members_and_can_be_removed(self):
        grant = self.grant(User.ROLE_TEACHER, 'attendance', 'change')
        for username in ['first-teacher', 'second-teacher']:
            teacher = make_user(username, User.ROLE_TEACHER)
            self.client.force_login(teacher)
            self.assertEqual(self.client.get(reverse('attendance:staff_mark')).status_code, 200)
        grant.delete()
        self.assertEqual(self.client.get(reverse('attendance:staff_mark')).status_code, 403)

    def test_only_manager_can_update_matrix_and_invalid_entries_are_atomic(self):
        url = reverse('settings:role_permissions')
        self.client.force_login(self.gs1)
        self.assertEqual(self.client.post(url, {'grants': ['teacher:students:change']}).status_code, 403)
        self.client.force_login(self.manager)
        self.client.post(url, {'grants': ['teacher:students:change']})
        self.assertTrue(RolePermission.objects.filter(role='teacher', resource='students', action='change').exists())
        self.client.post(url, {'grants': ['teacher:settings:change']})
        self.assertEqual(RolePermission.objects.count(), 1)
        self.assertEqual(self.hs.role, User.ROLE_HALL_SUPERVISOR)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_add_followup_grant_cannot_overwrite_existing_followup(self):
        from evaluations.models import DailyFollowUp
        teacher = make_user('followup-author', User.ROLE_TEACHER)
        self.grant(User.ROLE_TEACHER, 'evaluations', 'add')
        existing = DailyFollowUp.objects.create(hall=self.hall, homework='Original', created_by=self.hs)
        self.client.force_login(teacher)
        response = self.client.post(reverse('evaluations:add_followup'), {'hall': self.hall.pk, 'homework': 'Overwritten'})
        self.assertEqual(response.status_code, 403)
        existing.refresh_from_db()
        self.assertEqual(existing.homework, 'Original')

    def test_hall_view_does_not_grant_hall_update(self):
        self.grant(User.ROLE_PARENT, 'halls', 'view')
        self.client.force_login(self.parent)
        self.assertEqual(self.client.get(reverse('halls:list')).status_code, 200)
        self.assertRedirects(self.client.get(reverse('halls:update', args=[self.hall.pk])), reverse('halls:list'), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse('settings:users')).status_code, 403)

    def test_existing_individual_extra_flags_are_additive(self):
        self.hs.can_manage_students = True
        self.hs.save()
        self.client.force_login(self.hs)
        self.assertEqual(self.client.get(reverse('students:update', args=[self.pending.pk])).status_code, 200)

    def test_student_change_grant_cannot_manage_parent_accounts(self):
        self.grant(User.ROLE_HALL_SUPERVISOR, 'students', 'change')
        self.client.force_login(self.hs)
        self.assertEqual(self.client.post(reverse('students:merge_parents'), {'keep': self.parent.pk, 'drop': self.parent.pk}).status_code, 403)

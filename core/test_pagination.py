from django.urls import reverse
from core.tests import BaseData, years_ago
from accounts.forms_settings import SiteSettingsForm
from accounts.models import SiteSettings
from halls.models import Hall, Subject
from students.models import Student


class PaginationSettingTests(BaseData):
    def setUp(self):
        super().setUp()
        settings = SiteSettings.get_settings()
        settings.page_size = 1
        settings.save()
        self.client.force_login(self.manager)
        Student.objects.create(first_name='Another', last_name='Child', parent=self.parent, date_of_birth=years_ago(7))
        Hall.objects.create(name='Another hall', age_group=self.group)
        Subject.objects.bulk_create([Subject(name='One'), Subject(name='Two')])

    def test_existing_and_new_lists_share_page_size(self):
        for url, key in [('students:list', 'students'), ('halls:list', 'halls'), ('settings:users', 'users'), ('halls:subjects', 'subjects')]:
            response = self.client.get(reverse(url))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context[key].paginator.per_page, 1)
            self.assertLessEqual(len(response.context[key]), 1)

    def test_pagination_links_preserve_filters_and_invalid_page_is_safe(self):
        response = self.client.get(reverse('halls:list') + '?q=example&page=bad')
        self.assertEqual(response.context['halls'].number, 1)
        self.assertContains(response, 'q=example&amp;page=2')

    def test_page_size_validation(self):
        for value in [0, 201, -1]:
            form = SiteSettingsForm({'page_size': value})
            self.assertFalse(form.is_valid())
            self.assertIn('page_size', form.errors)

    def test_admin_uses_configured_size_and_layout_stylesheet(self):
        self.manager.is_staff = self.manager.is_superuser = True
        self.manager.save()
        self.client.force_login(self.manager)
        for url in ['/admin/students/student/', '/admin/accounts/user/']:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context['cl'].list_per_page, 1)
            self.assertContains(response, 'css/admin-layout.css')

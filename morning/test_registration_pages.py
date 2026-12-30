from django.urls import reverse

from accounts.models import User
from core.tests import years_ago
from students.models import Student
from .models import MorningCurriculum
from .tests import MorningData


class MorningRegistrationPageTests(MorningData):
    def test_public_account_errors_and_success_lead_to_organized_child_form(self):
        url = reverse('morning:parent_account')
        response = self.client.get(url)
        self.assertTemplateUsed(response, 'morning/parent_account.html')
        self.assertTemplateUsed(response, 'partials/auth_head.html')
        self.assertNotContains(response, 'class="app-layout"')
        data = {'full_name': 'Rami Ahmed', 'username': 'new_guardian', 'phone': '01098765432',
            'password': 'T0ugh-Secret!42', 'password_confirm': 'different'}
        response = self.client.post(url, data)
        self.assertIn('password_confirm', response.context['form'].errors)
        self.assertContains(response, 'كلمتا المرور غير متطابقتين')
        self.assertFalse(User.objects.filter(username='new_guardian').exists())
        data['password_confirm'] = data['password']
        self.assertRedirects(self.client.post(url, data), reverse('morning:join'))
        parent = User.objects.get(username='new_guardian')
        self.assertTrue(parent.is_parent)
        self.assertTrue(parent.check_password(data['password']))
        response = self.client.get(reverse('morning:join'))
        self.assertTemplateUsed(response, 'morning/register.html')
        self.assertContains(response, 'name="emergency_phone"')
        self.assertContains(response, 'id="curriculumPreview"')

    def test_new_registration_errors_remain_visible_with_all_required_fields(self):
        self.client.force_login(self.parent)
        response = self.client.post(reverse('morning:join'), {'first_name': 'New'})
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'morning/register.html')
        for name in response.context['form'].errors:
            self.assertContains(response, response.context['form'].errors[name][0])
        for name in ('first_name', 'last_name', 'gender', 'date_of_birth', 'mobile', 'emergency_phone', 'stage', 'grade', 'track'):
            self.assertContains(response, 'name="' + name + '"')
        self.assertFalse(Student.all_objects.filter(first_name='New').exists())

    def test_existing_child_date_curriculum_and_locked_identity_are_preserved(self):
        child = self.child()
        curriculum = MorningCurriculum.objects.create(grade=self.grade, academic_year=self.year, semester=self.year.semester)
        from quran.models import Surah
        surah = Surah.objects.first()
        curriculum.surahs.add(surah)
        self.client.force_login(self.parent)
        url = reverse('morning:join_existing', args=[child.pk])
        response = self.client.get(url)
        self.assertContains(response, child.date_of_birth.isoformat())
        self.assertContains(response, surah.name_arabic)
        self.assertEqual(response.context['grade_stages'][str(self.grade.pk)], str(self.grade.stage_id))
        self.assertTrue(response.context['form'].fields['track'].disabled)
        response = self.client.post(url, {'first_name': 'Forged', 'last_name': 'Name',
            'date_of_birth': years_ago(2), 'gender': 'f', 'track': 'advanced',
            'mobile': child.mobile, 'emergency_phone': child.emergency_phone})
        self.assertEqual(response.status_code, 302)
        child.refresh_from_db()
        self.assertEqual(child.first_name, 'Child')
        self.assertEqual(child.gender, 'm')
        self.assertEqual(child.morning_profile.track, 'curriculum')

    def test_manager_parent_selector_is_rendered_and_rejects_missing_parent(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse('morning:join'))
        self.assertContains(response, 'name="parent"')
        response = self.client.post(reverse('morning:join'), {})
        self.assertIn('parent', response.context['form'].errors)
        self.assertContains(response, response.context['form'].errors['parent'][0])

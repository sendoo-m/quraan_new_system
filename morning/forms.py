from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from accounts.models import User
from halls.models import Hall
from students.models import Student
from quran.models import Surah
from .models import (AcademicYear, EducationStage, GradeLevel, MorningHallProfile,
                     Program, TRACKS, WEEKDAYS)


def style_form(form):
    for field in form.fields.values():
        if isinstance(field.widget, forms.CheckboxSelectMultiple):
            continue
        field.widget.attrs.setdefault('class', 'form-check-input' if isinstance(field.widget, forms.CheckboxInput)
                                      else 'form-select' if isinstance(field.widget, forms.Select) else 'form-control')
    return form


class StyledForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_form(self)


class MorningJoinForm(StyledForm):
    first_name = forms.CharField(label='الاسم الأول', max_length=50)
    last_name = forms.CharField(label='باقي الاسم', max_length=50)
    date_of_birth = forms.DateField(label='تاريخ الميلاد', widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'))
    gender = forms.ChoiceField(label='النوع', choices=Student.GENDER_CHOICES)
    mobile = forms.CharField(label='الموبايل', max_length=20)
    emergency_phone = forms.CharField(label='رقم الطوارئ', max_length=20)
    stage = forms.ModelChoiceField(label='المرحلة', queryset=EducationStage.objects.all())
    grade = forms.ModelChoiceField(label='الصف', queryset=GradeLevel.objects.select_related('stage'))
    track = forms.ChoiceField(label='المسار', choices=TRACKS, widget=forms.RadioSelect)

    def clean_mobile(self):
        from students.forms import _clean_optional_phone
        return _clean_optional_phone(self.cleaned_data['mobile'])

    def clean_emergency_phone(self):
        from students.forms import _clean_optional_phone
        return _clean_optional_phone(self.cleaned_data['emergency_phone'])

    def __init__(self, *args, student=None, **kwargs):
        self.student = student
        super().__init__(*args, **kwargs)
        self.fields['track'].widget.attrs['class'] = 'form-check-input'
        self.fields['first_name'].widget.attrs.update(autocomplete='given-name', placeholder='اسم الطالب')
        self.fields['last_name'].widget.attrs.update(autocomplete='family-name', placeholder='الأب ثم الجد ثم العائلة')
        for name in ('mobile', 'emergency_phone'):
            self.fields[name].widget.attrs.update(type='tel', inputmode='tel', dir='ltr', autocomplete='tel')
        if student:
            for name in ('first_name', 'last_name', 'date_of_birth', 'gender', 'mobile', 'emergency_phone'):
                self.fields[name].initial = getattr(student, name)
            for name in ('first_name', 'last_name', 'date_of_birth', 'gender'):
                self.fields[name].disabled = True
            if hasattr(student, 'morning_profile'):
                profile = student.morning_profile
                for name, value in [('stage', profile.grade.stage_id), ('grade', profile.grade_id), ('track', profile.track)]:
                    self.fields[name].initial = value
                    self.fields[name].disabled = True

    def clean(self):
        data = super().clean()
        if self.student is None and data.get('first_name') and data.get('last_name') and data.get('date_of_birth'):
            from students.forms import find_duplicate_student
            if find_duplicate_student(data['first_name'], data['last_name'], data['date_of_birth']):
                raise ValidationError('الطالب مسجل بالفعل. اختر ملفه الحالي لاستكمال الالتحاق أو راجع الإدارة.')
        if data.get('date_of_birth') and data['date_of_birth'] >= timezone.localdate():
            self.add_error('date_of_birth', 'أدخل تاريخ ميلاد صحيحاً.')
        if data.get('grade') and data.get('stage') and data['grade'].stage_id != data['stage'].pk:
            self.add_error('grade', 'اختر صفاً من المرحلة المحددة.')
        return data


class SummerJoinForm(StyledForm):
    emergency_phone = forms.CharField(label='رقم الطوارئ', max_length=20)
    memorized_surahs = forms.ModelMultipleChoiceField(label='السور المحفوظة بالكامل',
        queryset=Surah.objects.order_by('number'), required=False,
        widget=forms.SelectMultiple(attrs={'size': 10}))
    uses_bus = forms.BooleanField(label='الاشتراك في الباص', required=False)
    bus_notes = forms.CharField(label='ملاحظات الباص', required=False, max_length=200)

    def clean_emergency_phone(self):
        from students.forms import _clean_optional_phone
        return _clean_optional_phone(self.cleaned_data['emergency_phone'])

    def clean(self):
        data = super().clean()
        if data.get('uses_bus') and not data.get('bus_notes'):
            self.add_error('bus_notes', 'اكتب ملاحظات الباص.')
        return data


class MorningHallForm(StyledForm):
    name = forms.CharField(label='اسم القاعة', max_length=100)
    location = forms.CharField(label='المكان', max_length=200)
    teacher = forms.ModelChoiceField(label='المعلم', queryset=User.objects.filter(role='teacher', is_active=True))
    max_students = forms.IntegerField(label='عدد المقاعد', min_value=1, initial=30)
    academic_year = forms.ModelChoiceField(label='العام الدراسي', queryset=AcademicYear.objects.all())
    stage = forms.ModelChoiceField(label='المرحلة', queryset=EducationStage.objects.all())
    grade = forms.ModelChoiceField(label='الصف', queryset=GradeLevel.objects.select_related('stage'))
    gender = forms.ChoiceField(label='النوع', choices=Student.GENDER_CHOICES)
    track = forms.ChoiceField(label='المسار', choices=TRACKS)

    def clean(self):
        data = super().clean()
        if data.get('grade') and data.get('stage') and data['grade'].stage_id != data['stage'].pk:
            self.add_error('grade', 'الصف غير تابع للمرحلة المختارة.')
        return data

    def save(self):
        data = self.cleaned_data
        hall = Hall.all_objects.create(program_id='morning', **{k: data[k] for k in
            ('name', 'location', 'teacher', 'max_students')})
        MorningHallProfile.objects.create(hall=hall, **{k: data[k] for k in
            ('academic_year', 'grade', 'gender', 'track')})
        return hall


class ProgramForm(forms.ModelForm):
    study_days = forms.MultipleChoiceField(label='أيام الدراسة', choices=WEEKDAYS,
                                           widget=forms.CheckboxSelectMultiple)
    class Meta:
        model = Program
        fields = ['name', 'study_days', 'starts_at', 'ends_at', 'late_minutes']
        labels = {'name': 'اسم البرنامج', 'starts_at': 'بداية الدوام', 'ends_at': 'نهاية الدوام', 'late_minutes': 'سماح التأخير بالدقائق'}
        widgets = {'starts_at': forms.TimeInput(attrs={'type': 'time'}), 'ends_at': forms.TimeInput(attrs={'type': 'time'})}

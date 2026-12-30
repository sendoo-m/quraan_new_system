"""Forms for morning administration inside the academy dashboard."""
from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q

from accounts.models import User
from students.models import Student
from .forms import MorningHallForm, ProgramForm, StyledForm
from .models import (AcademicYear, EducationStage, GradeLevel, MonthlyExclusion,
                     MorningCurriculum, MorningTeacherAttendance, TRACKS)


class AcademicYearForm(forms.ModelForm):
    class Meta:
        model = AcademicYear
        fields = ['name', 'starts_on', 'ends_on', 'semester']
        labels = {'name': 'اسم العام الدراسي', 'starts_on': 'بداية الدراسة',
                  'ends_on': 'نهاية الدراسة', 'semester': 'الفصل الدراسي الحالي'}
        widgets = {name: forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'})
                   for name in ('starts_on', 'ends_on')}


class StageForm(forms.ModelForm):
    class Meta:
        model = EducationStage
        fields = ['name', 'order']
        labels = {'name': 'اسم المرحلة', 'order': 'ترتيب العرض'}


class GradeForm(forms.ModelForm):
    class Meta:
        model = GradeLevel
        fields = ['stage', 'name', 'order', 'next_grade', 'is_final']
        labels = {'stage': 'المرحلة', 'name': 'اسم الصف', 'order': 'ترتيب الصف',
                  'next_grade': 'الصف التالي عند الترقية', 'is_final': 'صف نهائي — يؤرشف الطالب بعده'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['next_grade'].queryset = GradeLevel.objects.select_related('stage').exclude(pk=self.instance.pk)


class CurriculumForm(forms.ModelForm):
    class Meta:
        model = MorningCurriculum
        fields = ['academic_year', 'grade', 'semester', 'surahs', 'notes']
        labels = {'academic_year': 'العام الدراسي', 'grade': 'الصف', 'semester': 'الفصل الدراسي',
                  'surahs': 'السور المقررة', 'notes': 'ملاحظات المنهج'}
        widgets = {'surahs': forms.CheckboxSelectMultiple, 'notes': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['grade'].queryset = GradeLevel.objects.select_related('stage')
        self.fields['surahs'].queryset = self.fields['surahs'].queryset.order_by('number')


class MorningSettingsForm(ProgramForm):
    morning_enabled = forms.BooleanField(label='تفعيل المقرأة الصباحية', required=False,
        help_text='يمكن تجهيز الأعوام والقاعات والمناهج قبل فتح البرنامج للتسجيل والحضور.')


class HallManagementForm(MorningHallForm):
    is_active = forms.BooleanField(label='القاعة نشطة', required=False, initial=True)

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        super().__init__(*args, **kwargs)
        if instance:
            profile = instance.morning_profile
            self.initial.update({name: getattr(instance, name) for name in ('name', 'location', 'max_students', 'is_active')})
            self.initial.update(teacher=instance.teacher_id, academic_year=profile.academic_year_id,
                stage=profile.grade.stage_id, grade=profile.grade_id, gender=profile.gender, track=profile.track)
            # Historical attendance and reports must retain the hall's cohort.
            if instance.students.exists() or instance.placementlog_set.exists() or instance.programenrollment_set.exists():
                for name in ('academic_year', 'stage', 'grade', 'gender', 'track'):
                    self.fields[name].disabled = True
                    self.fields[name].help_text = 'محفوظ لحماية سجل القاعة. أضف قاعة أخرى للمجموعة الجديدة.'
            if instance.teacher_id:
                self.fields['teacher'].queryset = User.objects.filter(role='teacher').filter(Q(is_active=True) | Q(pk=instance.teacher_id))

    def clean(self):
        data = super().clean()
        if self.instance and data.get('max_students', 0) < self.instance.get_current_students_count():
            self.add_error('max_students', 'السعة لا يمكن أن تقل عن عدد الطلاب النشطين الحالي.')
        return data

    def save(self):
        if not self.instance:
            hall = super().save()
        else:
            hall = self.instance
            for name in ('name', 'location', 'teacher', 'max_students'):
                setattr(hall, name, self.cleaned_data[name])
            hall.save()
            profile = hall.morning_profile
            for name in ('academic_year', 'grade', 'gender', 'track'):
                setattr(profile, name, self.cleaned_data[name])
            profile.full_clean()
            profile.save()
        hall.is_active = self.cleaned_data['is_active']
        hall.save(update_fields=['is_active'])
        return hall


class StudentManagementForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = ['first_name', 'last_name', 'date_of_birth', 'gender', 'mobile', 'emergency_phone', 'notes']
        widgets = {'date_of_birth': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
                   'notes': forms.Textarea(attrs={'rows': 3})}

    def clean(self):
        data = super().clean()
        if Student.all_objects.filter(parent_id=self.instance.parent_id,
            first_name=data.get('first_name'), last_name=data.get('last_name')).exclude(pk=self.instance.pk).exists():
            raise ValidationError('يوجد ملف آخر بهذا الاسم لدى ولي الأمر نفسه.')
        return data

    def clean_mobile(self):
        from students.forms import _clean_optional_phone
        return _clean_optional_phone(self.cleaned_data.get('mobile'))

    def clean_date_of_birth(self):
        from django.utils import timezone
        value = self.cleaned_data.get('date_of_birth')
        if value and value >= timezone.localdate():
            raise ValidationError('أدخل تاريخ ميلاد صحيحاً.')
        return value

    def clean_emergency_phone(self):
        from students.forms import _clean_optional_phone
        return _clean_optional_phone(self.cleaned_data.get('emergency_phone'))


class TrackForm(forms.Form):
    track = forms.ChoiceField(label='المسار الجديد', choices=TRACKS)
    reason = forms.CharField(label='سبب النقل', widget=forms.Textarea(attrs={'rows': 3}), max_length=2000)


class PromotionForm(StyledForm):
    from_year = forms.ModelChoiceField(label='العام المنتهي', queryset=AcademicYear.objects.all())
    to_year = forms.ModelChoiceField(label='العام التالي', queryset=AcademicYear.objects.all())


class ExclusionForm(forms.ModelForm):
    class Meta:
        model = MonthlyExclusion
        fields = ['student', 'month', 'reason']
        labels = {'student': 'الطالب', 'month': 'الشهر — اختر اليوم الأول منه', 'reason': 'سبب الاستثناء'}
        widgets = {'month': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
                   'reason': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['student'].queryset = Student.all_objects.filter(morning_profile__isnull=False).select_related('parent')
        if self.instance.pk:
            self.fields['student'].disabled = True
            self.fields['month'].disabled = True


class TeacherAttendanceForm(forms.ModelForm):
    class Meta:
        model = MorningTeacherAttendance
        fields = ['teacher', 'date', 'status', 'check_in', 'check_out', 'late_minutes']
        labels = {'teacher': 'المعلم', 'date': 'التاريخ', 'status': 'الحالة', 'check_in': 'وقت الحضور',
                  'check_out': 'وقت الانصراف', 'late_minutes': 'دقائق التأخير المعتمدة'}
        widgets = {'date': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
                   'check_in': forms.TimeInput(format='%H:%M:%S', attrs={'type': 'time', 'step': 1}),
                   'check_out': forms.TimeInput(format='%H:%M:%S', attrs={'type': 'time', 'step': 1})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['teacher'].queryset = User.objects.filter(role='teacher').filter(
            Q(teaching_halls__program_id='morning') | Q(morningteacherattendance__isnull=False)).distinct()
        if self.instance.pk:
            self.fields['teacher'].disabled = True
            self.fields['date'].disabled = True

    def clean(self):
        data = super().clean()
        start, end = data.get('check_in'), data.get('check_out')
        if end and not start:
            self.add_error('check_out', 'لا يسجل الانصراف دون حضور.')
        if start and end and end < start:
            self.add_error('check_out', 'وقت الانصراف يجب ألا يسبق الحضور.')
        if data.get('status') in ('absent', 'excused') and (start or end):
            self.add_error('status', 'حالة الغياب لا تقبل أوقات حضور وانصراف.')
        return data

from django import forms

from certificates.models import CertificateTemplate
from students.models import Student
from halls.models import Hall
from .forms import StyledForm
from .models import EducationStage, GradeLevel


class MonthField(forms.DateField):
    def __init__(self, **kwargs):
        super().__init__(input_formats=['%Y-%m', '%Y-%m-%d'],
            widget=forms.DateInput(format='%Y-%m', attrs={'type': 'month'}), **kwargs)

    def clean(self, value):
        value = super().clean(value)
        if value and value.day != 1:
            raise forms.ValidationError('حدد الشهر أو اليوم الأول منه.')
        return value


def base_templates():
    return CertificateTemplate.all_objects.filter(program_id='morning',
        monthlycertificatebatch__isnull=True, morning_monthly_design__isnull=True)


class CertificateTargetForm(StyledForm):
    target_stage = forms.ModelChoiceField(label='المرحلة التعليمية', required=False, queryset=EducationStage.objects.all(), empty_label='جميع المراحل')
    target_grade = forms.ModelChoiceField(label='الصف الدراسي', required=False, queryset=GradeLevel.objects.select_related('stage'), empty_label='جميع صفوف المرحلة')

    def clean(self):
        data = super().clean()
        if data.get('target_grade') and (not data.get('target_stage') or data['target_grade'].stage_id != data['target_stage'].pk):
            self.add_error('target_grade', 'اختر صفاً من المرحلة المحددة.')
        return data


class CohortFilter(StyledForm):
    month = MonthField(label='شهر الشهادة', required=False)
    stage = forms.ModelChoiceField(label='المرحلة', required=False, queryset=EducationStage.objects.all(), empty_label='جميع المراحل')
    grade = forms.ModelChoiceField(label='الصف', required=False, queryset=GradeLevel.objects.select_related('stage'), empty_label='جميع الصفوف')
    q = forms.CharField(label='بحث بالاسم أو الهاتف', required=False, max_length=100)

    def clean(self):
        data = super().clean()
        if data.get('grade') and data.get('stage') and data['grade'].stage_id != data['stage'].pk:
            self.add_error('grade', 'الصف لا يتبع المرحلة المحددة.')
        return data


class MonthlyIssueForm(StyledForm):
    month = MonthField(label='شهر الإصدار')
    template = forms.ModelChoiceField(label='قالب الشهادة', queryset=base_templates())
    excluded = forms.ModelMultipleChoiceField(label='طلاب مستثنون من شهادة هذا الشهر', required=False,
        queryset=Student.all_objects.none())
    reason = forms.CharField(label='سبب استثناء الطلاب المحددين', required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def clean(self):
        data = super().clean()
        if data.get('excluded') and not data.get('reason', '').strip():
            self.add_error('reason', 'سبب الاستثناء مطلوب.')
        return data


class RecipientFilter(CohortFilter):
    hall = forms.ModelChoiceField(label='القاعة', required=False,
        queryset=Hall.all_objects.filter(program_id='morning'), empty_label='كل القاعات')

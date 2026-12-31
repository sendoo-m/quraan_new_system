from django import forms
from django.core.exceptions import ValidationError

from .models import MorningAttendance, MorningEvaluation, MorningHall, MorningCertificateTarget


class MorningStudentRecordForm(forms.ModelForm):
    def clean(self):
        data = super().clean()
        student = data.get('student')
        if not self.instance.pk and student and (student.program_id != 'morning' or student.status != 'active' or not student.hall_id):
            self.add_error('student', 'اختر طالباً نشطاً ومسكنًا في قاعة صباحية.')
        if not self.instance.pk and student and data.get('date') and type(self.instance).all_objects.filter(
                program_id='morning', student=student, date=data['date']).exists():
            raise ValidationError('يوجد سجل لهذا الطالب في اليوم نفسه؛ افتحه للتعديل بدلاً من إضافة سجل آخر.')
        return data


class MorningAttendanceForm(MorningStudentRecordForm):
    class Meta:
        model = MorningAttendance
        fields = '__all__'

    def clean(self):
        data = super().clean()
        arrival, departure = data.get('arrival_time'), data.get('departure_time')
        if departure and not arrival:
            self.add_error('departure_time', 'لا يسجل الانصراف دون وقت حضور.')
        if departure and arrival and departure < arrival:
            self.add_error('departure_time', 'الانصراف يجب ألا يسبق الحضور.')
        return data


class MorningEvaluationForm(MorningStudentRecordForm):
    class Meta:
        model = MorningEvaluation
        fields = '__all__'


class MorningTargetForm(forms.ModelForm):
    class Meta:
        model = MorningCertificateTarget
        fields = '__all__'

    def clean(self):
        data = super().clean()
        template = data.get('template') or getattr(self.instance, 'template', None)
        if template and (hasattr(template, 'monthlycertificatebatch') or hasattr(template, 'morning_monthly_design')):
            raise ValidationError('الفئة المستهدفة للنسخة الشهرية محفوظة. عدل القالب الأساسي فقط.')
        return data


class MorningHallAdminForm(forms.ModelForm):
    class Meta:
        model = MorningHall
        fields = '__all__'

    def clean(self):
        data = super().clean()
        if data.get('max_students') is not None and data['max_students'] < 1:
            self.add_error('max_students', 'حدد مقعداً واحداً على الأقل.')
        if self.instance.pk and data.get('max_students', 0) < self.instance.get_current_students_count():
            self.add_error('max_students', 'السعة لا يمكن أن تقل عن عدد الطلاب النشطين.')
        return data

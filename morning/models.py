from datetime import time

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

WEEKDAYS = [('saturday', 'السبت'), ('sunday', 'الأحد'), ('monday', 'الاثنين'),
            ('tuesday', 'الثلاثاء'), ('wednesday', 'الأربعاء'), ('thursday', 'الخميس'), ('friday', 'الجمعة')]
TRACKS = [('curriculum', 'منهج دراسي'), ('advanced', 'مستوى حفظ أعلى')]


def default_days():
    return ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday']


class Program(models.Model):
    code = models.CharField(primary_key=True, max_length=12, choices=[('summer', 'الصيفية'), ('morning', 'الصباحية')])
    name = models.CharField(max_length=100)
    study_days = models.JSONField(default=default_days)
    starts_at = models.TimeField(default=time(6, 45))
    ends_at = models.TimeField(default=time(7, 45))
    late_minutes = models.PositiveSmallIntegerField(default=0)

    def clean(self):
        if not self.study_days or not set(self.study_days) <= dict(WEEKDAYS).keys():
            raise ValidationError({'study_days': 'اختر أيام دراسة صالحة.'})
        if self.ends_at <= self.starts_at:
            raise ValidationError({'ends_at': 'وقت النهاية يجب أن يكون بعد البداية.'})

    def __str__(self):
        return self.name


class EducationStage(models.Model):
    name = models.CharField(max_length=80, unique=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['order', 'pk']

    def __str__(self):
        return self.name


class GradeLevel(models.Model):
    stage = models.ForeignKey(EducationStage, on_delete=models.PROTECT, related_name='grades')
    name = models.CharField(max_length=80)
    order = models.PositiveSmallIntegerField(default=0)
    next_grade = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True)
    is_final = models.BooleanField(default=False)

    class Meta:
        ordering = ['stage__order', 'order', 'pk']
        constraints = [models.UniqueConstraint(fields=['stage', 'name'], name='unique_stage_grade')]

    def clean(self):
        if self.is_final and self.next_grade_id:
            raise ValidationError('الصف النهائي لا يليه صف آخر.')
        seen = {self.pk} if self.pk else set()
        node = self.next_grade
        while node:
            if node.pk in seen:
                raise ValidationError('سلسلة الصفوف تحتوي على دورة.')
            seen.add(node.pk)
            node = node.next_grade

    def __str__(self):
        return f'{self.stage} — {self.name}'


class AcademicYear(models.Model):
    name = models.CharField(max_length=30, unique=True)
    starts_on = models.DateField()
    ends_on = models.DateField()
    is_current = models.BooleanField(default=False)
    semester = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(3)])

    class Meta:
        ordering = ['-starts_on']
        constraints = [models.UniqueConstraint(fields=['is_current'], condition=models.Q(is_current=True), name='one_current_morning_year')]

    def clean(self):
        if self.ends_on and self.starts_on and self.ends_on < self.starts_on:
            raise ValidationError('نهاية العام يجب ألا تسبق بدايته.')

    def __str__(self):
        return self.name


class MorningCurriculum(models.Model):
    grade = models.ForeignKey(GradeLevel, on_delete=models.PROTECT)
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    semester = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(3)])
    surahs = models.ManyToManyField('quran.Surah')
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['grade', 'academic_year', 'semester'], name='unique_morning_curriculum')]

    def __str__(self):
        return f'{self.grade} — {self.academic_year} — الفصل {self.semester}'


class MorningStudentProfile(models.Model):
    student = models.OneToOneField('students.Student', on_delete=models.CASCADE, related_name='morning_profile')
    grade = models.ForeignKey(GradeLevel, on_delete=models.PROTECT)
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    track = models.CharField(max_length=15, choices=TRACKS)
    graduated_at = models.DateTimeField(null=True, blank=True)


class MorningHallProfile(models.Model):
    hall = models.OneToOneField('halls.Hall', on_delete=models.CASCADE, related_name='morning_profile')
    grade = models.ForeignKey(GradeLevel, on_delete=models.PROTECT)
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    gender = models.CharField(max_length=1, choices=[('m', 'ولد'), ('f', 'بنت')])
    track = models.CharField(max_length=15, choices=TRACKS)

    def clean(self):
        if self.hall_id and self.hall.program_id != 'morning':
            raise ValidationError('هذه القاعة ليست صباحية.')
        if self.hall_id and (not self.hall.teacher_id or self.hall.supervisor_id or self.hall.general_supervisor_id):
            raise ValidationError('القاعة الصباحية ترتبط بمعلم فقط دون مشرفين.')


class ProgramEnrollment(models.Model):
    """One student identity; independent, retained participation per program/period."""
    student = models.ForeignKey('students.Student', on_delete=models.CASCADE, related_name='program_enrollments')
    program = models.ForeignKey(Program, on_delete=models.PROTECT)
    period = models.CharField(max_length=40)
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, null=True, blank=True)
    grade = models.ForeignKey(GradeLevel, on_delete=models.PROTECT, null=True, blank=True)
    track = models.CharField(max_length=15, choices=TRACKS, blank=True)
    hall = models.ForeignKey('halls.Hall', on_delete=models.SET_NULL, null=True, blank=True)
    status = models.CharField(max_length=20, default='pending')
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)

    @property
    def display_period(self):
        if self.academic_year_id:
            return self.academic_year.name
        return 'السجل السابق' if self.period == 'legacy' else self.period.replace('summer-', 'صيف ')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['student', 'program', 'period'], name='unique_student_program_period')]
        ordering = ['-started_at', '-pk']


class PlacementLog(models.Model):
    enrollment = models.ForeignKey(ProgramEnrollment, on_delete=models.CASCADE, related_name='placements')
    hall = models.ForeignKey('halls.Hall', on_delete=models.SET_NULL, null=True)
    starts_on = models.DateField(default=timezone.localdate)
    ends_on = models.DateField(null=True, blank=True)


class TrackChangeLog(models.Model):
    student = models.ForeignKey('students.Student', on_delete=models.PROTECT)
    old_track = models.CharField(max_length=15)
    new_track = models.CharField(max_length=15)
    old_hall = models.ForeignKey('halls.Hall', on_delete=models.SET_NULL, null=True, related_name='+')
    new_hall = models.ForeignKey('halls.Hall', on_delete=models.SET_NULL, null=True, related_name='+')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class PromotionLog(models.Model):
    student = models.ForeignKey('students.Student', on_delete=models.PROTECT)
    from_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name='+')
    to_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name='+')
    old_grade = models.ForeignKey(GradeLevel, on_delete=models.PROTECT, related_name='+')
    new_grade = models.ForeignKey(GradeLevel, on_delete=models.PROTECT, null=True, related_name='+')
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['student', 'from_year'], name='one_promotion_per_student_year')]


class MorningTeacherAttendance(models.Model):
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    date = models.DateField(default=timezone.localdate)
    check_in = models.TimeField(null=True, blank=True)
    check_out = models.TimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=[('present', 'حاضر'), ('late', 'متأخر'), ('absent', 'غائب'), ('excused', 'بعذر')], default='present')
    late_minutes = models.PositiveIntegerField(default=0)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['teacher', 'date'], name='unique_morning_teacher_day')]


class MorningCertificateTarget(models.Model):
    template = models.OneToOneField('certificates.CertificateTemplate', on_delete=models.CASCADE, related_name='morning_target')
    stage = models.ForeignKey(EducationStage, on_delete=models.PROTECT, null=True, blank=True)
    grade = models.ForeignKey(GradeLevel, on_delete=models.PROTECT, null=True, blank=True)

    def clean(self):
        if self.grade_id and (not self.stage_id or self.grade.stage_id != self.stage_id):
            raise ValidationError({'grade': 'اختر صفاً من المرحلة المحددة.'})
        if self.template_id and self.template.program_id != 'morning':
            raise ValidationError('هذا التحديد لقوالب الصباحية فقط.')

    def __str__(self):
        return str(self.grade or self.stage or 'جميع المراحل والصفوف')


class MonthlyCertificateBatch(models.Model):
    month = models.DateField(unique=True)
    template = models.OneToOneField('certificates.CertificateTemplate', on_delete=models.PROTECT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class MonthlyCertificateDesign(models.Model):
    """Additional immutable designs inside the existing single monthly batch."""
    batch = models.ForeignKey(MonthlyCertificateBatch, on_delete=models.PROTECT, related_name='designs')
    source = models.ForeignKey('certificates.CertificateTemplate', on_delete=models.PROTECT, related_name='morning_runs')
    snapshot = models.OneToOneField('certificates.CertificateTemplate', on_delete=models.PROTECT, related_name='morning_monthly_design')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['batch', 'source'], name='unique_morning_month_design')]


class MonthlyExclusion(models.Model):
    student = models.ForeignKey('students.Student', on_delete=models.PROTECT)
    month = models.DateField()
    reason = models.TextField()
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        if self.month and self.month.day != 1:
            raise ValidationError({'month': 'حدد اليوم الأول من الشهر.'})
        if self.month and MonthlyAward.objects.filter(batch__month=self.month).exists():
            raise ValidationError('صدرت شهادات الشهر بالفعل. لا تعدل الاستثناءات بعد الإصدار.')



    class Meta:
        constraints = [models.UniqueConstraint(fields=['student', 'month'], name='unique_monthly_exclusion')]


class MonthlyAward(models.Model):
    batch = models.ForeignKey(MonthlyCertificateBatch, on_delete=models.PROTECT)
    student = models.ForeignKey('students.Student', on_delete=models.PROTECT)
    certificate = models.OneToOneField('certificates.IssuedCertificate', on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['batch', 'student'], name='unique_monthly_award')]


from students.models import Student
from halls.models import Hall


class MorningStudent(Student):
    class Meta:
        proxy = True
        verbose_name = 'طالب الصباحية'
        verbose_name_plural = 'طلاب الصباحية'


class MorningHall(Hall):
    def clean(self):
        super().clean()
        if not self.teacher_id or self.supervisor_id or self.general_supervisor_id:
            raise ValidationError('القاعة الصباحية تتطلب معلماً ولا ترتبط بمشرفين.')

    class Meta:
        proxy = True
        verbose_name = 'قاعة الصباحية'
        verbose_name_plural = 'قاعات الصباحية'


from attendance.models import StudentAttendance
from evaluations.models import DailyFollowUp, StudentEvaluation
from certificates.models import CertificateTemplate, IssuedCertificate


class MorningAttendance(StudentAttendance):
    class Meta:
        proxy = True
        verbose_name = 'حضور طالب صباحي'
        verbose_name_plural = 'حضور وانصراف طلاب الصباحية'


class MorningFollowUp(DailyFollowUp):
    class Meta:
        proxy = True
        verbose_name = 'متابعة صباحية'
        verbose_name_plural = 'المتابعات اليومية للصباحية'


class MorningEvaluation(StudentEvaluation):
    class Meta:
        proxy = True
        verbose_name = 'تقييم صباحي'
        verbose_name_plural = 'تقييمات طلاب الصباحية'


class MorningCertificate(CertificateTemplate):
    class Meta:
        proxy = True
        verbose_name = 'تصميم شهادة صباحية'
        verbose_name_plural = 'تصاميم شهادات الصباحية'


class MorningIssuedCertificate(IssuedCertificate):
    class Meta:
        proxy = True
        verbose_name = 'شهادة صباحية صادرة'
        verbose_name_plural = 'شهادات الصباحية الصادرة'

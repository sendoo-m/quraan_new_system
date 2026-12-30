from django.db import models
from accounts.models import User
from django.utils.translation import gettext_lazy as _
from morning.scope import ProgramRecord


class Hall(ProgramRecord):
    name = models.CharField(max_length=100, verbose_name=_('اسم القاعة'))
    location = models.CharField(max_length=200, verbose_name=_('موقع القاعة'))
    age_group = models.ForeignKey(
        'students.AgeGroup',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='halls',
        verbose_name=_('الفئة العمرية')
    )
    max_students = models.PositiveIntegerField(default=30, verbose_name=_('أقصى عدد للطلاب'))

    general_supervisor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='managed_halls',
        limit_choices_to={'role': 'general_supervisor'},
        verbose_name=_('المشرف العام المسؤول')
    )
    teacher = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='teaching_halls',
        limit_choices_to={'role': 'teacher'},
        verbose_name=_('المعلم')
    )
    supervisor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='supervising_halls',
        limit_choices_to={'role': 'hall_supervisor'},
        verbose_name=_('مشرف القاعة')
    )

    current_juz = models.PositiveIntegerField(
        default=30,
        verbose_name=_('الجزء الحالي الذي تبدأ منه القاعة')
    )
    required_completed_juz_count = models.PositiveIntegerField(
        default=0,
        verbose_name=_('عدد الأجزاء المطلوبة قبل دخول القاعة')
    )
    is_advanced = models.BooleanField(
        default=False,
        verbose_name=_('قاعة مستوى أعلى'),
        help_text=_('يُسكَّن فيها تلقائياً من حفظ بعد آخر جزء في التصنيف (الإعدادات العامة)')
    )

    schedule_template = models.ForeignKey(
        'halls.ScheduleTemplate',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='halls',
        verbose_name=_('الجدول النموذجي')
    )

    is_active = models.BooleanField(default=True, verbose_name=_('نشطة'))
    created_at = models.DateTimeField(auto_now_add=True)

    # ══════════════════════════════════════════
    def get_effective_sessions(self):
        """
        الحصص الفعلية للقاعة: الجدول الموحد المُسند لها أولاً،
        وإلا جدولها الخاص القديم — مرتبة بالأيام ثم الوقت.
        """
        if self.schedule_template_id:
            return sort_sessions(self.schedule_template.entries.select_related('subject'))
        return sort_sessions(self.schedules.select_related('subject'))

    def get_current_students_count(self):
        from students.models import Student
        return Student.all_objects.filter(hall=self, program_id=self.program_id, status='active').count()

    def has_available_seats(self):
        return self.get_current_students_count() < self.max_students

    def get_available_seats(self):
        return self.max_students - self.get_current_students_count()

    def accepts_student(self, student):
        """
        تفحص إن كانت القاعة تقبل الطالب بناءً على:
        1. القاعة نشطة
        2. يوجد مقاعد متاحة
        3. عمر الطالب ضمن نطاق الفئة العمرية للقاعة
        4. عدد الأجزاء المحفوظة يساوي أو يزيد على الحد المطلوب
        """
        if self.program_id != student.program_id:
            return False, 'الطالب والقاعة في برنامجين مختلفين'
        if self.program_id == 'morning':
            from morning.services import morning_hall_accepts
            return morning_hall_accepts(self, student)
        if not self.is_active:
            return False, 'القاعة غير نشطة'

        if not self.has_available_seats():
            return False, f'تم اكتمال العدد ({self.max_students} طالب)'

        # ← التغيير: فحص العمر مباشرة بدل مقارنة age_group_id
        if self.age_group:
            age = student.calculate_age()
            if not (self.age_group.min_age <= age <= self.age_group.max_age):
                return False, (
                    f'عمر الطالب ({age} سنة) خارج نطاق القاعة '
                    f'({self.age_group.min_age}–{self.age_group.max_age} سنة)'
                )

        student_juz = student.get_completed_juz_count()
        if student_juz < self.required_completed_juz_count:
            return False, (
                f'مستوى الحفظ غير كافٍ — '
                f'الطالب أتمّ {student_juz} جزء '
                f'والمطلوب {self.required_completed_juz_count} جزء'
            )

        return True, 'الطالب مناسب للقاعة'

    # ══════════════════════════════════════════
    def __str__(self):
        ag = self.age_group.name if self.age_group else 'بدون فئة'
        return f"{self.name} — {ag}"

    class Meta:
        base_manager_name = 'all_objects'
        default_manager_name = 'objects'
        verbose_name = _('قاعة')
        verbose_name_plural = _('القاعات')
        ordering = ['name']


class Subject(models.Model):
    name = models.CharField(max_length=100, verbose_name=_('اسم المادة'))
    description = models.TextField(blank=True, verbose_name=_('وصف المادة'))
    is_active = models.BooleanField(default=True, verbose_name=_('نشطة'))

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = _('مادة')
        verbose_name_plural = _('المواد الدراسية')


class HallSchedule(models.Model):
    DAYS = [
        ('sunday',   _('الأحد')),
        ('tuesday',  _('الثلاثاء')),
        ('thursday', _('الخميس')),
    ]

    hall = models.ForeignKey(
        Hall,
        on_delete=models.CASCADE,
        related_name='schedules',
        verbose_name=_('القاعة')
    )
    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        verbose_name=_('المادة')
    )
    day        = models.CharField(max_length=15, choices=DAYS, verbose_name=_('اليوم'))
    start_time = models.TimeField(verbose_name=_('وقت البداية'))
    end_time   = models.TimeField(verbose_name=_('وقت النهاية'))

    def __str__(self):
        return f"{self.hall.name} | {self.subject.name} | {self.get_day_display()}"

    class Meta:
        verbose_name        = _('جدول قاعة')
        verbose_name_plural = _('جداول القاعات')
        ordering            = ['day', 'start_time']
        unique_together     = ['hall', 'day', 'start_time']

# أيام الأسبوع الكاملة
ALL_DAYS = [
    # ('saturday',  _('السبت')),
    ('sunday',    _('الأحد')),
    # ('monday',    _('الاثنين')),
    ('tuesday',   _('الثلاثاء')),
    # ('wednesday', _('الأربعاء')),
    ('thursday',  _('الخميس')),
    # ('friday',    _('الجمعة')),
]


# ترتيب الأيام الصحيح (الترتيب الأبجدي للنص يضع الخميس قبل الثلاثاء)
DAY_ORDER = {key: i for i, (key, _) in enumerate(ALL_DAYS)}


def sort_sessions(entries):
    return sorted(entries, key=lambda e: (DAY_ORDER.get(e.day, 99), e.start_time))


class ScheduleTemplate(models.Model):
    """
    الجدول الموحد: يُنشأ مرة واحدة (الأيام والحصص والمواد) ثم تُضاف إليه القاعات.
    """
    name        = models.CharField(max_length=100, verbose_name=_('اسم الجدول'))
    description = models.TextField(blank=True, verbose_name=_('وصف'))
    is_active   = models.BooleanField(default=True, verbose_name=_('نشط'))
    is_default  = models.BooleanField(
        default=False, verbose_name=_('الجدول الافتراضي'),
        help_text=_('يُسند تلقائياً لأي قاعة جديدة'),
    )
    created_at  = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:
            ScheduleTemplate.objects.exclude(pk=self.pk).filter(is_default=True).update(is_default=False)

    @classmethod
    def get_default(cls):
        return cls.objects.filter(is_default=True, is_active=True).first()

    def get_periods(self):
        """
        الحصص كصفوف: كل وقت (بداية، نهاية) صف، وفيه مادة كل يوم.
        → [{'start': t, 'end': t, 'cells': {'sunday': entry|None, ...}}]
        """
        rows = {}
        for e in self.entries.select_related('subject'):
            row = rows.setdefault((e.start_time, e.end_time), {
                'start': e.start_time, 'end': e.end_time,
                'cells': {d: None for d, _ in ALL_DAYS},
            })
            row['cells'][e.day] = e
        return [rows[k] for k in sorted(rows)]

    def get_halls_count(self):
        return self.halls.count()

    def get_entries_count(self):
        return self.entries.count()

    def __str__(self):
        return self.name

    class Meta:
        verbose_name        = _('جدول نموذجي')
        verbose_name_plural = _('الجداول النموذجية')
        ordering            = ['name']


class ScheduleTemplateEntry(models.Model):
    """حصة واحدة داخل الجدول النموذجي"""
    template   = models.ForeignKey(
        ScheduleTemplate,
        on_delete=models.CASCADE,
        related_name='entries',
        verbose_name=_('الجدول')
    )
    subject    = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        verbose_name=_('المادة')
    )
    day        = models.CharField(max_length=15, choices=ALL_DAYS, verbose_name=_('اليوم'))
    start_time = models.TimeField(verbose_name=_('وقت البداية'))
    end_time   = models.TimeField(verbose_name=_('وقت النهاية'))

    def __str__(self):
        return f"{self.template.name} | {self.get_day_display()} | {self.subject.name}"

    class Meta:
        verbose_name        = _('حصة في الجدول')
        verbose_name_plural = _('حصص الجداول')
        ordering            = ['day', 'start_time']
        unique_together     = ['template', 'day', 'start_time']

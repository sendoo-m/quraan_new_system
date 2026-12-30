from django.db import models
from django.core.exceptions import ValidationError
from accounts.models import User
from quran.models import Surah
from django.utils.translation import gettext_lazy as _
from morning.scope import ProgramRecord, switching_program


class AgeGroup(models.Model):
    name    = models.CharField(max_length=100, verbose_name=_('اسم الفئة'))
    min_age = models.PositiveIntegerField(verbose_name=_('الحد الأدنى للسن'))
    max_age = models.PositiveIntegerField(verbose_name=_('الحد الأقصى للسن'))
    order   = models.PositiveIntegerField(default=0, verbose_name=_('الترتيب'))
    is_active = models.BooleanField(default=True, verbose_name=_('نشطة'))

    def clean(self):
        if self.min_age > self.max_age:
            raise ValidationError('الحد الأدنى يجب أن يكون أقل من أو يساوي الحد الأقصى')

    def __str__(self):
        return f"{self.name} ({self.min_age} - {self.max_age} سنة)"

    class Meta:
        verbose_name        = _('فئة عمرية')
        verbose_name_plural = _('الفئات العمرية')
        ordering            = ['order', 'min_age']


class Student(ProgramRecord):
    STATUS_PENDING  = 'pending'
    STATUS_ACTIVE   = 'active'
    STATUS_INACTIVE = 'inactive'
    STATUS_REJECTED = 'rejected'
    STATUS_WITHDRAWN = 'withdrawn'
    STATUS_ARCHIVED = 'archived'
    archived_at = models.DateTimeField(null=True, blank=True)

    STATUS_CHOICES = [
        (STATUS_PENDING,  _('في انتظار التسكين')),
        (STATUS_ACTIVE,   _('نشط')),
        (STATUS_INACTIVE, _('غير نشط')),
        (STATUS_REJECTED, _('مرفوض لعدم وجود قاعة مناسبة')),
        (STATUS_WITHDRAWN, _('محذوف من الكشوف')),
        (STATUS_ARCHIVED, _('مؤرشف — أتم الدراسة')),
    ]

    REMOVAL_REASONS = [
        ('absence',   _('غياب متكرر')),
        ('withdrew',  _('انسحب / لم يعد يحضر')),
        ('duplicate', _('تسجيل مكرر')),
        ('other',     _('سبب آخر')),
    ]

    first_name      = models.CharField(max_length=50, verbose_name=_('الاسم الأول'))
    last_name       = models.CharField(max_length=50, verbose_name=_('اسم الرباعي'))
    date_of_birth   = models.DateField(verbose_name=_('تاريخ الميلاد'))
    GENDER_CHOICES  = [('m', _('ولد')), ('f', _('بنت'))]
    gender          = models.CharField(max_length=1, choices=GENDER_CHOICES, blank=True, verbose_name=_('النوع'))
    emergency_phone = models.CharField(max_length=20, blank=True, verbose_name=_('رقم موبايل الطوارئ'))
    mobile = models.CharField(max_length=20, blank=True, verbose_name=_('الموبايل'))

    age_group = models.ForeignKey(
        'students.AgeGroup',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='students',
        verbose_name=_('الفئة العمرية')
    )

    # ✅ تمت إزالة profile_picture لتوفير المساحة

    memorized_surahs = models.ManyToManyField(
        Surah,
        blank=True,
        verbose_name=_('السور المحفوظة'),
        related_name='memorized_by'
    )

    parent = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='children',
        limit_choices_to={'role': 'parent'},
        verbose_name=_('ولي الأمر')
    )
    hall = models.ForeignKey(
        'halls.Hall',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='students',
        verbose_name=_('القاعة')
    )

    uses_bus  = models.BooleanField(default=False, verbose_name=_('يشترك في الباص'))
    bus_notes = models.CharField(max_length=200, blank=True, verbose_name=_('ملاحظات الباص'))

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        verbose_name=_('حالة الطالب')
    )
    registration_date = models.DateField(auto_now_add=True, verbose_name=_('تاريخ التسجيل'))

    # الحذف من الكشوف: الطالب يختفي من الأعداد والقوائم، ويبقى سجله ليمكن استرجاعه
    removed_at        = models.DateTimeField(null=True, blank=True, verbose_name=_('تاريخ الحذف'))
    removal_reason    = models.CharField(max_length=20, blank=True, choices=REMOVAL_REASONS, verbose_name=_('سبب الحذف'))
    removal_note      = models.CharField(max_length=200, blank=True, verbose_name=_('ملاحظة الحذف'))
    last_hall         = models.ForeignKey('halls.Hall', on_delete=models.SET_NULL, null=True, blank=True,
                                          related_name='removed_students', verbose_name=_('كان في قاعة'))
    notes = models.TextField(blank=True, verbose_name=_('ملاحظات عامة'))

    # ══════════════════════════════════════════

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}"

    def calculate_age(self, at=None):
        """السن بالسنوات في تاريخ احتساب السن (الإعدادات) أو اليوم"""
        from .age_policy import age_in_years
        return age_in_years(self.date_of_birth, at)

    def age_display(self):
        from .age_policy import age_in_months, describe_months
        return describe_months(age_in_months(self.date_of_birth))

    def get_matching_age_group(self):
        age = self.calculate_age()
        return AgeGroup.objects.filter(
            min_age__lte=age,
            max_age__gte=age,
            is_active=True
        ).order_by('order').first()

    def get_memorization_level(self):
        return self.memorized_surahs.count()

    def get_completed_juz_count(self):
        """
        يحسب عدد الأجزاء المكتملة فعلاً.
        الجزء مكتمل = حُفظت كل سوره.
        الحفظ تسلسلي من الجزء 30 نزولاً — يتوقف عند أول جزء ناقص.

        أمثلة:
          - يحفظ الإخلاص فقط      → 0 (الجزء 30 غير مكتمل)
          - يحفظ كل سور الجزء 30   → 1
          - يحفظ كاملاً 30 و29 و28  → 3
        """
        memorized_juzs = set(self.memorized_surahs.values_list('juz', flat=True))
        completed = 0

        for juz_number in sorted(memorized_juzs, reverse=True):  # من 30 نزولاً
            total_in_juz     = Surah.objects.filter(juz=juz_number).count()
            memorized_in_juz = self.memorized_surahs.filter(juz=juz_number).count()

            if memorized_in_juz >= total_in_juz:
                completed += 1
            else:
                break  # جزء غير مكتمل — نتوقف

        return completed

    def get_target_juz(self):
        """
        يحدد الجزء الذي يجب تسكين الطالب فيه.
        target_juz = 30 - عدد_الأجزاء_المكتملة

        أمثلة:
          - أكمل 0 جزء  → الجزء 30
          - أكمل 1 جزء  → الجزء 29
          - أكمل 3 أجزاء → الجزء 27
        """
        target = 30 - self.get_completed_juz_count()
        return max(target, 1)  # الحد الأدنى 1 للحافظ الكامل

    def save(self, *args, **kwargs):
        if self.pk and not switching_program():
            previous = type(self).all_objects.filter(pk=self.pk).values_list('program_id', flat=True).first()
            if previous and previous != self.program_id:
                raise ValidationError('تغيير البرنامج يتم من خدمة الالتحاق مع حفظ السجل السابق.')
        if self.hall_id and self.hall.program_id != self.program_id:
            raise ValidationError('برنامج الطالب لا يطابق برنامج القاعة.')
        if not self.gender:  # تخمين من الاسم إن لم يُحدَّد — يمكن تعديله لاحقاً
            from certificates.text import guess_gender
            self.gender = guess_gender(self.first_name)
        matched = self.get_matching_age_group() if self.program_id == 'summer' else None
        if matched:
            self.age_group = matched
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.get_full_name()} ({self.calculate_age()} سنة)"

    class Meta:
        base_manager_name = 'all_objects'
        default_manager_name = 'objects'
        verbose_name        = _('طالب')
        verbose_name_plural = _('الطلاب')
        ordering            = ['first_name', 'last_name']
        unique_together     = [['parent', 'first_name', 'last_name']]  # ← جديد

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils.translation import gettext_lazy as _


class User(AbstractUser):
    ROLE_GENERAL_MANAGER    = 'general_manager'
    ROLE_GENERAL_SUPERVISOR = 'general_supervisor'
    ROLE_HALL_SUPERVISOR    = 'hall_supervisor'
    ROLE_TEACHER            = 'teacher'
    ROLE_PARENT             = 'parent'

    ROLES = [
        (ROLE_GENERAL_MANAGER,    _('مدير عام')),
        (ROLE_GENERAL_SUPERVISOR, _('مشرف عام')),
        (ROLE_HALL_SUPERVISOR,    _('مشرف قاعات')),
        (ROLE_TEACHER,            _('معلم')),
        (ROLE_PARENT,             _('ولي أمر')),
    ]

    role = models.CharField(
        max_length=30,
        choices=ROLES,
        default=ROLE_PARENT,
        verbose_name=_('الدور الوظيفي')
    )
    phone = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        unique=True,           # ← جديد: لا يُسمح بتكرار رقم الهاتف
        verbose_name=_('رقم الهاتف')
    )
    profile_picture = models.ImageField(
        upload_to='profiles/',
        blank=True,
        null=True,
        verbose_name=_('الصورة الشخصية')
    )

    can_manage_users       = models.BooleanField(default=False, verbose_name=_('إدارة المستخدمين'))
    can_manage_halls       = models.BooleanField(default=False, verbose_name=_('إدارة القاعات'))
    can_manage_students    = models.BooleanField(default=False, verbose_name=_('إدارة الطلاب'))
    can_manage_attendance  = models.BooleanField(default=False, verbose_name=_('إدارة الحضور'))
    can_manage_evaluations = models.BooleanField(default=False, verbose_name=_('إدارة التقييمات'))
    can_manage_settings    = models.BooleanField(default=False, verbose_name=_('إدارة الإعدادات'))

    @property
    def is_general_manager(self):
        return self.role == self.ROLE_GENERAL_MANAGER

    @property
    def is_general_supervisor(self):
        return self.role == self.ROLE_GENERAL_SUPERVISOR

    @property
    def is_hall_supervisor(self):
        return self.role == self.ROLE_HALL_SUPERVISOR

    @property
    def is_teacher(self):
        return self.role == self.ROLE_TEACHER

    @property
    def is_parent(self):
        return self.role == self.ROLE_PARENT

    @property
    def is_staff_member(self):
        return self.role != self.ROLE_PARENT

    def has_full_access(self):
        return self.is_general_manager

    def save(self, *args, **kwargs):
        # تحويل الهاتف الفارغ إلى None لتجنب تعارض unique مع القيم الفارغة
        if self.phone == '':
            self.phone = None
        # حساب createsuperuser يُنشأ افتراضياً كـ "ولي أمر" — نجعله مديراً عاماً
        if self._state.adding and self.is_superuser and self.role == self.ROLE_PARENT:
            self.role = self.ROLE_GENERAL_MANAGER
        if self.is_general_manager:
            self.can_manage_users       = True
            self.can_manage_halls       = True
            self.can_manage_students    = True
            self.can_manage_attendance  = True
            self.can_manage_evaluations = True
            self.can_manage_settings    = True
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.get_full_name()} ({self.get_role_display()})"

    class Meta:
        verbose_name        = _('مستخدم')
        verbose_name_plural = _('المستخدمون')

class SiteSettings(models.Model):
    summer_enabled = models.BooleanField(default=True, verbose_name=_('تشغيل المقرأة الصيفية'))
    morning_enabled = models.BooleanField(default=False, verbose_name=_('تشغيل المقرأة الصباحية'))
    page_size = models.PositiveSmallIntegerField(default=20, validators=[MinValueValidator(1), MaxValueValidator(200)], verbose_name=_('عدد الصفوف في الصفحة'))
    name = models.CharField(max_length=200, default='مقرأة القرآن الكريم', verbose_name=_('اسم المقرأة'))
    logo = models.ImageField(upload_to='settings/', blank=True, null=True, verbose_name=_('الشعار'))
    address = models.CharField(max_length=300, blank=True, verbose_name=_('العنوان'))
    phone = models.CharField(max_length=20, blank=True, verbose_name=_('الهاتف'))
    email = models.EmailField(blank=True, verbose_name=_('البريد الإلكتروني'))
    description = models.TextField(blank=True, verbose_name=_('نبذة عن المقرأة'))

    allow_registration = models.BooleanField(default=True, verbose_name=_('السماح بالتسجيل'))
    auto_assign_halls = models.BooleanField(default=True, verbose_name=_('التسكين التلقائي'))
    max_age_limit = models.PositiveIntegerField(default=15, verbose_name=_('الحد الأقصى للسن'))
    min_age_limit = models.PositiveIntegerField(default=3, verbose_name=_('الحد الأدنى للسن'))
    min_age_months = models.PositiveIntegerField(
        default=42,
        choices=[(m, l) for m, l in [(30,_('سنتان ونصف')),(36,_('3 سنوات')),(42,_('3 سنوات ونصف')),(48,_('4 سنوات')),(54,_('4 سنوات ونصف')),(60,_('5 سنوات')),(66,_('5 سنوات ونصف')),(72,_('6 سنوات'))]],
        verbose_name=_('الحد الأدنى للسن عند التسجيل'),
    )
    age_reference_date = models.DateField(
        null=True, blank=True,
        verbose_name=_('تاريخ احتساب السن'),
        help_text=_('مثلاً بداية التسجيل (1 يوليو). يُحسب عمر الطفل في هذا التاريخ. اتركه فارغاً لاحتسابه بتاريخ اليوم')
    )
    classification_last_juz = models.PositiveIntegerField(
        default=23,
        verbose_name=_('التصنيف بالأجزاء حتى جزء'),
        help_text=_('من أتمّ حفظ هذا الجزء (من جزء عمّ نزولاً) يُسكَّن في قاعة «مستوى أعلى»')
    )

    attendance_start_time = models.TimeField(default='08:00', verbose_name=_('وقت بداية الحضور'))
    late_threshold_minutes = models.PositiveIntegerField(default=15, verbose_name=_('دقائق التأخير'))

    # رفع الصور والصوت مباشرة من المتصفح إلى Cloudinary (مجاني) — لا يُستهلك شيء من مساحة الموقع
    media_cloud_name    = models.CharField(max_length=80, blank=True, verbose_name='Cloudinary — Cloud name')
    media_upload_preset = models.CharField(max_length=80, blank=True, verbose_name='Cloudinary — Upload preset (Unsigned)')

    facebook = models.URLField(blank=True, verbose_name=_('فيسبوك'))
    whatsapp = models.CharField(max_length=20, blank=True, verbose_name=_('واتساب'))

    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_('آخر تعديل بواسطة')
    )

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
        from students.age_policy import clear_cache
        clear_cache()

    @classmethod
    def get_settings(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = _('إعدادات الموقع')
        verbose_name_plural = _('إعدادات الموقع')


class RolePermission(models.Model):
    RESOURCES = [('students', _('الطلاب')), ('halls', _('القاعات والجداول')),
                 ('attendance', _('الحضور والانصراف')), ('evaluations', _('المتابعات والتقييمات')),
                 ('certificates', _('الشهادات'))]
    ACTIONS = [('view', _('عرض')), ('add', _('إضافة')), ('change', _('تعديل وتنفيذ')),
               ('delete', _('حذف'))]
    SUPPORTED_ACTIONS = {
        'students': {'view', 'add', 'change', 'delete'},
        'halls': {'view', 'add', 'change', 'delete'},
        'attendance': {'view', 'change'},
        'evaluations': {'view', 'add', 'change'},
        'certificates': {'view', 'add', 'change', 'delete'},
    }
    role = models.CharField(max_length=30, choices=User.ROLES)
    resource = models.CharField(max_length=30, choices=RESOURCES)
    action = models.CharField(max_length=10, choices=ACTIONS)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['role', 'resource', 'action'], name='unique_role_permission')]
        verbose_name = _('صلاحية إضافية للدور')
        verbose_name_plural = _('صلاحيات الأدوار الإضافية')


class GeneralSupervisorHallAssignment(models.Model):
    supervisor = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='hall_assignments',
        limit_choices_to={'role': User.ROLE_GENERAL_SUPERVISOR},
        verbose_name=_('المشرف العام')
    )
    hall = models.ForeignKey(
        'halls.Hall',
        on_delete=models.CASCADE,
        related_name='general_supervisor_assignments',
        verbose_name=_('القاعة')
    )
    assigned_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.supervisor.get_full_name()} → {self.hall.name}"

    class Meta:
        verbose_name = _('إسناد قاعة لمشرف عام')
        verbose_name_plural = _('إسنادات القاعات للمشرفين العامين')
        unique_together = ['supervisor', 'hall']

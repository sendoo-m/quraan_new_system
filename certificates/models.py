from morning.scope import ProgramRecord
import secrets
from io import BytesIO

from django.core.files.base import ContentFile
from django.db import models

from accounts.models import User
from students.models import Student
from .defaults import FONTS, FRAMES, default_layout
from django.utils.translation import gettext_lazy as _


def shrink_image(field, max_px=1800):
    """تصغير الصورة المرفوعة قبل حفظها (للحفاظ على مساحة الموقع): PNG للشفاف، JPEG لغيره."""
    if not field or not hasattr(field, 'file') or getattr(field, '_committed', True):
        return
    from PIL import Image
    try:
        img = Image.open(field.file)
        img.load()
    except Exception:
        return
    img.thumbnail((max_px, max_px))
    buf = BytesIO()
    base = field.name.rsplit('/', 1)[-1].rsplit('.', 1)[0][:40] or 'img'
    if img.mode in ('RGBA', 'LA', 'P'):
        img.save(buf, 'PNG', optimize=True)
        name = base + '.png'
    else:
        img.convert('RGB').save(buf, 'JPEG', quality=85, optimize=True)
        name = base + '.jpg'
    field.save(name, ContentFile(buf.getvalue()), save=False)


class CertificateWording(models.Model):
    title       = models.CharField(max_length=100, verbose_name=_('اسم الصيغة'))
    before_name = models.TextField(verbose_name=_('النص قبل اسم الطالب'))
    after_name  = models.TextField(verbose_name=_('النص بعد اسم الطالب'))
    is_builtin  = models.BooleanField(default=False)
    created_by  = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ['-is_builtin', 'pk']
        verbose_name = _('صيغة شهادة')
        verbose_name_plural = _('صيغ الشهادات')

    def __str__(self):
        return self.title


class CertificateTemplate(ProgramRecord):
    ORIENTATIONS = [('portrait', _('عمودي (طولي)')), ('landscape', _('أفقي (عرضي)'))]

    name        = models.CharField(max_length=120, verbose_name=_('اسم التصميم'))
    orientation = models.CharField(max_length=10, choices=ORIENTATIONS, default='landscape', verbose_name=_('الاتجاه'))
    theme       = models.CharField(max_length=20, blank=True)

    bg_color     = models.CharField(max_length=9, default='#fffaf0', verbose_name=_('لون الخلفية'))
    accent_color = models.CharField(max_length=9, default='#b8902a', verbose_name=_('لون الإطار والزخارف'))
    text_color   = models.CharField(max_length=9, default='#3b2f16', verbose_name=_('لون النص'))
    name_color   = models.CharField(max_length=9, default='#0b5d4b', verbose_name=_('لون اسم الطالب'))
    frame        = models.CharField(max_length=12, choices=FRAMES, default='islamic', verbose_name=_('الإطار'))
    font_title   = models.CharField(max_length=40, choices=FONTS, default='Aref Ruqaa', verbose_name=_('خط العنوان والاسم'))
    font_body    = models.CharField(max_length=40, choices=FONTS, default='Amiri', verbose_name=_('خط النص'))

    background_image   = models.ImageField(upload_to='certificates/', blank=True, verbose_name=_('صورة الخلفية'))
    background_opacity = models.PositiveSmallIntegerField(default=100, verbose_name=_('شفافية صورة الخلفية %'))
    use_background     = models.BooleanField(default=False, verbose_name=_('استخدام صورة خلفية'))
    logo1 = models.ImageField(upload_to='certificates/', blank=True, verbose_name=_('شعار المقرأة'))
    logo2 = models.ImageField(upload_to='certificates/', blank=True, verbose_name=_('الشعار الثاني'))

    top_text   = models.CharField(max_length=200, default='بسم الله الرحمن الرحيم', blank=True, verbose_name=_('النص العلوي'))
    title_text = models.CharField(max_length=100, default='شهادة تقدير', verbose_name=_('عنوان الشهادة'))
    wording    = models.ForeignKey(CertificateWording, on_delete=models.SET_NULL, null=True, blank=True, verbose_name=_('الصيغة'))
    before_name = models.TextField(blank=True, verbose_name=_('النص قبل الاسم'))
    after_name  = models.TextField(blank=True, verbose_name=_('النص بعد الاسم'))
    date_prefix = models.CharField(max_length=60, default='تحريراً في', blank=True)

    # التوقيعات: [{"title": "مدير المقرأة", "name": "…"}] — صور التوقيع في الحقول sig_image_n
    signatures  = models.JSONField(default=list, blank=True)
    sig_image_1 = models.ImageField(upload_to='certificates/', blank=True)
    sig_image_2 = models.ImageField(upload_to='certificates/', blank=True)
    sig_image_3 = models.ImageField(upload_to='certificates/', blank=True)
    sig_image_4 = models.ImageField(upload_to='certificates/', blank=True)

    # لمن هذا النموذج؟ — يُستخدم في التوزيع التلقائي عند وجود أكثر من نموذج
    TARGETS = [('', _('الجميع')), ('m', _('الطلاب (أولاد)')), ('f', _('الطالبات (بنات)'))]
    target_gender = models.CharField(max_length=1, choices=TARGETS, blank=True, default='', verbose_name=_('النوع'))
    min_age = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name=_('من سن'))
    max_age = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name=_('إلى سن'))

    layout       = models.JSONField(default=default_layout, blank=True)
    is_published = models.BooleanField(default=False, verbose_name=_('ظاهرة لأولياء الأمور'))
    created_by   = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        base_manager_name = "all_objects"
        default_manager_name = "objects"
        ordering = ['-updated_at']
        verbose_name = _('تصميم شهادة')
        verbose_name_plural = _('تصاميم الشهادات')

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        shrink_image(self.background_image, 2600)
        for f in (self.logo1, self.logo2):
            shrink_image(f, 700)
        for f in (self.sig_image_1, self.sig_image_2, self.sig_image_3, self.sig_image_4):
            shrink_image(f, 700)
        super().save(*args, **kwargs)

    # ── قواعد التوزيع ──
    def has_rules(self):
        return bool(self.target_gender or self.min_age is not None or self.max_age is not None)

    def rules_text(self):
        who = {'m': 'الطلاب', 'f': 'الطالبات'}.get(self.target_gender, 'الجميع')
        if self.min_age is not None and self.max_age is not None:
            age = f'من {self.min_age} إلى {self.max_age} سنة'
        elif self.min_age is not None:
            age = f'من {self.min_age} سنة فأكبر'
        elif self.max_age is not None:
            age = f'حتى {self.max_age} سنة'
        else:
            age = 'كل الأعمار'
        return f'{who} · {age}'

    def matches(self, gender, age):
        if self.target_gender and gender and gender != self.target_gender:
            return False
        if self.min_age is not None and age < self.min_age:
            return False
        if self.max_age is not None and age > self.max_age:
            return False
        return True

    def specificity(self):
        """الأدق يفوز: نموذج للبنات 5-8 سنوات أدق من نموذج للجميع"""
        span = (self.max_age if self.max_age is not None else 99) - (self.min_age or 0)
        return (1000 if self.target_gender else 0) + (200 - span)

    @property
    def current_layout(self):
        base = default_layout()[self.orientation]
        saved = (self.layout or {}).get(self.orientation, {})
        for k, v in saved.items():
            if k in base and isinstance(v, dict):
                base[k].update(v)
        return base

    def sig_images(self):
        return [self.sig_image_1, self.sig_image_2, self.sig_image_3, self.sig_image_4]

    def signature_list(self):
        """التوقيعات مع صورها، بحد أقصى 4"""
        out = []
        for i, s in enumerate((self.signatures or [])[:4]):
            img = self.sig_images()[i]
            out.append({'key': f'sig{i + 1}', 'title': s.get('title', ''), 'name': s.get('name', ''),
                        'image': img.url if img else ''})
        return out


_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # بلا حروف ملتبسة (O/0، I/1)


def _code():
    return ''.join(secrets.choice(_ALPHABET) for _ in range(8))


class IssuedCertificate(ProgramRecord):
    GENDERS = [('m', _('طالب')), ('f', _('طالبة'))]

    template = models.ForeignKey(CertificateTemplate, on_delete=models.CASCADE, related_name='issued')
    student  = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='certificates')
    student_name      = models.CharField(max_length=150)
    gender            = models.CharField(max_length=1, choices=GENDERS, default='m')
    memorization_text = models.CharField(max_length=300)
    hall_name         = models.CharField(max_length=150, blank=True)
    serial            = models.PositiveIntegerField(default=0)
    code              = models.CharField(max_length=12, unique=True, default=_code)
    issued_on         = models.DateField(auto_now_add=True)
    issued_by         = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        base_manager_name = "all_objects"
        default_manager_name = "objects"
        unique_together = [('template', 'student')]
        ordering = ['student_name']
        verbose_name = _('شهادة صادرة')
        verbose_name_plural = _('الشهادات الصادرة')

    def __str__(self):
        return f'{self.student_name} — {self.template.name}'

    def save(self, *args, **kwargs):
        if not self.serial:
            last = IssuedCertificate.all_objects.aggregate(m=models.Max('serial'))['m'] or 0
            self.serial = last + 1
        super().save(*args, **kwargs)

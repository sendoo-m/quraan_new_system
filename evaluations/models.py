from morning.scope import ProgramRecord
from django.db import models
from django.utils import timezone
import uuid
from django.core.files.storage import FileSystemStorage
from django.conf import settings
from .validators import media_url
from django.core.validators import MinValueValidator, MaxValueValidator
from accounts.models import User
from students.models import Student
from halls.models import Hall
from django.utils.translation import gettext_lazy as _


class DailyFollowUp(ProgramRecord):
    """
    المتابعة اليومية — يكتبها مشرف القاعة
    تظهر لأولياء الأمور
    """
    hall        = models.ForeignKey(
                      Hall,
                      on_delete=models.CASCADE,
                      related_name='daily_followups',
                      verbose_name=_('القاعة')
                  )
    date        = models.DateField(default=timezone.now, verbose_name=_('التاريخ'))
    homework    = models.TextField(verbose_name=_('الواجب المطلوب'))
    memorization_task = models.TextField(
                            blank=True,
                            verbose_name=_('المطلوب حفظه')
                        )
    extra_notes = models.TextField(blank=True, verbose_name=_('ملاحظات إضافية'))
    created_by  = models.ForeignKey(
                      User,
                      on_delete=models.SET_NULL,
                      null=True,
                      related_name='followups_created',
                      limit_choices_to={'role__in': ['hall_supervisor', 'general_supervisor', 'general_manager']},
                      verbose_name=_('كتبه')
                  )
    created_at  = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"متابعة {self.hall.name} | {self.date}"

    class Meta:
        base_manager_name = "all_objects"
        default_manager_name = "objects"
        verbose_name        = _('متابعة يومية')
        verbose_name_plural = _('المتابعات اليومية')
        ordering            = ['-date']
        unique_together     = ['hall', 'date']


def audio_storage():
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT)


class AudioUpload(ProgramRecord):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='audio_uploads')
    file = models.FileField(storage=audio_storage, upload_to='audio/%Y/%m/')
    content_type = models.CharField(max_length=80)
    created_at = models.DateTimeField(auto_now_add=True)


class FollowUpMedia(models.Model):
    """
    وسائط المتابعة: روابط خارجية، أو تسجيلات صوتية محمية من AudioUpload.
    """
    KIND_YOUTUBE    = 'youtube'
    KIND_IMAGE      = 'image'
    KIND_AUDIO      = 'audio'
    KIND_RECITATION = 'recitation'
    KIND_CHOICES = [
        (KIND_YOUTUBE, _('فيديو يوتيوب')),
        (KIND_IMAGE, _('صورة')),
        (KIND_AUDIO, _('مقطع صوتي')),
        (KIND_RECITATION, _('تلاوة للحفظ')),
    ]

    followup = models.ForeignKey(DailyFollowUp, on_delete=models.CASCADE, related_name='media', verbose_name=_('المتابعة'))
    kind     = models.CharField(max_length=12, choices=KIND_CHOICES, verbose_name=_('النوع'))
    url      = models.CharField(max_length=500, blank=True, validators=[media_url], verbose_name=_('الرابط'))
    title    = models.CharField(max_length=150, blank=True, verbose_name=_('العنوان'))
    # للتلاوة: رقم السورة والآيات والقارئ
    surah_number = models.PositiveSmallIntegerField(null=True, blank=True)
    ayah_from    = models.PositiveSmallIntegerField(null=True, blank=True)
    ayah_to      = models.PositiveSmallIntegerField(null=True, blank=True)
    reciter      = models.CharField(max_length=60, blank=True)
    order        = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['order', 'pk']
        verbose_name = _('وسيط متابعة')
        verbose_name_plural = _('وسائط المتابعات')

    # —— للعرض ——
    @property
    def youtube_id(self):
        from .media import youtube_id
        return youtube_id(self.url)

    @property
    def drive_id(self):
        from .media import drive_id
        return drive_id(self.url)

    @property
    def image_src(self):
        did = self.drive_id
        return f'https://drive.google.com/thumbnail?id={did}&sz=w1600' if did else self.url

    @property
    def reciter_label(self):
        from .media import RECITERS
        return dict((k, v[0]) for k, v in RECITERS.items()).get(self.reciter, self.reciter)

    @property
    def surah_name(self):
        from quran.models import Surah
        s = Surah.objects.filter(number=self.surah_number).first()
        return s.name_arabic if s else ''


class StudentEvaluation(ProgramRecord):
    hall_snapshot = models.ForeignKey(Hall, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    academic_year = models.ForeignKey('morning.AcademicYear', on_delete=models.PROTECT, null=True, blank=True)
    """
    تقييم الطالب — يكتبه المعلم
    يظهر لولي الأمر
    """
    RATING_EXCELLENT = 'excellent'
    RATING_GOOD      = 'good'
    RATING_AVERAGE   = 'average'
    RATING_WEAK      = 'weak'

    RATING_CHOICES = [
        (RATING_EXCELLENT, _('⭐ ممتاز')),
        (RATING_GOOD,      _('✅ جيد')),
        (RATING_AVERAGE,   _('➖ متوسط')),
        (RATING_WEAK,      _('⚠️ يحتاج متابعة')),
    ]

    student             = models.ForeignKey(
                              Student,
                              on_delete=models.CASCADE,
                              related_name='evaluations',
                              verbose_name=_('الطالب')
                          )
    date                = models.DateField(default=timezone.now, verbose_name=_('التاريخ'))

    # تقييم الحفظ
    memorization_rating = models.CharField(
                              max_length=15,
                              choices=RATING_CHOICES,
                              verbose_name=_('تقييم الحفظ')
                          )
    memorization_notes  = models.TextField(blank=True, verbose_name=_('ملاحظات الحفظ'))

    # السلوك والالتزام
    behavior_rating     = models.CharField(
                              max_length=15,
                              choices=RATING_CHOICES,
                              verbose_name=_('تقييم السلوك')
                          )
    commitment_rating   = models.CharField(
                              max_length=15,
                              choices=RATING_CHOICES,
                              verbose_name=_('تقييم الالتزام')
                          )
    behavior_notes      = models.TextField(blank=True, verbose_name=_('ملاحظات السلوك'))

    # تمييز الطالب
    is_distinguished    = models.BooleanField(default=False, verbose_name=_('متميز'))
    needs_attention     = models.BooleanField(default=False, verbose_name=_('يحتاج متابعة'))
    general_notes       = models.TextField(blank=True, verbose_name=_('ملاحظات عامة لولي الأمر'))

    teacher             = models.ForeignKey(
                              User,
                              on_delete=models.SET_NULL,
                              null=True,
                              related_name='evaluations_given',
                              limit_choices_to={'role__in': ['teacher', 'general_supervisor', 'general_manager']},
                              verbose_name=_('المعلم')
                          )
    created_at          = models.DateTimeField(auto_now_add=True)
    updated_at          = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"تقييم {self.student.get_full_name()} | {self.date}"

    class Meta:
        base_manager_name = "all_objects"
        default_manager_name = "objects"
        verbose_name        = _('تقييم طالب')
        verbose_name_plural = _('تقييمات الطلاب')
        ordering            = ['-date']
        unique_together     = ['student', 'program', 'date']

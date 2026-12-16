from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator
from accounts.models import User
from students.models import Student
from halls.models import Hall


class DailyFollowUp(models.Model):
    """
    المتابعة اليومية — يكتبها مشرف القاعة
    تظهر لأولياء الأمور
    """
    hall        = models.ForeignKey(
                      Hall,
                      on_delete=models.CASCADE,
                      related_name='daily_followups',
                      verbose_name='القاعة'
                  )
    date        = models.DateField(default=timezone.now, verbose_name='التاريخ')
    homework    = models.TextField(verbose_name='الواجب المطلوب')
    memorization_task = models.TextField(
                            blank=True,
                            verbose_name='المطلوب حفظه'
                        )
    extra_notes = models.TextField(blank=True, verbose_name='ملاحظات إضافية')
    created_by  = models.ForeignKey(
                      User,
                      on_delete=models.SET_NULL,
                      null=True,
                      related_name='followups_created',
                      limit_choices_to={'role__in': ['hall_supervisor', 'general_supervisor', 'general_manager']},
                      verbose_name='كتبه'
                  )
    created_at  = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"متابعة {self.hall.name} | {self.date}"

    class Meta:
        verbose_name        = 'متابعة يومية'
        verbose_name_plural = 'المتابعات اليومية'
        ordering            = ['-date']
        unique_together     = ['hall', 'date']


class FollowUpMedia(models.Model):
    """
    وسائط المتابعة اليومية — لا يُرفع أي ملف على سيرفر الموقع:
    الفيديو على يوتيوب، والصور/الصوت على Cloudinary أو Google Drive، والتلاوات من خوادم القرآن العامة.
    نحفظ الرابط فقط.
    """
    KIND_YOUTUBE    = 'youtube'
    KIND_IMAGE      = 'image'
    KIND_AUDIO      = 'audio'
    KIND_RECITATION = 'recitation'
    KIND_CHOICES = [
        (KIND_YOUTUBE, 'فيديو يوتيوب'),
        (KIND_IMAGE, 'صورة'),
        (KIND_AUDIO, 'مقطع صوتي'),
        (KIND_RECITATION, 'تلاوة للحفظ'),
    ]

    followup = models.ForeignKey(DailyFollowUp, on_delete=models.CASCADE, related_name='media', verbose_name='المتابعة')
    kind     = models.CharField(max_length=12, choices=KIND_CHOICES, verbose_name='النوع')
    url      = models.URLField(max_length=500, blank=True, verbose_name='الرابط')
    title    = models.CharField(max_length=150, blank=True, verbose_name='العنوان')
    # للتلاوة: رقم السورة والآيات والقارئ
    surah_number = models.PositiveSmallIntegerField(null=True, blank=True)
    ayah_from    = models.PositiveSmallIntegerField(null=True, blank=True)
    ayah_to      = models.PositiveSmallIntegerField(null=True, blank=True)
    reciter      = models.CharField(max_length=60, blank=True)
    order        = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['order', 'pk']
        verbose_name = 'وسيط متابعة'
        verbose_name_plural = 'وسائط المتابعات'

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


class StudentEvaluation(models.Model):
    """
    تقييم الطالب — يكتبه المعلم
    يظهر لولي الأمر
    """
    RATING_EXCELLENT = 'excellent'
    RATING_GOOD      = 'good'
    RATING_AVERAGE   = 'average'
    RATING_WEAK      = 'weak'

    RATING_CHOICES = [
        (RATING_EXCELLENT, '⭐ ممتاز'),
        (RATING_GOOD,      '✅ جيد'),
        (RATING_AVERAGE,   '➖ متوسط'),
        (RATING_WEAK,      '⚠️ يحتاج متابعة'),
    ]

    student             = models.ForeignKey(
                              Student,
                              on_delete=models.CASCADE,
                              related_name='evaluations',
                              verbose_name='الطالب'
                          )
    date                = models.DateField(default=timezone.now, verbose_name='التاريخ')

    # تقييم الحفظ
    memorization_rating = models.CharField(
                              max_length=15,
                              choices=RATING_CHOICES,
                              verbose_name='تقييم الحفظ'
                          )
    memorization_notes  = models.TextField(blank=True, verbose_name='ملاحظات الحفظ')

    # السلوك والالتزام
    behavior_rating     = models.CharField(
                              max_length=15,
                              choices=RATING_CHOICES,
                              verbose_name='تقييم السلوك'
                          )
    commitment_rating   = models.CharField(
                              max_length=15,
                              choices=RATING_CHOICES,
                              verbose_name='تقييم الالتزام'
                          )
    behavior_notes      = models.TextField(blank=True, verbose_name='ملاحظات السلوك')

    # تمييز الطالب
    is_distinguished    = models.BooleanField(default=False, verbose_name='متميز')
    needs_attention     = models.BooleanField(default=False, verbose_name='يحتاج متابعة')
    general_notes       = models.TextField(blank=True, verbose_name='ملاحظات عامة لولي الأمر')

    teacher             = models.ForeignKey(
                              User,
                              on_delete=models.SET_NULL,
                              null=True,
                              related_name='evaluations_given',
                              limit_choices_to={'role__in': ['teacher', 'general_supervisor', 'general_manager']},
                              verbose_name='المعلم'
                          )
    created_at          = models.DateTimeField(auto_now_add=True)
    updated_at          = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"تقييم {self.student.get_full_name()} | {self.date}"

    class Meta:
        verbose_name        = 'تقييم طالب'
        verbose_name_plural = 'تقييمات الطلاب'
        ordering            = ['-date']
        unique_together     = ['student', 'date']

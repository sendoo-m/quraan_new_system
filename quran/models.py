from django.db import models
from django.utils.translation import gettext_lazy as _


class Surah(models.Model):
    number = models.PositiveIntegerField(unique=True, verbose_name=_('رقم السورة'))
    name_arabic = models.CharField(max_length=50, verbose_name=_('اسم السورة'))
    name_english = models.CharField(max_length=50, verbose_name=_('الاسم بالإنجليزي'))
    juz = models.PositiveIntegerField(verbose_name=_('الجزء'))
    total_verses = models.PositiveIntegerField(verbose_name=_('عدد الآيات'))

    def __str__(self):
        return f"{self.number}. {self.name_arabic}"

    class Meta:
        ordering = ['number']
        verbose_name = _('سورة')
        verbose_name_plural = _('سور القرآن الكريم')

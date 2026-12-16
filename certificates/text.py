"""
نصوص الشهادة: تعبئة رموز الصيغة، صياغة مقدار الحفظ، تخمين المذكر/المؤنث، والتاريخ الهجري.
"""
import re
from datetime import date

JUZ_NAMES = {30: 'عمّ', 29: 'تبارك', 28: 'قد سمع', 27: 'الذاريات', 26: 'الأحقاف', 25: 'الشورى',
             24: 'فصلت', 23: 'الزمر'}

_PAIR = re.compile(r'\{([^{}|]*)\|([^{}|]*)\}')

# أسماء مؤنثة شائعة لا تنتهي بتاء/ألف — للاقتراح فقط، والمشرف يعدّل عند الإصدار
_FEMALE = {'مريم', 'زينب', 'ريم', 'سجود', 'شهد', 'جود', 'رغد', 'غرام', 'إيمان', 'ايمان', 'نور', 'هند', 'سعاد',
           'وعد', 'عهد', 'رهف', 'لين', 'تسنيم', 'ملك', 'جنى', 'منى', 'هدى', 'سلمى', 'ليلى', 'نهى', 'ضحى', 'ندى',
           'روان', 'جنات', 'آيات', 'ايات', 'بسمات', 'نسمات', 'حنين', 'يقين', 'نوران', 'ياسمين', 'ريتاج', 'تالين',
           'جوري', 'لمار', 'ميار', 'ديما', 'رزان', 'جيهان', 'مرام', 'وئام', 'سلسبيل', 'رحاب', 'هيام', 'أسيل', 'اسيل',
           'خلود', 'سماح', 'ابتهال', 'إسراء', 'اسراء', 'آلاء', 'الاء', 'دعاء', 'رحمة', 'فرح', 'أمل', 'امل', 'بتول',
           'تقى', 'رقية', 'سدرة', 'عائشة', 'خديجة', 'فاطمة', 'حفصة', 'صفية', 'سمية', 'أسماء', 'اسماء', 'هاجر', 'كوثر',
           'شيماء', 'ميرنا', 'نادين', 'مايا', 'هنا', 'حلا', 'لجين', 'أروى', 'اروى', 'ملاك', 'إسلام'}
_MALE_ENDINGS_EXCEPTIONS = {'حمزة', 'طلحة', 'عبيدة', 'أسامة', 'اسامة', 'معاوية', 'عروة', 'قتادة', 'ثعلبة', 'عكرمة',
                            'مصطفى', 'مرتضى', 'يحيى', 'موسى', 'عيسى', 'مجتبى', 'زكريا', 'علاء', 'بهاء', 'ضياء',
                            'وفاء', 'صفاء', 'رجاء', 'إسلام', 'اسلام', 'نور', 'أنس', 'انس'}


def guess_gender(first_name):
    """'f' أو 'm' — تخمين مبدئي من الاسم الأول"""
    n = (first_name or '').strip().split(' ')[0]
    if n in _FEMALE and n not in ('إسلام', 'نور'):
        return 'f'
    if n in _MALE_ENDINGS_EXCEPTIONS:
        return 'm'
    if n.endswith(('ة', 'اء', 'ى')):
        return 'f'
    return 'm'


def hijri_year(d=None):
    """السنة الهجرية (حساب تقريبي جدولي — دقيق للسنة)"""
    d = d or date.today()
    jd = d.toordinal() + 1721424.5
    jd = int(jd + 0.5)
    l = jd - 1948440 + 10632
    n = (l - 1) // 10631
    l = l - 10631 * n + 354
    j = ((10985 - l) // 5316) * ((50 * l) // 17719) + (l // 5670) * ((43 * l) // 15238)
    l = l - ((30 - j) // 15) * ((17719 * j) // 50) - (j // 16) * ((15238 * j) // 43) + 29
    m = (24 * l) // 709
    return 30 * n + j - 30


AR_DIGITS = str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩')
MONTHS = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر']


def count_ar(n, one, two, few, many):
    """تمييز العدد بالعربية: 1 سورة، سورتان، 3-10 سور، 11+ سورة"""
    if n == 1:
        return one
    if n == 2:
        return two
    if 3 <= n % 100 <= 10:
        return f'{n} {few}'
    return f'{n} {many}'


def arabic_date(d):
    return f'{d.day} {MONTHS[d.month - 1]} {d.year}'.translate(AR_DIGITS)


def memorization_text(student):
    """
    صياغة مقدار الحفظ من السور المحفوظة، مثل:
    «جزء عمّ» / «جزأي عمّ وتبارك» / «5 أجزاء (من جزء عمّ إلى جزء الشورى)» / «القرآن الكريم كاملاً»
    """
    from quran.models import Surah
    memorized = set(student.memorized_surahs.values_list('pk', flat=True))
    if not memorized:
        return 'ما تيسّر من القرآن الكريم'
    if len(memorized) >= Surah.objects.count():
        return 'القرآن الكريم كاملاً'
    done = student.get_completed_juz_count()
    complete_juz = sorted(set(Surah.objects.filter(pk__in=memorized).values_list('juz', flat=True)), reverse=True)[:done]
    rest = Surah.objects.filter(pk__in=memorized).exclude(juz__in=complete_juz).order_by('-number')
    name = lambda j: f'جزء {JUZ_NAMES[j]}' if j in JUZ_NAMES else f'الجزء {j}'
    if done == 0:
        part = ''
    elif done == 1:
        part = name(complete_juz[0])
    elif done == 2:
        part = f'جزأي {JUZ_NAMES.get(complete_juz[0], complete_juz[0])} و{JUZ_NAMES.get(complete_juz[1], complete_juz[1])}'
    else:
        unit = 'أجزاء' if done <= 10 else 'جزءاً'
        part = f'{done} {unit} (من {name(complete_juz[0])} إلى {name(complete_juz[-1])})'
    extra = list(rest.values_list('name_arabic', flat=True))
    if not extra:
        return part
    if len(extra) <= 3:
        names = 'سورة ' + ' و'.join(extra) if len(extra) == 1 else 'سور ' + '، '.join(extra[:-1]) + ' و' + extra[-1]
    else:
        n = count_ar(len(extra), 'سورة', 'سورتين', 'سور', 'سورة')
        names = f'{n} أخرى' if part else f'{n} من القرآن الكريم'
    return f'{part} و{names}' if part else names


def fill(text, data, gender='m'):
    """تعبئة الصيغة: {مذكر|مؤنث} ثم الرموز المسماة"""
    if not text:
        return ''
    out = _PAIR.sub(lambda m: m.group(2) if gender == 'f' else m.group(1), text)
    for key, val in data.items():
        out = out.replace('{' + key + '}', val or '')
    return out


def cert_data(cert):
    """القيم المتاحة للرموز لشهادة صادرة (أو لمعاينة)"""
    from accounts.models import SiteSettings
    d = cert.issued_on or date.today()
    return {
        'الاسم': cert.student_name,
        'الحفظ': cert.memorization_text,
        'القاعة': cert.hall_name or 'المقرأة',
        'المقرأة': SiteSettings.get_settings().name,
        'التاريخ': arabic_date(d),
        'العام': str(d.year).translate(AR_DIGITS),
        'العام_الهجري': str(hijri_year(d)).translate(AR_DIGITS),
    }

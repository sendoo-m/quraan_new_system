"""
سياسة السن عند التسجيل — مصدر واحد للحساب في النماذج والتسكين والعرض.

- السن يُحسب في «تاريخ احتساب السن» من الإعدادات (مثلاً بداية التسجيل 1 يوليو)،
  وإن لم يُحدَّد فبتاريخ اليوم.
- الحد الأدنى بالأشهر (افتراضياً 42 شهراً = 3 سنوات ونصف).
"""
import time
from datetime import date

_cache = {'at': 0.0, 'value': None}


def _settings():
    from accounts.models import SiteSettings
    now = time.monotonic()
    if _cache['value'] is None or now - _cache['at'] > 30:
        _cache['value'] = SiteSettings.get_settings()
        _cache['at'] = now
    return _cache['value']


def clear_cache():
    _cache['value'] = None


def reference_date():
    s = _settings()
    return s.age_reference_date or date.today()


def age_in_months(dob, at=None):
    at = at or reference_date()
    months = (at.year - dob.year) * 12 + (at.month - dob.month)
    if at.day < dob.day:
        months -= 1
    return months


def age_in_years(dob, at=None):
    return age_in_months(dob, at) // 12


def describe_months(months):
    y, m = divmod(max(months, 0), 12)
    years = {0: '', 1: 'سنة', 2: 'سنتان'}.get(y, f'{y} سنوات' if 3 <= y <= 10 else f'{y} سنة')
    mon = {0: '', 1: 'شهر', 2: 'شهران'}.get(m, f'{m} أشهر' if 3 <= m <= 10 else f'{m} شهراً')
    if m == 6 and y:
        return f'{years} ونصف'
    return ' و'.join(p for p in (years, mon) if p) or 'أقل من شهر'


def check_registration_age(dob):
    """يرجع رسالة خطأ أو None."""
    s = _settings()
    today = date.today()
    if dob > today:
        return 'تاريخ الميلاد لا يمكن أن يكون في المستقبل'
    if dob.year < today.year - 40:
        return 'تاريخ الميلاد غير منطقي — راجع السنة'
    ref = reference_date()
    months = age_in_months(dob, ref)
    when = 'اليوم' if ref == today else f'في {ref.strftime("%d/%m/%Y")} (بداية التسجيل)'
    if months < s.min_age_months:
        return (f'عمر الطفل {when} سيكون {describe_months(months)} — '
                f'الحد الأدنى للقبول {describe_months(s.min_age_months)}')
    if months // 12 > s.max_age_limit:
        return (f'عمر الطالب {when} {describe_months(months)} — '
                f'الحد الأقصى للقبول {s.max_age_limit} سنة')
    return None

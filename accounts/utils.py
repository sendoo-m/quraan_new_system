import re

# تحويل الأرقام العربية/الفارسية إلى إنجليزية — أولياء الأمور يكتبون غالباً من كيبورد عربي
_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')


def normalize_digits(value):
    return (value or '').translate(_DIGITS)


import re as _re

_AR_DIACRITICS = _re.compile('[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]')


def normalize_ar_name(value):
    """
    توحيد الاسم العربي للمقارنة فقط (لا يُحفظ): يزيل التشكيل والتطويل والمسافات،
    ويوحّد أ/إ/آ → ا، ة → ه، ى → ي. فيصبح «عبدالله» = «عبد الله» و«أحمد» = «احمد».
    """
    s = _AR_DIACRITICS.sub('', value or '')
    s = (s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ٱ', 'ا')
          .replace('ة', 'ه').replace('ى', 'ي').replace('ؤ', 'و').replace('ئ', 'ي'))
    return _re.sub(r'\s+', '', s).lower()


def normalize_phone(value):
    """يحوّل الأرقام العربية ويزيل المسافات والشرطات: '٠١٠ ١٢٣-٤٥٦٧٨' → '01012345678'"""
    value = normalize_digits(value).strip()
    plus = value.startswith('+')
    value = re.sub(r'\D', '', value)
    return ('+' + value) if plus and value else value


PHONE_RE = re.compile(r'^\+?\d{8,15}$')


def is_valid_phone(value):
    return bool(PHONE_RE.match(value or ''))

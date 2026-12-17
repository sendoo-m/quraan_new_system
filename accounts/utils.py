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


# ── الاسم الكامل: تقسيمه وإزالة تكرار الاسم الأول ───────────────────────────
_NAME_PREFIXES = {'عبد', 'ابو', 'abd', 'abdel', 'abdul', 'abu', 'abo'}


def split_full_name(full):
    """«أدهم عمرو محمد طوسون» → ('أدهم', 'عمرو محمد طوسون'). «عبد الله محمد …» يبقى «عبد الله» اسماً أول."""
    words = (full or '').split()
    if not words:
        return '', ''
    n = 2 if len(words) > 2 and normalize_ar_name(words[0]) in _NAME_PREFIXES else 1
    return ' '.join(words[:n]), ' '.join(words[n:])


def strip_repeated_first_name(first, last):
    """
    لو باقي الاسم يبدأ بالاسم الأول نفسه (خطأ التسجيل القديم: «أدهم» + «أدهم عمرو محمد طوسون»)
    يرجّع باقي الاسم بدون التكرار؛ وإلا يرجّعه كما هو. المقارنة تتجاهل الهمزات والمسافات وحالة الحروف.
    """
    words = (last or '').split()
    key = normalize_ar_name(first)
    if not key:
        return ' '.join(words)
    for k in range(1, min(3, len(words) - 1) + 1):
        if normalize_ar_name(' '.join(words[:k])) == key:
            return ' '.join(words[k:])
    return ' '.join(words)

import re

# تحويل الأرقام العربية/الفارسية إلى إنجليزية — أولياء الأمور يكتبون غالباً من كيبورد عربي
_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')


def normalize_digits(value):
    return (value or '').translate(_DIGITS)


def normalize_phone(value):
    """يحوّل الأرقام العربية ويزيل المسافات والشرطات: '٠١٠ ١٢٣-٤٥٦٧٨' → '01012345678'"""
    value = normalize_digits(value).strip()
    plus = value.startswith('+')
    value = re.sub(r'\D', '', value)
    return ('+' + value) if plus and value else value


PHONE_RE = re.compile(r'^\+?\d{8,15}$')


def is_valid_phone(value):
    return bool(PHONE_RE.match(value or ''))

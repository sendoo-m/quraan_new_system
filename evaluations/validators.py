import re
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator


def media_url(value):
    if re.fullmatch(r'/evaluations/audio/[0-9a-fA-F-]{36}/', value or ''):
        return
    try:
        URLValidator(schemes=['https'])(value)
    except ValidationError:
        raise ValidationError('استخدم رابط HTTPS أو ملفاً صوتياً مرفوعاً من الموقع.')

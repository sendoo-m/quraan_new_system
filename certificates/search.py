"""Shared matching for certificate search and morning recipient lists."""
import re

from accounts.utils import normalize_ar_name, normalize_phone


def phone_key(value):
    digits = normalize_phone(value or '').lstrip('+')
    if digits.startswith('00'):
        digits = digits[2:]
    # Accept the local Egyptian mobile and its +20 / 0020 representations.
    if len(digits) == 12 and digits.startswith('20'):
        digits = '0' + digits[2:]
    return digits


def name_words(query):
    # Punctuation, Arabic diacritics and spacing must not change the match.
    tokens = re.sub(r'[^\w\u064B-\u065F\u0670]+', ' ', query).split()
    return [normalize_ar_name(''.join(c for c in token if c.isalpha())) for token in tokens
            if any(c.isalpha() for c in token)]


def matches_name(query, *names):
    words = name_words(query)
    return bool(words) and any(all(word in normalize_ar_name(name) for word in words) for name in names)


def matches_phone(query, student):
    key = phone_key(query)
    return bool(key) and any(phone_key(value) == key for value in (
        student.parent.phone, student.parent.username, student.mobile, student.emergency_phone))

from django import template

register = template.Library()


@register.filter
def get_item(d, key):
    try:
        return d.get(key, '')
    except AttributeError:
        return ''


@register.filter
def ar_count(n, forms):
    """{{ n|ar_count:"شهادة,شهادتان,شهادات" }} → «شهادة» / «شهادتان» / «5 شهادات» / «20 شهادة»"""
    from certificates.text import count_ar
    one, two, few = (forms.split(',') + ['', '', ''])[:3]
    try:
        n = int(n)
    except (TypeError, ValueError):
        return n
    if n == 0:
        return f'0 {one}'
    return count_ar(n, one, two, few, one)

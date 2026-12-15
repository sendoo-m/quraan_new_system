from django import template

register = template.Library()


@register.filter
def selected_ids(bound_field):
    """القيم المختارة في حقل متعدد الاختيار كنصوص — لتعليم الـ checkboxes"""
    value = bound_field.value() or []
    if not isinstance(value, (list, tuple, set)):
        value = [value]
    return {str(getattr(v, 'pk', v)) for v in value}

"""Shared helpers for a cleaner Django admin (English UI)."""
from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

# Colors per status / role value
TONES = {
    # students
    'active': 'green', 'pending': 'amber', 'inactive': 'gray', 'rejected': 'red', 'withdrawn': 'gray',
    # attendance
    'present': 'green', 'absent': 'red', 'late': 'amber', 'excused': 'blue',
    # ratings
    'excellent': 'green', 'good': 'blue', 'average': 'amber', 'weak': 'red',
    # roles
    'general_manager': 'purple', 'general_supervisor': 'blue', 'hall_supervisor': 'teal',
    'teacher': 'green', 'parent': 'gray',
    # gender
    'm': 'blue', 'f': 'pink',
}


def badge(value, label=None, tone=None):
    if value in (None, ''):
        return '—'
    return format_html('<span class="qa-badge qa-{}">{}</span>', tone or TONES.get(value, 'gray'), label or value)


def choice_badge(obj, field):
    return badge(getattr(obj, field), getattr(obj, f'get_{field}_display')())


def admin_link(obj, text=None):
    if obj is None:
        return '—'
    url = reverse(f'admin:{obj._meta.app_label}_{obj._meta.model_name}_change', args=[obj.pk])
    return format_html('<a href="{}" dir="auto">{}</a>', url, text or str(obj))


def changelist_link(model, text, **filters):
    url = reverse(f'admin:{model._meta.app_label}_{model._meta.model_name}_changelist')
    if filters:
        url += '?' + '&'.join(f'{k}={v}' for k, v in filters.items())
    return format_html('<a href="{}">{}</a>', url, text)


def capacity_bar(count, capacity):
    capacity = capacity or 0
    pct = min(100, round(count * 100 / capacity)) if capacity else 0
    tone = 'red' if pct >= 100 else 'amber' if pct >= 85 else 'green'
    return format_html(
        '<div class="qa-cap" title="{}%"><div class="qa-cap-bar qa-bg-{}" style="width:{}%"></div></div>'
        '<small>{} / {}</small>', pct, tone, pct, count, capacity)


def yes_no(value, yes='Yes', no='No'):
    return badge('y' if value else 'n', yes if value else no, 'green' if value else 'gray')


class BaseAdmin(admin.ModelAdmin):
    list_per_page = 50
    save_on_top = True
    empty_value_display = '—'

    def get_changelist_instance(self, request):
        from copy import copy
        from .pagination import page_size
        local_admin = copy(self)
        local_admin.list_per_page = page_size()
        return super(BaseAdmin, local_admin).get_changelist_instance(request)

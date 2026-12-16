from django.contrib import admin, messages
from django.db.models import Count
from django.urls import reverse
from django.utils.html import format_html

from core.admin_ui import BaseAdmin, admin_link, badge, yes_no
from .models import CertificateTemplate, CertificateWording, IssuedCertificate


@admin.register(CertificateWording)
class CertificateWordingAdmin(BaseAdmin):
    list_display = ('title', 'builtin', 'short_before', 'created_by')
    list_filter = ('is_builtin',)
    search_fields = ('title', 'before_name', 'after_name')

    @admin.display(description='Built-in', ordering='is_builtin')
    def builtin(self, obj):
        return yes_no(obj.is_builtin, 'Built-in', 'Custom')

    @admin.display(description='Text before name')
    def short_before(self, obj):
        return (obj.before_name or '')[:70]


@admin.register(CertificateTemplate)
class CertificateTemplateAdmin(BaseAdmin):
    list_display = ('name', 'title_text', 'orientation', 'audience', 'issued_count', 'published', 'updated_at', 'designer')
    list_filter = ('is_published', 'orientation', 'target_gender')
    search_fields = ('name', 'title_text')
    readonly_fields = ('created_by', 'created_at', 'updated_at', 'designer')
    actions = ('publish', 'unpublish')
    fieldsets = (
        (None, {'fields': ('name', 'designer', ('orientation', 'is_published'))}),
        ('Audience (automatic distribution)', {'fields': ('target_gender', ('min_age', 'max_age'))}),
        ('Texts', {'fields': ('top_text', 'title_text', 'wording', 'before_name', 'after_name', 'date_prefix')}),
        ('Look', {'classes': ('collapse',), 'fields': ('theme', 'frame', ('bg_color', 'accent_color', 'text_color', 'name_color'),
                                                       ('font_title', 'font_body'), 'use_background', 'background_image',
                                                       'background_opacity', 'logo1', 'logo2')}),
        ('Signatures & layout (edit in the designer)', {'classes': ('collapse',),
                                                       'fields': ('signatures', 'sig_image_1', 'sig_image_2',
                                                                  'sig_image_3', 'sig_image_4', 'layout')}),
        ('Tracking', {'classes': ('collapse',), 'fields': ('created_by', 'created_at', 'updated_at')}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(n_issued=Count('issued'))

    @admin.display(description='Audience')
    def audience(self, obj):
        return badge('active', 'Auto · ' + obj.rules_text(), 'teal') if obj.has_rules() else badge('x', 'Everyone · manual', 'gray')

    @admin.display(description='Issued', ordering='n_issued')
    def issued_count(self, obj):
        url = reverse('admin:certificates_issuedcertificate_changelist') + f'?template__id__exact={obj.pk}'
        return format_html('<a href="{}">{}</a>', url, obj.n_issued)

    @admin.display(description='Visible to parents', ordering='is_published')
    def published(self, obj):
        return yes_no(obj.is_published, 'Visible', 'Hidden')

    @admin.display(description='Designer')
    def designer(self, obj):
        if not obj or not obj.pk:
            return '—'
        return format_html('<a class="button" href="{}" target="_blank">Open visual designer ↗</a>',
                           reverse('certificates:design', args=[obj.pk]))

    @admin.action(description='Show to parents')
    def publish(self, request, qs):
        self.message_user(request, f'{qs.update(is_published=True)} design(s) visible to parents.', messages.SUCCESS)

    @admin.action(description='Hide from parents')
    def unpublish(self, request, qs):
        self.message_user(request, f'{qs.update(is_published=False)} design(s) hidden.', messages.SUCCESS)


@admin.register(IssuedCertificate)
class IssuedCertificateAdmin(BaseAdmin):
    list_display = ('serial', 'code', 'student_name', 'template', 'hall_name', 'issued_on', 'view')
    list_filter = ('template', 'gender', 'issued_on')
    search_fields = ('student_name', 'code', 'hall_name', 'student__parent__phone')
    date_hierarchy = 'issued_on'
    ordering = ('-serial',)
    list_select_related = ('template', 'student')
    autocomplete_fields = ('student',)
    readonly_fields = ('serial', 'code', 'issued_on', 'issued_by', 'view')

    @admin.display(description='Certificate')
    def view(self, obj):
        if not obj or not obj.pk:
            return '—'
        return format_html('<a href="{}" target="_blank">View / print ↗</a>', reverse('certificates:view', args=[obj.pk]))

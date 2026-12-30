from django.contrib import admin
from django.utils.html import format_html

from core.admin_ui import BaseAdmin, admin_link, badge, choice_badge, yes_no
from .models import DailyFollowUp, FollowUpMedia, StudentEvaluation


class MediaInline(admin.TabularInline):
    model = FollowUpMedia
    extra = 0
    fields = ('order', 'kind', 'title', 'url', 'surah_number', 'ayah_from', 'ayah_to', 'reciter')


@admin.register(DailyFollowUp)
class DailyFollowUpAdmin(BaseAdmin):
    list_display = ('date', 'hall', 'short_task', 'short_homework', 'media_count', 'created_by')
    list_filter = ('date', 'hall')
    search_fields = ('hall__name', 'homework', 'memorization_task', 'extra_notes')
    date_hierarchy = 'date'
    ordering = ('-date',)
    list_select_related = ('hall', 'created_by')
    autocomplete_fields = ('hall',)
    readonly_fields = ('created_at', 'created_by')
    inlines = (MediaInline,)
    fieldsets = (
        (None, {'fields': (('hall', 'date'), 'memorization_task', 'homework', 'extra_notes')}),
        ('Tracking', {'classes': ('collapse',), 'fields': ('created_by', 'created_at')}),
    )

    def get_queryset(self, request):
        from django.db.models import Count
        return super().get_queryset(request).annotate(n_media=Count('media'))

    @admin.display(description='Memorization')
    def short_task(self, obj):
        return (obj.memorization_task or '—')[:60]

    @admin.display(description='Homework')
    def short_homework(self, obj):
        return (obj.homework or '—')[:60]

    @admin.display(description='Media', ordering='n_media')
    def media_count(self, obj):
        return obj.n_media or '—'

    def save_model(self, request, obj, form, change):
        if not obj.created_by_id:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(FollowUpMedia)
class FollowUpMediaAdmin(BaseAdmin):
    list_display = ('followup', 'kind', 'title', 'open_link')
    list_filter = ('kind',)
    search_fields = ('title', 'url', 'followup__hall__name')
    list_select_related = ('followup', 'followup__hall')

    def get_queryset(self, request):
        from morning.scope import current_program
        return super().get_queryset(request).filter(followup__program_id=current_program())

    @admin.display(description='Link')
    def open_link(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener">Open ↗</a>', obj.url) if obj.url else '—'


@admin.register(StudentEvaluation)
class StudentEvaluationAdmin(BaseAdmin):
    list_display = ('date', 'student_link', 'hall', 'memorization', 'behavior', 'commitment',
                    'distinguished', 'attention', 'teacher')
    list_filter = ('date', 'memorization_rating', 'behavior_rating', 'commitment_rating',
                   'is_distinguished', 'needs_attention', 'student__hall')
    search_fields = ('student__first_name', 'student__last_name', 'teacher__username')
    date_hierarchy = 'date'
    ordering = ('-date',)
    list_select_related = ('student', 'student__hall', 'teacher')
    autocomplete_fields = ('student', 'teacher')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        (None, {'fields': (('student', 'date'), 'teacher')}),
        ('Ratings', {'fields': (('memorization_rating', 'behavior_rating', 'commitment_rating'),
                                ('is_distinguished', 'needs_attention'))}),
        ('Notes', {'fields': ('memorization_notes', 'behavior_notes', 'general_notes')}),
        ('Tracking', {'classes': ('collapse',), 'fields': ('created_at', 'updated_at')}),
    )

    @admin.display(description='Student', ordering='student__first_name')
    def student_link(self, obj):
        return admin_link(obj.student, obj.student.get_full_name())

    @admin.display(description='Hall', ordering='student__hall__name')
    def hall(self, obj):
        return obj.student.hall or '—'

    @admin.display(description='Memorization', ordering='memorization_rating')
    def memorization(self, obj):
        return choice_badge(obj, 'memorization_rating')

    @admin.display(description='Behavior', ordering='behavior_rating')
    def behavior(self, obj):
        return choice_badge(obj, 'behavior_rating')

    @admin.display(description='Commitment', ordering='commitment_rating')
    def commitment(self, obj):
        return choice_badge(obj, 'commitment_rating')

    @admin.display(description='★', ordering='is_distinguished')
    def distinguished(self, obj):
        return badge('excellent', '★ Distinguished') if obj.is_distinguished else '—'

    @admin.display(description='Attention', ordering='needs_attention')
    def attention(self, obj):
        return badge('weak', 'Needs attention') if obj.needs_attention else '—'

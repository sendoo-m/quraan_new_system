from django.utils.safestring import mark_safe
from django.utils.html import format_html, format_html_join
from django.contrib import admin, messages
from django.db.models import Count, Q
from import_export.admin import ImportExportModelAdmin

from core.admin_ui import BaseAdmin, admin_link, capacity_bar, changelist_link, choice_badge, yes_no
from students.models import Student
from .models import Hall, HallSchedule, ScheduleTemplate, ScheduleTemplateEntry, Subject
from .resources import HallResource, ScheduleTemplateResource, SubjectResource


class HallStudentsInline(admin.TabularInline):
    model = Student
    fk_name = 'hall'
    fields = ('student_link', 'date_of_birth', 'parent', 'status')
    readonly_fields = fields
    extra = 0
    can_delete = False
    verbose_name = 'Student'
    verbose_name_plural = 'Students in this hall'

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('parent').order_by('first_name')

    @admin.display(description='Student')
    def student_link(self, obj):
        return admin_link(obj, obj.get_full_name())

    def has_add_permission(self, request, obj=None):
        return False


class HallScheduleInline(admin.TabularInline):
    model = HallSchedule
    extra = 0
    fields = ('day', 'subject', 'start_time', 'end_time')
    verbose_name_plural = 'Custom sessions (used only when no schedule template is set)'


@admin.register(Hall)
class HallAdmin(ImportExportModelAdmin, BaseAdmin):
    resource_class = HallResource
    list_display = ('hall_name', 'age_group_name', 'staff', 'capacity',
                    'juz_info', 'advanced', 'schedule_template', 'is_active')
    list_filter = ('is_active', 'is_advanced', 'age_group', 'schedule_template', 'teacher', 'supervisor',
                   'general_supervisor')
    list_editable = ('is_active',)
    search_fields = ('name', 'location', 'teacher__username', 'teacher__first_name', 'supervisor__username')
    autocomplete_fields = ('teacher', 'supervisor', 'general_supervisor', 'age_group', 'schedule_template')
    list_select_related = ('age_group', 'teacher', 'supervisor', 'general_supervisor', 'schedule_template')
    readonly_fields = ('created_at',)
    inlines = (HallStudentsInline, HallScheduleInline)
    actions = ('activate', 'deactivate', 'mark_advanced', 'unmark_advanced', 'apply_default_template')
    fieldsets = (
        ('Hall', {'fields': ('name', 'location', ('max_students', 'is_active'))}),
        ('Who joins', {'fields': ('age_group', ('current_juz', 'required_completed_juz_count'), 'is_advanced')}),
        ('Staff', {'fields': ('teacher', 'supervisor', 'general_supervisor')}),
        ('Schedule', {'fields': ('schedule_template', 'created_at')}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            n_active=Count('students', filter=Q(students__status='active'), distinct=True))

    @admin.display(description='Hall', ordering='name')
    def hall_name(self, obj):
        return format_html('<span dir="auto" style="display:inline-block;min-width:11em">{}</span>', obj.name)

    @admin.display(description='Age group', ordering='age_group__name')
    def age_group_name(self, obj):
        if not obj.age_group:
            return '—'
        g = obj.age_group
        return format_html('<span dir="auto">{}</span><br><small class="qa-muted">{}–{} yrs</small>',
                           g.name, g.min_age, g.max_age)

    @admin.display(description='Staff')
    def staff(self, obj):
        rows = [(lbl, u.get_full_name() or u.username) for lbl, u in
                (('Teacher', obj.teacher), ('Supervisor', obj.supervisor), ('Gen. sup.', obj.general_supervisor)) if u]
        if not rows:
            return '—'
        return format_html_join(mark_safe('<br>'), '<span style="white-space:nowrap"><small class="qa-muted">{}:</small> <span dir="auto">{}</span></span>', rows)

    @admin.display(description='Students', ordering='n_active')
    def capacity(self, obj):
        return capacity_bar(obj.n_active, obj.max_students)

    @admin.display(description='Juz', ordering='current_juz')
    def juz_info(self, obj):
        return format_html('<span style="white-space:nowrap">Juz {} · {} done</span>',
                           obj.current_juz, obj.required_completed_juz_count)

    @admin.display(description='Advanced', ordering='is_advanced')
    def advanced(self, obj):
        return yes_no(obj.is_advanced, 'Advanced', '—')

    @admin.action(description='Activate selected halls')
    def activate(self, request, qs):
        self.message_user(request, f'{qs.update(is_active=True)} hall(s) activated.', messages.SUCCESS)

    @admin.action(description='Deactivate selected halls')
    def deactivate(self, request, qs):
        self.message_user(request, f'{qs.update(is_active=False)} hall(s) deactivated.', messages.SUCCESS)

    @admin.action(description='Mark as advanced hall')
    def mark_advanced(self, request, qs):
        self.message_user(request, f'{qs.update(is_advanced=True)} hall(s) marked advanced.', messages.SUCCESS)

    @admin.action(description='Unmark advanced')
    def unmark_advanced(self, request, qs):
        self.message_user(request, f'{qs.update(is_advanced=False)} hall(s) updated.', messages.SUCCESS)

    @admin.action(description='Apply the default schedule template')
    def apply_default_template(self, request, qs):
        t = ScheduleTemplate.objects.filter(is_default=True).first()
        if not t:
            self.message_user(request, 'No default schedule template is set.', messages.ERROR)
            return
        self.message_user(request, f'"{t.name}" applied to {qs.update(schedule_template=t)} hall(s).', messages.SUCCESS)


@admin.register(Subject)
class SubjectAdmin(ImportExportModelAdmin, BaseAdmin):
    resource_class = SubjectResource
    list_display = ('name', 'description', 'is_active')
    list_editable = ('is_active',)
    list_filter = ('is_active',)
    search_fields = ('name',)


@admin.register(HallSchedule)
class HallScheduleAdmin(BaseAdmin):
    list_display = ('hall', 'day', 'subject', 'start_time', 'end_time')
    list_filter = ('day', 'subject', 'hall')
    search_fields = ('hall__name', 'subject__name')
    autocomplete_fields = ('hall', 'subject')
    list_select_related = ('hall', 'subject')


class TemplateEntryInline(admin.TabularInline):
    model = ScheduleTemplateEntry
    extra = 1
    fields = ('day', 'subject', 'start_time', 'end_time')
    ordering = ('day', 'start_time')


@admin.register(ScheduleTemplate)
class ScheduleTemplateAdmin(ImportExportModelAdmin, BaseAdmin):
    resource_class = ScheduleTemplateResource
    list_display = ('name', 'default_badge', 'halls', 'sessions', 'is_active', 'created_at')
    list_filter = ('is_active', 'is_default')
    search_fields = ('name',)
    inlines = (TemplateEntryInline,)
    actions = ('make_default',)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(n_halls=Count('halls', distinct=True),
                                                      n_entries=Count('entries', distinct=True))

    @admin.display(description='Default', ordering='is_default')
    def default_badge(self, obj):
        return yes_no(obj.is_default, 'Default', '—')

    @admin.display(description='Halls', ordering='n_halls')
    def halls(self, obj):
        return changelist_link(Hall, obj.n_halls, schedule_template__id__exact=obj.pk) if obj.n_halls else 0

    @admin.display(description='Sessions', ordering='n_entries')
    def sessions(self, obj):
        return obj.n_entries

    @admin.action(description='Make this the default template')
    def make_default(self, request, qs):
        t = qs.first()
        if t:
            t.is_default = True
            t.save()
            self.message_user(request, f'"{t.name}" is now the default template.', messages.SUCCESS)


@admin.register(ScheduleTemplateEntry)
class ScheduleTemplateEntryAdmin(BaseAdmin):
    list_display = ('template', 'day', 'subject', 'start_time', 'end_time')
    list_filter = ('template', 'day', 'subject')
    search_fields = ('template__name', 'subject__name')
    list_select_related = ('template', 'subject')

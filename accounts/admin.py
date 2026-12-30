from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.db.models import Count, Q
from django.utils.html import format_html

from core.admin_ui import BaseAdmin, admin_link, badge, changelist_link, choice_badge
from students.models import Student
from .models import GeneralSupervisorHallAssignment, SiteSettings, User


class ChildrenInline(admin.TabularInline):
    model = Student
    fk_name = 'parent'
    fields = ('student_link', 'date_of_birth', 'hall', 'status')
    readonly_fields = ('student_link', 'date_of_birth', 'hall', 'status')
    extra = 0
    can_delete = False
    show_change_link = False
    verbose_name = 'Child'
    verbose_name_plural = 'Children'

    @admin.display(description='Student')
    def student_link(self, obj):
        return admin_link(obj, obj.get_full_name())

    def has_add_permission(self, request, obj=None):
        return False


class RoleFilter(admin.SimpleListFilter):
    title = 'role'
    parameter_name = 'role'

    def lookups(self, request, model_admin):
        return [(k, str(v)) for k, v in User.ROLES] + [('staff', 'All staff (not parents)')]

    def queryset(self, request, qs):
        if self.value() == 'staff':
            return qs.exclude(role=User.ROLE_PARENT)
        if self.value():
            return qs.filter(role=self.value())
        return qs


@admin.register(User)
class CustomUserAdmin(BaseAdmin, UserAdmin):
    list_display = ('username', 'full_name', 'role_badge', 'phone', 'children_count', 'is_active', 'last_login')
    list_display_links = ('username', 'full_name')
    list_filter = (RoleFilter, 'is_active', 'is_staff', 'is_superuser', 'date_joined')
    search_fields = ('username', 'first_name', 'last_name', 'phone', 'email')
    ordering = ('role', 'username')
    list_per_page = 50
    save_on_top = True
    actions = ('activate_users', 'deactivate_users', 'reset_password_to_phone')

    fieldsets = (
        ('Account', {'fields': ('username', 'password')}),
        ('Personal info', {'fields': ('first_name', 'last_name', 'phone', 'email', 'profile_picture')}),
        ('Role in the academy', {'fields': ('role',)}),
        ('System permissions', {
            'classes': ('collapse',),
            'fields': ('can_manage_users', 'can_manage_halls', 'can_manage_students',
                       'can_manage_attendance', 'can_manage_evaluations', 'can_manage_settings'),
        }),
        ('Admin access', {
            'classes': ('collapse',),
            'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions'),
        }),
        ('Important dates', {'classes': ('collapse',), 'fields': ('last_login', 'date_joined')}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('username', 'first_name', 'last_name', 'role', 'phone', 'password1', 'password2'),
        }),
    )

    def get_queryset(self, request):
        from morning.scope import current_program
        return super().get_queryset(request).annotate(n_children=Count('children', filter=Q(children__program_id=current_program()), distinct=True))

    def get_inlines(self, request, obj):
        return [ChildrenInline] if obj and obj.role == User.ROLE_PARENT else []

    @admin.display(description='Name', ordering='first_name')
    def full_name(self, obj):
        return obj.get_full_name() or '—'

    @admin.display(description='Role', ordering='role')
    def role_badge(self, obj):
        return choice_badge(obj, 'role')

    @admin.display(description='Children', ordering='n_children')
    def children_count(self, obj):
        if obj.role != User.ROLE_PARENT:
            return '—'
        return changelist_link(Student, obj.n_children, parent__id__exact=obj.pk) if obj.n_children else 0

    @admin.action(description='Activate selected users')
    def activate_users(self, request, qs):
        self.message_user(request, f'{qs.update(is_active=True)} user(s) activated.', messages.SUCCESS)

    @admin.action(description='Deactivate selected users')
    def deactivate_users(self, request, qs):
        n = qs.exclude(pk=request.user.pk).update(is_active=False)
        self.message_user(request, f'{n} user(s) deactivated.', messages.SUCCESS)

    @admin.action(description='Reset password to the phone number')
    def reset_password_to_phone(self, request, qs):
        done = skipped = 0
        for u in qs:
            if u.phone and not u.is_superuser:
                u.set_password(u.phone)
                u.save(update_fields=['password'])
                done += 1
            else:
                skipped += 1
        self.message_user(request, f'Password reset for {done} user(s); skipped {skipped} (no phone or superuser).',
                          messages.SUCCESS if done else messages.WARNING)


@admin.register(SiteSettings)
class SiteSettingsAdmin(BaseAdmin):
    list_display = ('name', 'phone', 'allow_registration', 'auto_assign_halls', 'updated_at')
    readonly_fields = ('updated_at', 'updated_by', 'logo_preview')
    fieldsets = (
        ('Academy', {'fields': ('name', 'logo', 'logo_preview', 'address', 'phone', 'email', 'description', 'page_size')}),
        ('Programs', {'fields': ('summer_enabled', 'morning_enabled')}),
        ('Registration', {'fields': ('allow_registration', 'auto_assign_halls', 'min_age_months', 'age_reference_date',
                                     'min_age_limit', 'max_age_limit', 'classification_last_juz')}),
        ('Attendance', {'fields': ('attendance_start_time', 'late_threshold_minutes')}),
        ('Media (Cloudinary)', {'classes': ('collapse',), 'fields': ('media_cloud_name', 'media_upload_preset')}),
        ('Social', {'fields': ('facebook', 'whatsapp')}),
        ('Tracking', {'classes': ('collapse',), 'fields': ('updated_at', 'updated_by')}),
    )

    @admin.display(description='Logo preview')
    def logo_preview(self, obj):
        if obj and obj.logo:
            return format_html('<img src="{}" style="height:64px;border-radius:12px">', obj.logo.url)
        return '—'

    def save_model(self, request, obj, form, change):
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def has_add_permission(self, request):
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(GeneralSupervisorHallAssignment)
class GeneralSupervisorHallAssignmentAdmin(BaseAdmin):
    list_display = ('supervisor', 'hall', 'assigned_at')
    list_filter = ('supervisor', 'hall')
    search_fields = ('supervisor__username', 'supervisor__first_name', 'hall__name')
    autocomplete_fields = ('supervisor', 'hall')
    list_select_related = ('supervisor', 'hall')

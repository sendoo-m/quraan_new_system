from django.contrib import admin, messages

from core.admin_ui import BaseAdmin, admin_link, choice_badge
from .models import StaffAttendance, StudentAttendance


@admin.register(StudentAttendance)
class StudentAttendanceAdmin(BaseAdmin):
    list_display = ('date', 'student_link', 'hall', 'status_badge', 'arrival_time', 'departure_time', 'recorded_by')
    list_filter = ('status', 'date', 'hall')
    search_fields = ('student__first_name', 'student__last_name', 'student__parent__username', 'hall__name')
    date_hierarchy = 'date'
    ordering = ('-date', 'hall__name')
    list_select_related = ('student', 'hall', 'recorded_by')
    autocomplete_fields = ('student', 'hall')
    readonly_fields = ('created_at', 'recorded_by')
    actions = ('mark_present', 'mark_absent', 'mark_excused')

    @admin.display(description='Student', ordering='student__first_name')
    def student_link(self, obj):
        return admin_link(obj.student, obj.student.get_full_name())

    @admin.display(description='Status', ordering='status')
    def status_badge(self, obj):
        return choice_badge(obj, 'status')

    def save_model(self, request, obj, form, change):
        if not obj.recorded_by_id:
            obj.recorded_by = request.user
        super().save_model(request, obj, form, change)

    def _set(self, request, qs, status, label):
        self.message_user(request, f'{qs.update(status=status)} record(s) set to {label}.', messages.SUCCESS)

    @admin.action(description='Mark as present')
    def mark_present(self, request, qs):
        self._set(request, qs, 'present', 'present')

    @admin.action(description='Mark as absent')
    def mark_absent(self, request, qs):
        self._set(request, qs, 'absent', 'absent')

    @admin.action(description='Mark as excused')
    def mark_excused(self, request, qs):
        self._set(request, qs, 'excused', 'excused')


@admin.register(StaffAttendance)
class StaffAttendanceAdmin(BaseAdmin):
    list_display = ('date', 'staff', 'role', 'status_badge', 'check_in', 'check_out', 'recorded_by')
    list_filter = ('status', 'date', 'staff__role')
    search_fields = ('staff__first_name', 'staff__last_name', 'staff__username')
    date_hierarchy = 'date'
    ordering = ('-date',)
    list_select_related = ('staff', 'recorded_by')
    autocomplete_fields = ('staff',)
    readonly_fields = ('created_at', 'recorded_by')

    @admin.display(description='Role', ordering='staff__role')
    def role(self, obj):
        return obj.staff.get_role_display()

    @admin.display(description='Status', ordering='status')
    def status_badge(self, obj):
        return choice_badge(obj, 'status')

    def save_model(self, request, obj, form, change):
        if not obj.recorded_by_id:
            obj.recorded_by = request.user
        super().save_model(request, obj, form, change)

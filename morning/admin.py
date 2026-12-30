from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils.html import format_html
from core.admin_ui import BaseAdmin
from .forms import ProgramForm
from .models import (AcademicYear, EducationStage, GradeLevel, MorningCurriculum,
    MorningHallProfile, MorningStudentProfile, MonthlyAward, MonthlyCertificateBatch,
    MonthlyExclusion, MorningTeacherAttendance, PlacementLog, Program, ProgramEnrollment,
    PromotionLog, TrackChangeLog, TRACKS, MorningStudent, MorningHall)
from .services import change_track, manager_only


class DirectorAdmin(BaseAdmin):
    def has_module_permission(self, request):
        return request.user.is_general_manager

    def has_view_permission(self, request, obj=None):
        return request.user.is_general_manager

    has_add_permission = has_change_permission = has_delete_permission = has_view_permission


class HistoryAdmin(DirectorAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Program)
class ProgramAdmin(DirectorAdmin):
    form = ProgramForm
    list_display = ('code', 'name', 'starts_at', 'ends_at', 'late_minutes')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        # Summer continues to use its existing SiteSettings and three-day schedule.
        return tuple(ProgramForm.Meta.fields) if obj and obj.code == 'summer' else ()


@admin.register(EducationStage)
class StageAdmin(DirectorAdmin):
    list_display = ('name', 'order')


@admin.register(GradeLevel)
class GradeAdmin(DirectorAdmin):
    list_display = ('name', 'stage', 'next_grade', 'is_final', 'order')
    list_filter = ('stage', 'is_final')


@admin.register(AcademicYear)
class YearAdmin(DirectorAdmin):
    list_display = ('name', 'starts_on', 'ends_on', 'is_current', 'semester')


@admin.register(MorningCurriculum)
class CurriculumAdmin(DirectorAdmin):
    list_display = ('grade', 'academic_year', 'semester')
    list_filter = ('academic_year', 'semester', 'grade__stage')
    filter_horizontal = ('surahs',)


@admin.register(MorningStudentProfile)
class StudentProfileAdmin(HistoryAdmin):
    list_display = ('student', 'grade', 'academic_year', 'track', 'graduated_at', 'change_track_link')
    list_filter = ('academic_year', 'grade__stage', 'track')
    search_fields = ('student__first_name', 'student__last_name', 'student__parent__phone')

    @admin.display(description='تغيير المسار')
    def change_track_link(self, obj):
        if obj.student.program_id != 'morning' or obj.graduated_at:
            return '—'
        return format_html('<a href="{}">تغيير المسار وإعادة التسكين</a>', reverse('admin:morning_track_change', args=[obj.pk]))

    def get_urls(self):
        return [path('<int:pk>/track/', self.admin_site.admin_view(self.track_change), name='morning_track_change')] + super().get_urls()

    def track_change(self, request, pk):
        manager_only(request.user)
        profile = get_object_or_404(MorningStudentProfile.objects.select_related('student'), pk=pk)
        class TrackForm(forms.Form):
            track = forms.ChoiceField(label='المسار الجديد', choices=TRACKS)
            reason = forms.CharField(label='سبب النقل', widget=forms.Textarea)
        form = TrackForm(request.POST or None, initial={'track': profile.track})
        if request.method == 'POST' and form.is_valid():
            try:
                change_track(request.user, profile.student, form.cleaned_data['track'], form.cleaned_data['reason'])
                self.message_user(request, 'تم تغيير المسار وإعادة التسكين وحفظ سجل النقل.', messages.SUCCESS)
                return redirect('admin:morning_morningstudentprofile_changelist')
            except ValidationError as error:
                form.add_error(None, error)
        return render(request, 'morning/track_admin.html', {**self.admin_site.each_context(request), 'form': form, 'title': 'تغيير مسار ' + profile.student.get_full_name(), 'opts': self.model._meta})


@admin.register(MorningHallProfile)
class HallProfileAdmin(DirectorAdmin):
    list_display = ('hall', 'grade', 'academic_year', 'gender', 'track')
    list_filter = ('academic_year', 'grade__stage', 'gender', 'track')

    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        return ('hall', 'grade', 'academic_year', 'gender', 'track')


@admin.register(ProgramEnrollment)
class EnrollmentAdmin(HistoryAdmin):
    list_display = ('student', 'program', 'period', 'grade', 'hall', 'status', 'ended_at')
    list_filter = ('program', 'academic_year', 'grade__stage', 'status')
    search_fields = ('student__first_name', 'student__last_name', 'student__parent__phone')


@admin.register(TrackChangeLog)
class TrackLogAdmin(HistoryAdmin):
    list_display = ('student', 'old_track', 'new_track', 'old_hall', 'new_hall', 'actor', 'created_at')


@admin.register(PromotionLog)
class PromotionAdmin(HistoryAdmin):
    list_display = ('student', 'from_year', 'to_year', 'old_grade', 'new_grade', 'archived', 'created_at')
    list_filter = ('from_year', 'to_year', 'archived')


@admin.register(MorningTeacherAttendance)
class TeacherAttendanceAdmin(DirectorAdmin):
    list_display = ('teacher', 'date', 'check_in', 'check_out', 'recorded_by')
    list_filter = ('date', 'teacher')

    def save_model(self, request, obj, form, change):
        obj.recorded_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(MonthlyExclusion)
class ExclusionAdmin(DirectorAdmin):
    list_display = ('student', 'month', 'reason', 'decided_by')
    readonly_fields = ('decided_by', 'created_at')

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        from students.models import Student
        if 'student' in form.base_fields:
            form.base_fields['student'].queryset = Student.all_objects.filter(program_enrollments__program_id='morning').distinct()
        return form

    def save_model(self, request, obj, form, change):
        obj.decided_by = request.user
        super().save_model(request, obj, form, change)


admin.site.register(MonthlyCertificateBatch, HistoryAdmin)
admin.site.register(MonthlyAward, HistoryAdmin)
admin.site.register(PlacementLog, HistoryAdmin)


@admin.register(MorningStudent)
class MorningStudentAdmin(DirectorAdmin):
    list_display = ('get_full_name', 'parent', 'hall', 'status')
    list_filter = ('status', 'gender', 'hall', 'morning_profile__grade')
    search_fields = ('first_name', 'last_name', 'parent__phone')
    fields = ('first_name', 'last_name', 'date_of_birth', 'gender', 'mobile', 'emergency_phone',
              'parent', 'hall', 'status', 'notes', 'archived_at')
    readonly_fields = ('hall', 'archived_at')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        from .services import sync_enrollment
        sync_enrollment(obj)


class ProfileInline(admin.StackedInline):
    model = MorningHallProfile
    fields = ('academic_year', 'grade', 'gender', 'track')
    min_num = 1
    max_num = 1
    extra = 1
    can_delete = False

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.get_current_students_count():
            return self.fields
        return ()


@admin.register(MorningHall)
class MorningHallAdmin(DirectorAdmin):
    list_display = ('name', 'teacher', 'max_students', 'is_active')
    list_filter = ('is_active', 'teacher', 'morning_profile__academic_year', 'morning_profile__grade')
    search_fields = ('name', 'teacher__first_name')
    fields = ('name', 'location', 'teacher', 'max_students', 'is_active')
    inlines = (ProfileInline,)

    def has_delete_permission(self, request, obj=None):
        return False

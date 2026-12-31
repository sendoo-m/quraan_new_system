from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db import transaction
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
    def get_search_results(self, request, queryset, search_term):
        from accounts.utils import normalize_digits
        return super().get_search_results(request, queryset, normalize_digits(search_term))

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
    search_fields = ('name',)
    ordering = ('order', 'pk')


@admin.register(GradeLevel)
class GradeAdmin(DirectorAdmin):
    list_display = ('name', 'stage', 'next_grade', 'is_final', 'order')
    list_filter = ('stage', 'is_final')
    search_fields = ('name', 'stage__name')
    list_select_related = ('stage', 'next_grade')


@admin.register(AcademicYear)
class YearAdmin(DirectorAdmin):
    list_display = ('name', 'starts_on', 'ends_on', 'is_current', 'semester')
    list_filter = ('is_current', 'semester')
    search_fields = ('name',)
    actions = ('make_current',)

    @admin.action(description='اعتماد العام المحدد عاماً دراسياً حالياً')
    def make_current(self, request, queryset):
        from .services import write_gate
        if queryset.count() != 1:
            self.message_user(request, 'حدد عاماً دراسياً واحداً فقط.', messages.ERROR)
            return
        with transaction.atomic():
            write_gate()
            year = queryset.get()
            AcademicYear.objects.filter(is_current=True).exclude(pk=year.pk).update(is_current=False)
            AcademicYear.objects.filter(pk=year.pk).update(is_current=True)
        self.message_user(request, 'تم اعتماد العام الحالي؛ الترقية السنوية تتم بأمرها المستقل.', messages.SUCCESS)


@admin.register(MorningCurriculum)
class CurriculumAdmin(DirectorAdmin):
    list_display = ('grade', 'academic_year', 'semester')
    list_filter = ('academic_year', 'semester', 'grade__stage')
    filter_horizontal = ('surahs',)
    search_fields = ('grade__name', 'grade__stage__name', 'notes')
    list_select_related = ('grade__stage', 'academic_year')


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
class HallProfileAdmin(HistoryAdmin):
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

    def get_queryset(self, request):
        return super().get_queryset(request).filter(program_id='morning').select_related('student', 'program', 'grade', 'hall')


@admin.register(TrackChangeLog)
class TrackLogAdmin(HistoryAdmin):
    list_display = ('student', 'old_track', 'new_track', 'old_hall', 'new_hall', 'actor', 'created_at')


@admin.register(PromotionLog)
class PromotionAdmin(HistoryAdmin):
    list_display = ('student', 'from_year', 'to_year', 'old_grade', 'new_grade', 'archived', 'created_at')
    list_filter = ('from_year', 'to_year', 'archived')


@admin.register(MorningTeacherAttendance)
class TeacherAttendanceAdmin(DirectorAdmin):
    from .dashboard_forms import TeacherAttendanceForm as form
    list_display = ('teacher', 'date', 'status', 'late_minutes', 'check_in', 'check_out', 'recorded_by')
    list_filter = ('date', 'status', 'teacher')
    search_fields = ('teacher__first_name', 'teacher__last_name', 'teacher__phone')
    readonly_fields = ('recorded_by',)
    date_hierarchy = 'date'

    def save_model(self, request, obj, form, change):
        obj.recorded_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(MonthlyExclusion)
class ExclusionAdmin(DirectorAdmin):
    list_display = ('student', 'month', 'reason', 'decided_by')
    readonly_fields = ('decided_by', 'created_at')
    list_filter = ('month', 'student__morning_profile__grade__stage', 'student__morning_profile__grade')
    search_fields = ('student__first_name', 'student__last_name', 'student__mobile', 'student__parent__phone', 'reason')

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and not (obj and MonthlyCertificateBatch.objects.filter(month=obj.month).exists())

    def has_delete_permission(self, request, obj=None):
        return bool(obj and super().has_delete_permission(request, obj) and not MonthlyCertificateBatch.objects.filter(month=obj.month).exists())

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields + (('student', 'month') if obj else ())

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        from students.models import Student
        if 'student' in form.base_fields:
            form.base_fields['student'].queryset = Student.all_objects.filter(program_enrollments__program_id='morning').distinct()
        return form

    def save_model(self, request, obj, form, change):
        obj.decided_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(MonthlyCertificateBatch)
class MonthlyBatchAdmin(HistoryAdmin):
    list_display = ('month', 'template', 'created_by', 'created_at', 'print_batch')
    list_filter = ('month',)
    search_fields = ('template__name',)
    actions = ('publish', 'unpublish')

    @admin.display(description='عرض وطباعة')
    def print_batch(self, obj):
        return format_html('<a href="{}">جميع شهادات الشهر</a>', reverse('morning:batch_print', args=[obj.pk]))

    def visibility(self, request, queryset, published):
        from certificates.models import CertificateTemplate
        from django.db.models import Q
        from .services import write_gate
        with transaction.atomic():
            write_gate()
            CertificateTemplate.all_objects.filter(program_id='morning').filter(
                Q(monthlycertificatebatch__in=queryset) | Q(morning_monthly_design__batch__in=queryset)).update(is_published=published)
        self.message_user(request, 'تم تحديث ظهور شهادات الدفعات المحددة.', messages.SUCCESS)

    @admin.action(description='نشر شهادات الدفعات المحددة')
    def publish(self, request, queryset):
        self.visibility(request, queryset, True)

    @admin.action(description='إخفاء شهادات الدفعات المحددة')
    def unpublish(self, request, queryset):
        self.visibility(request, queryset, False)


@admin.register(MonthlyAward)
class MonthlyAwardAdmin(HistoryAdmin):
    list_display = ('student', 'batch', 'certificate')
    list_filter = ('batch__month', 'certificate__template__is_published')
    search_fields = ('student__first_name', 'student__last_name', 'student__parent__phone', 'certificate__code')
    list_select_related = ('student', 'batch', 'certificate')


@admin.register(PlacementLog)
class PlacementAdmin(HistoryAdmin):
    list_display = ('enrollment', 'hall', 'starts_on', 'ends_on')
    list_filter = ('hall', 'enrollment__academic_year')
    search_fields = ('enrollment__student__first_name', 'enrollment__student__last_name')

    def get_queryset(self, request):
        return super().get_queryset(request).filter(enrollment__program_id='morning')


@admin.register(MorningStudent)
class MorningStudentAdmin(DirectorAdmin):
    list_display = ('get_full_name', 'school_grade', 'parent', 'mobile', 'hall', 'status', 'student_file')
    list_filter = ('status', 'gender', 'hall', 'morning_profile__academic_year', 'morning_profile__grade__stage', 'morning_profile__grade', 'morning_profile__track')
    search_fields = ('first_name', 'last_name', 'mobile', 'emergency_phone', 'parent__phone')
    fields = ('first_name', 'last_name', 'date_of_birth', 'gender', 'mobile', 'emergency_phone',
              'parent', 'hall', 'status', 'notes', 'archived_at')
    readonly_fields = ('hall', 'archived_at', 'status')
    list_select_related = ('parent', 'hall', 'morning_profile__grade')
    actions = ('assign_pending', 'activate_students', 'deactivate_students')

    def get_queryset(self, request):
        return MorningStudent.all_objects.filter(program_id='morning')

    @admin.display(description='الصف الدراسي')
    def school_grade(self, obj):
        return getattr(getattr(obj, 'morning_profile', None), 'grade', '—')

    @admin.display(description='ملف الطالب')
    def student_file(self, obj):
        return format_html('<a href="{}">الملف والمسار والسجل</a>', reverse('morning:student_detail', args=[obj.pk]))

    def bulk_change(self, request, queryset, action):
        from .services import _assign_morning, sync_enrollment, write_gate
        with transaction.atomic():
            write_gate()
            for student in queryset.filter(morning_profile__graduated_at__isnull=True,
                    morning_profile__isnull=False, status__in=['active', 'pending', 'inactive', 'rejected']):
                if action == 'deactivate':
                    student.status = 'inactive'
                    student.save(update_fields=['status'])
                    sync_enrollment(student)
                elif action == 'activate' and student.status != 'active':
                    _assign_morning(student)
                elif action == 'assign' and not student.hall_id and student.status in ('pending', 'rejected'):
                    _assign_morning(student)
        self.message_user(request, 'تم تنفيذ الإجراء وفق قواعد التسكين والسعة، مع حفظ سجل المشاركة.', messages.SUCCESS)

    @admin.action(description='تسكين تلقائي لطلاب الانتظار المحددين')
    def assign_pending(self, request, queryset):
        self.bulk_change(request, queryset, 'assign')

    @admin.action(description='تنشيط وتسكين الطلاب المحددين')
    def activate_students(self, request, queryset):
        self.bulk_change(request, queryset, 'activate')

    @admin.action(description='إيقاف تنشيط الطلاب المحددين')
    def deactivate_students(self, request, queryset):
        self.bulk_change(request, queryset, 'deactivate')

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'parent':
            from accounts.models import User
            kwargs['queryset'] = User.objects.filter(role='parent')
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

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
        if obj and (obj.students.exists() or obj.placementlog_set.exists() or obj.programenrollment_set.exists()):
            return self.fields
        return ()

    def has_add_permission(self, request, obj=None):
        return request.user.is_general_manager

    has_view_permission = has_change_permission = has_add_permission


@admin.register(MorningHall)
class MorningHallAdmin(DirectorAdmin):
    from .admin_forms import MorningHallAdminForm as form
    list_display = ('name', 'teacher', 'max_students', 'is_active')
    list_filter = ('is_active', 'teacher', 'morning_profile__academic_year', 'morning_profile__grade')
    search_fields = ('name', 'teacher__first_name')
    fields = ('name', 'location', 'teacher', 'max_students', 'is_active')
    inlines = (ProfileInline,)

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return MorningHall.all_objects.filter(program_id='morning')

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'teacher':
            from accounts.models import User
            kwargs['queryset'] = User.objects.filter(role='teacher')
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


from . import admin_extras  # Register morning-only record and certificate screens.

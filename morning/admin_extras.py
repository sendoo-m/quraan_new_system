"""Director-only morning controls, independent of summer admin querysets."""
from django.contrib import admin, messages
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils.html import format_html

from evaluations.models import FollowUpMedia
from halls.models import Hall
from students.models import Student
from .admin import DirectorAdmin, HistoryAdmin
from .admin_forms import MorningAttendanceForm, MorningEvaluationForm, MorningTargetForm
from .certificate_forms import base_templates
from .models import (MorningAttendance, MorningFollowUp, MorningEvaluation, MorningCertificate,
    MorningIssuedCertificate, MorningCertificateTarget, MonthlyCertificateDesign)
from .services import write_gate


def snapshot(obj):
    return obj and (hasattr(obj, 'monthlycertificatebatch') or hasattr(obj, 'morning_monthly_design'))


class MorningRecordAdmin(DirectorAdmin):
    exclude = ('program',)
    list_select_related = True

    def get_queryset(self, request):
        return self.model.all_objects.filter(program_id='morning')

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'student':
            kwargs['queryset'] = Student.all_objects.filter(program_id='morning', status='active')
        elif db_field.name == 'hall':
            kwargs['queryset'] = Hall.all_objects.filter(program_id='morning')
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        obj.program_id = 'morning'
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MorningAttendance)
class MorningAttendanceAdmin(MorningRecordAdmin):
    form = MorningAttendanceForm
    list_display = ('student', 'hall', 'date', 'status', 'arrival_time', 'departure_time', 'recorded_by')
    list_filter = ('date', 'status', 'hall', 'student__morning_profile__grade__stage', 'student__morning_profile__grade')
    search_fields = ('student__first_name', 'student__last_name', 'student__mobile', 'student__parent__phone')
    date_hierarchy = 'date'
    readonly_fields = ('hall', 'recorded_by', 'created_at')

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields + (('student', 'date') if obj else ())

    def save_model(self, request, obj, form, change):
        if not change:
            obj.hall = obj.student.hall
        obj.recorded_by = request.user
        super().save_model(request, obj, form, change)


class FollowUpMediaReadOnly(admin.TabularInline):
    model = FollowUpMedia
    extra = 0
    fields = readonly_fields = ('kind', 'title', 'url', 'surah_number', 'ayah_from', 'ayah_to', 'reciter')
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.is_general_manager


@admin.register(MorningFollowUp)
class MorningFollowUpAdmin(MorningRecordAdmin):
    list_display = ('hall', 'date', 'homework', 'created_by', 'open_editor')
    list_filter = ('date', 'hall', 'hall__morning_profile__grade__stage', 'hall__morning_profile__grade')
    search_fields = ('hall__name', 'homework', 'memorization_task', 'extra_notes')
    date_hierarchy = 'date'
    readonly_fields = ('created_by', 'created_at', 'open_editor')
    inlines = (FollowUpMediaReadOnly,)

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields + (('hall', 'date') if obj else ())

    @admin.display(description='الوسائط والتسجيلات')
    def open_editor(self, obj):
        return format_html('<a href="{}">فتح المتابعة والوسائط في الداشبورد</a>',
            reverse('morning:followup_detail', args=[obj.pk])) if obj and obj.pk else 'احفظ المتابعة أولاً.'

    def save_model(self, request, obj, form, change):
        obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(MorningEvaluation)
class MorningEvaluationAdmin(MorningRecordAdmin):
    form = MorningEvaluationForm
    list_display = ('student', 'hall_snapshot', 'date', 'memorization_rating', 'behavior_rating', 'commitment_rating', 'is_distinguished', 'needs_attention', 'teacher')
    list_filter = ('date', 'memorization_rating', 'is_distinguished', 'needs_attention', 'academic_year', 'hall_snapshot', 'hall_snapshot__morning_profile__grade')
    search_fields = ('student__first_name', 'student__last_name', 'student__mobile', 'student__parent__phone', 'general_notes')
    date_hierarchy = 'date'
    readonly_fields = ('teacher', 'hall_snapshot', 'academic_year', 'updated_at')

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields + (('student', 'date') if obj else ())

    def save_model(self, request, obj, form, change):
        if not change:
            obj.hall_snapshot, obj.academic_year = obj.student.hall, obj.student.morning_profile.academic_year
        obj.teacher = request.user
        super().save_model(request, obj, form, change)


class CertificateTargetInline(admin.StackedInline):
    model = MorningCertificateTarget
    form = MorningTargetForm
    fields = ('stage', 'grade')
    extra = 1
    max_num = 1
    can_delete = False
    verbose_name_plural = 'التوزيع حسب المرحلة والصف'

    def has_view_permission(self, request, obj=None):
        return request.user.is_general_manager

    def has_change_permission(self, request, obj=None):
        return request.user.is_general_manager and not snapshot(obj)

    has_add_permission = has_change_permission


@admin.register(MorningCertificate)
class MorningCertificateAdmin(MorningRecordAdmin):
    list_display = ('name', 'audience', 'is_published', 'certificate_count', 'designer', 'updated_at')
    list_filter = ('is_published', 'orientation', 'target_gender', 'morning_target__stage', 'morning_target__grade')
    search_fields = ('name', 'title_text', 'before_name', 'after_name')
    readonly_fields = ('created_by', 'created_at', 'updated_at', 'designer')
    actions = ('publish', 'unpublish')
    inlines = (CertificateTargetInline,)
    fieldsets = (
        ('التصميم والتوزيع', {'fields': ('name', 'designer', 'orientation', 'target_gender', 'is_published')}),
        ('النصوص', {'fields': ('title_text', 'top_text', 'wording', 'before_name', 'after_name', 'date_prefix')}),
        ('الألوان والخطوط', {'fields': ('frame', 'bg_color', 'accent_color', 'text_color', 'name_color', 'font_title', 'font_body')}),
        ('الشعارات والخلفية', {'classes': ('collapse',), 'fields': ('logo1', 'logo2', 'use_background', 'background_image', 'background_opacity')}),
        ('التتبع', {'classes': ('collapse',), 'fields': ('created_by', 'created_at', 'updated_at')}),
    )

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and not snapshot(obj)

    def has_delete_permission(self, request, obj=None):
        return bool(request.user.is_general_manager and obj and not snapshot(obj) and not obj.morning_runs.exists() and not obj.issued.exists())

    @admin.display(description='المستحقون')
    def audience(self, obj):
        return str(getattr(obj, 'morning_target', None) or 'جميع المراحل والصفوف')

    @admin.display(description='الشهادات الصادرة')
    def certificate_count(self, obj):
        return MorningIssuedCertificate.all_objects.filter(program_id='morning').filter(
            Q(template=obj) | Q(template__morning_monthly_design__source=obj)).count()

    @admin.display(description='المصمم المرئي')
    def designer(self, obj):
        if not obj or not obj.pk:
            return 'احفظ التصميم أولاً.'
        if snapshot(obj):
            return 'نسخة شهرية محفوظة؛ عدل القالب الأساسي.'
        return format_html('<a class="button" href="{}">فتح التصميم والإصدار</a>', reverse('morning:template_design', args=[obj.pk]))

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)
        if change and 'is_published' in form.changed_data:
            MorningCertificate.all_objects.filter(program_id='morning',
                morning_monthly_design__source_id=obj.pk).update(is_published=obj.is_published)

    def visibility(self, request, queryset, published):
        with transaction.atomic():
            write_gate()
            ids = list(queryset.values_list('pk', flat=True))
            MorningCertificate.all_objects.filter(program_id='morning').filter(
                Q(pk__in=ids) | Q(morning_monthly_design__source_id__in=ids)).update(is_published=published)
        self.message_user(request, 'تم تحديث ظهور التصاميم المحددة وشهاداتها الشهرية.', messages.SUCCESS)

    @admin.action(description='نشر التصاميم المحددة وشهاداتها الشهرية')
    def publish(self, request, queryset):
        self.visibility(request, queryset, True)

    @admin.action(description='إخفاء التصاميم المحددة وشهاداتها الشهرية')
    def unpublish(self, request, queryset):
        self.visibility(request, queryset, False)


@admin.register(MorningIssuedCertificate)
class MorningIssuedCertificateAdmin(HistoryAdmin):
    list_display = ('student_name', 'student', 'template', 'serial', 'published', 'issued_on', 'view_certificate')
    list_filter = ('template__is_published', 'monthlyaward__batch__month', 'template__morning_target__stage', 'template__morning_target__grade', 'template')
    search_fields = ('student_name', 'student__first_name', 'student__last_name', 'student__mobile', 'student__parent__phone', 'code')
    list_select_related = ('template', 'student')

    def get_queryset(self, request):
        return MorningIssuedCertificate.all_objects.filter(program_id='morning')

    @admin.display(description='منشورة', boolean=True)
    def published(self, obj):
        return obj.template.is_published

    @admin.display(description='عرض وطباعة')
    def view_certificate(self, obj):
        return format_html('<a href="{}">عرض الشهادة</a>', reverse('morning:certificates:view', args=[obj.pk]))


@admin.register(MorningCertificateTarget)
class MorningCertificateTargetAdmin(DirectorAdmin):
    form = MorningTargetForm
    list_display = ('template', 'stage', 'grade')
    list_filter = ('stage', 'grade')
    search_fields = ('template__name',)

    def get_queryset(self, request):
        return super().get_queryset(request).filter(template__program_id='morning',
            template__monthlycertificatebatch__isnull=True, template__morning_monthly_design__isnull=True)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'template':
            kwargs['queryset'] = base_templates()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(MonthlyCertificateDesign)
class MonthlyCertificateDesignAdmin(HistoryAdmin):
    list_display = ('batch', 'source', 'snapshot')
    list_filter = ('batch__month', 'snapshot__is_published')
    search_fields = ('source__name', 'snapshot__name')

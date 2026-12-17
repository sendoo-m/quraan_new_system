from datetime import date

from django.contrib import admin, messages
from django.db.models import Count, Q
from django.utils import timezone
from import_export.admin import ImportExportModelAdmin

from core.admin_ui import BaseAdmin, admin_link, badge, changelist_link, choice_badge
from .models import AgeGroup, Student
from .resources import StudentResource
from .utils import auto_assign_hall


@admin.register(AgeGroup)
class AgeGroupAdmin(ImportExportModelAdmin, BaseAdmin):
    list_display = ('name', 'min_age', 'max_age', 'order', 'halls_count', 'students_count', 'is_active')
    list_editable = ('min_age', 'max_age', 'order', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name',)
    ordering = ('order', 'min_age')

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            n_halls=Count('halls', distinct=True),
            n_students=Count('students', filter=Q(students__status='active'), distinct=True))

    @admin.display(description='Halls', ordering='n_halls')
    def halls_count(self, obj):
        return obj.n_halls

    @admin.display(description='Active students', ordering='n_students')
    def students_count(self, obj):
        return obj.n_students


class AgeRangeFilter(admin.SimpleListFilter):
    title = 'age'
    parameter_name = 'age'
    RANGES = [('3-5', '3 – 5'), ('6-8', '6 – 8'), ('9-11', '9 – 11'), ('12-14', '12 – 14'), ('15-99', '15+')]

    def lookups(self, request, model_admin):
        return self.RANGES

    def queryset(self, request, qs):
        if not self.value():
            return qs
        lo, hi = map(int, self.value().split('-'))
        t = date.today()
        oldest = t.replace(year=t.year - hi - 1)
        youngest = t.replace(year=t.year - lo)
        return qs.filter(date_of_birth__gt=oldest, date_of_birth__lte=youngest)


@admin.register(Student)
class StudentAdmin(ImportExportModelAdmin, BaseAdmin):
    resource_class = StudentResource
    list_display = ('full_name', 'age', 'gender_badge', 'hall_link', 'parent_link', 'parent_phone',
                    'status_badge', 'surahs', 'registration_date')
    list_display_links = ('full_name',)
    list_filter = ('status', 'gender', AgeRangeFilter, 'hall', 'age_group', 'uses_bus', 'registration_date')
    search_fields = ('first_name', 'last_name', 'parent__username', 'parent__first_name',
                     'parent__phone', 'emergency_phone')
    autocomplete_fields = ('parent', 'hall')
    filter_horizontal = ('memorized_surahs',)
    readonly_fields = ('registration_date', 'age_group', 'removed_at', 'last_hall', 'age_display')
    list_select_related = ('hall', 'parent', 'age_group')
    date_hierarchy = 'registration_date'
    actions = ('mark_active', 'mark_as_pending_and_clear_hall', 'auto_reassign_selected',
               'reset_and_auto_reassign_selected', 'remove_from_lists', 'restore_to_lists')
    fieldsets = (
        ('Student', {'fields': (('first_name', 'last_name'), ('date_of_birth', 'age_display'), 'gender',
                                'emergency_phone')}),
        ('Placement', {'fields': ('parent', ('hall', 'status'), 'age_group', 'registration_date')}),
        ('Quran', {'fields': ('memorized_surahs',)}),
        ('Bus & notes', {'classes': ('collapse',), 'fields': ('uses_bus', 'bus_notes', 'notes')}),
        ('Removal', {'classes': ('collapse',), 'fields': ('removed_at', 'removal_reason', 'removal_note', 'last_hall')}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(n_surahs=Count('memorized_surahs', distinct=True))

    @admin.display(description='Student', ordering='first_name')
    def full_name(self, obj):
        return obj.get_full_name()

    @admin.display(description='Age', ordering='-date_of_birth')
    def age(self, obj):
        return obj.calculate_age() if obj.date_of_birth else '—'

    @admin.display(description='Age')
    def age_display(self, obj):
        return f'{obj.calculate_age()} years' if obj and obj.date_of_birth else '—'

    @admin.display(description='Gender', ordering='gender')
    def gender_badge(self, obj):
        return choice_badge(obj, 'gender') if obj.gender else '—'

    @admin.display(description='Hall', ordering='hall__name')
    def hall_link(self, obj):
        if not obj.hall:
            return '—'
        name = obj.hall.name
        return admin_link(obj.hall, name if len(name) <= 28 else name[:27] + '…')

    @admin.display(description='Parent', ordering='parent__username')
    def parent_link(self, obj):
        return admin_link(obj.parent, obj.parent.get_full_name() or obj.parent.username) if obj.parent else '—'

    @admin.display(description='Phone')
    def parent_phone(self, obj):
        return (obj.parent.phone if obj.parent and obj.parent.phone else obj.emergency_phone) or '—'

    @admin.display(description='Status', ordering='status')
    def status_badge(self, obj):
        return choice_badge(obj, 'status')

    @admin.display(description='Surahs', ordering='n_surahs')
    def surahs(self, obj):
        return obj.n_surahs

    # ── actions ──
    def _report(self, request, ok, failed, verb):
        level = messages.SUCCESS if ok and not failed else messages.WARNING if ok else messages.ERROR
        self.message_user(request, f'{verb}: {ok} student(s); could not place {failed}.', level)

    @admin.action(description='Mark selected as active')
    def mark_active(self, request, qs):
        n = qs.exclude(hall__isnull=True).update(status=Student.STATUS_ACTIVE)
        self.message_user(request, f'{n} student(s) marked active (students without a hall were skipped).',
                          messages.SUCCESS)

    @admin.action(description='Set to "pending" and clear the hall')
    def mark_as_pending_and_clear_hall(self, request, qs):
        n = qs.update(status=Student.STATUS_PENDING, hall=None)
        self.message_user(request, f'{n} student(s) set to pending with no hall.', messages.SUCCESS)

    @admin.action(description='Auto-assign a hall')
    def auto_reassign_selected(self, request, qs):
        ok = failed = 0
        for s in qs:
            hall, _ = auto_assign_hall(s)
            ok, failed = (ok + 1, failed) if hall else (ok, failed + 1)
        self._report(request, ok, failed, 'Auto-assigned')

    @admin.action(description='Clear hall, then auto-assign again')
    def reset_and_auto_reassign_selected(self, request, qs):
        ok = failed = 0
        for s in qs:
            s.hall, s.status = None, Student.STATUS_PENDING
            s.save(update_fields=['hall', 'status'])
            hall, _ = auto_assign_hall(s)
            ok, failed = (ok + 1, failed) if hall else (ok, failed + 1)
        self._report(request, ok, failed, 'Re-assigned')

    @admin.action(description='Remove from lists (keeps the record)')
    def remove_from_lists(self, request, qs):
        n = 0
        for s in qs.exclude(status=Student.STATUS_WITHDRAWN):
            s.last_hall, s.hall = s.hall, None
            s.status, s.removed_at = Student.STATUS_WITHDRAWN, timezone.now()
            s.removal_reason = s.removal_reason or 'other'
            s.save()
            n += 1
        self.message_user(request, f'{n} student(s) removed from lists. They can be restored later.', messages.SUCCESS)

    @admin.action(description='Restore removed students')
    def restore_to_lists(self, request, qs):
        n = 0
        for s in qs.filter(status=Student.STATUS_WITHDRAWN):
            s.hall = s.last_hall if s.last_hall and s.last_hall.has_available_seats() else None
            s.status = Student.STATUS_ACTIVE if s.hall else Student.STATUS_PENDING
            s.removed_at, s.removal_reason = None, ''
            s.save()
            n += 1
        self.message_user(request, f'{n} student(s) restored.', messages.SUCCESS)

"""
الجدول الموحد — المسار الجديد لإدارة الجداول:
1) ننشئ الجدول مرة واحدة: أوقات الحصص × الأيام الثابتة (الأحد، الثلاثاء، الخميس) والمادة في كل خانة.
2) ثم نضيف إليه القاعات (بدلاً من بناء جدول منفصل داخل كل قاعة).
"""
from collections import OrderedDict
from datetime import datetime

from django.contrib import messages
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from accounts.role_permissions import has_extra_permission
from accounts.permissions import GeneralSupervisorRequiredMixin
from .models import ALL_DAYS, Hall, ScheduleTemplate, ScheduleTemplateEntry, Subject


def _parse_time(value):
    try:
        return datetime.strptime((value or '').strip(), '%H:%M').time()
    except ValueError:
        return None


def _halls_for(user, include_extra=True):
    qs = Hall.objects.filter(is_active=True).select_related('age_group', 'schedule_template')
    if user.is_general_manager or (include_extra and has_extra_permission(user, 'halls')):
        return qs
    if user.is_general_supervisor:
        return qs.filter(general_supervisor_assignments__supervisor=user).distinct()
    return qs.none()


def _can_edit_grid(user, tmpl):
    """
    تعديل حصص الجدول يؤثر على كل القاعات التابعة له:
    المدير العام دائماً، والمشرف العام فقط إن كانت كل قاعات الجدول من قاعاته.
    """
    if user.is_general_manager or has_extra_permission(user, 'halls', 'change'):
        return True
    if not user.is_general_supervisor:
        return False
    mine = set(_halls_for(user, include_extra=False).values_list('pk', flat=True))
    return set(tmpl.halls.values_list('pk', flat=True)) <= mine


class UnifiedScheduleView(GeneralSupervisorRequiredMixin, View):
    template_name = 'halls/unified.html'

    def get(self, request, pk=None):
        templates = ScheduleTemplate.objects.annotate(
            halls_count=Count('halls', distinct=True),
            entries_count=Count('entries', distinct=True),
        ).order_by('-is_default', 'name')

        if pk is None:
            tmpl = templates.filter(is_default=True).first() or templates.first()
            if tmpl:
                return redirect('halls:unified_detail', pk=tmpl.pk)
            return render(request, self.template_name, {'templates': templates, 'tmpl': None})

        tmpl = get_object_or_404(ScheduleTemplate, pk=pk)
        periods = tmpl.get_periods()

        # القاعات مجمعة حسب الفئة العمرية
        groups = OrderedDict()
        for hall in _halls_for(request.user).annotate(own_count=Count('schedules')).order_by(
            'age_group__min_age', 'name'
        ):
            label = hall.age_group.name if hall.age_group else 'بدون فئة عمرية'
            groups.setdefault(label, []).append(hall)

        return render(request, self.template_name, {
            'templates': templates,
            'tmpl': tmpl,
            'periods': periods,
            'days': ALL_DAYS,
            'subjects': Subject.objects.filter(is_active=True).order_by('name'),
            'hall_groups': groups,
            'can_edit': _can_edit_grid(request.user, tmpl),
            'assigned_count': tmpl.halls.count(),
        })


class UnifiedCreateView(GeneralSupervisorRequiredMixin, View):
    """إنشاء جدول موحد جديد — اختيارياً بنسخ أوقات الحصص من جدول موجود"""

    def post(self, request):
        name = (request.POST.get('name') or '').strip()
        if not name:
            messages.error(request, 'اكتب اسماً للجدول')
            return redirect('halls:unified')

        source = ScheduleTemplate.objects.filter(pk=request.POST.get('copy_from') or 0).first()
        with transaction.atomic():
            tmpl = ScheduleTemplate.objects.create(
                name=name,
                is_default=not ScheduleTemplate.objects.filter(is_default=True).exists(),
            )
            if source:
                ScheduleTemplateEntry.objects.bulk_create([
                    ScheduleTemplateEntry(template=tmpl, subject_id=e.subject_id, day=e.day,
                                          start_time=e.start_time, end_time=e.end_time)
                    for e in source.entries.all()
                ])
        messages.success(request, f'✅ تم إنشاء "{tmpl.name}" — أضف الحصص ثم اختر القاعات')
        return redirect('halls:unified_detail', pk=tmpl.pk)


class UnifiedGridSaveView(GeneralSupervisorRequiredMixin, View):
    """
    حفظ شبكة الحصص كاملة مرة واحدة.
    الحقول: start[] / end[] لكل صف، و cell_<day>[] بنفس ترتيب الصفوف (رقم المادة أو فارغ).
    """

    def post(self, request, pk):
        tmpl = get_object_or_404(ScheduleTemplate, pk=pk)
        if not _can_edit_grid(request.user, tmpl):
            messages.error(request, '❌ هذا الجدول تتبعه قاعات خارج صلاحياتك — التعديل للمدير العام')
            return redirect('halls:unified_detail', pk=pk)

        starts = request.POST.getlist('start')
        ends = request.POST.getlist('end')
        cells = {d: request.POST.getlist(f'cell_{d}') for d, _ in ALL_DAYS}
        valid_subjects = set(Subject.objects.values_list('pk', flat=True))

        rows, errors = [], []
        for i, (s_raw, e_raw) in enumerate(zip(starts, ends), start=1):
            subjects = {}
            for d, _ in ALL_DAYS:
                v = cells[d][i - 1] if i - 1 < len(cells[d]) else ''
                if v.isdigit() and int(v) in valid_subjects:
                    subjects[d] = int(v)
            if not s_raw and not e_raw and not subjects:
                continue  # صف فارغ تماماً
            start, end = _parse_time(s_raw), _parse_time(e_raw)
            if not start or not end:
                errors.append(f'الحصة {i}: اكتب وقت البداية والنهاية')
                continue
            if start >= end:
                errors.append(f'الحصة {i}: وقت البداية يجب أن يكون قبل النهاية')
                continue
            if not subjects:
                errors.append(f'الحصة {i}: اختر مادة ليوم واحد على الأقل')
                continue
            rows.append((start, end, subjects))

        rows.sort(key=lambda r: r[0])
        for a, b in zip(rows, rows[1:]):
            if b[0] < a[1]:
                errors.append(f'تداخل بين حصة {a[0]:%H:%M}–{a[1]:%H:%M} وحصة {b[0]:%H:%M}–{b[1]:%H:%M}')

        if errors:
            for e in errors:
                messages.error(request, f'❌ {e}')
            messages.warning(request, 'لم يتم حفظ أي تعديل — صحّح الأخطاء ثم احفظ مرة أخرى')
            return redirect('halls:unified_detail', pk=pk)

        with transaction.atomic():
            tmpl.entries.all().delete()
            ScheduleTemplateEntry.objects.bulk_create([
                ScheduleTemplateEntry(template=tmpl, subject_id=subj, day=day, start_time=start, end_time=end)
                for start, end, subjects in rows
                for day, subj in subjects.items()
            ])
        messages.success(request, f'✅ تم حفظ الجدول ({len(rows)} حصة) — يظهر الآن في كل القاعات التابعة له')
        return redirect('halls:unified_detail', pk=pk)


class UnifiedHallsSaveView(GeneralSupervisorRequiredMixin, View):
    """إضافة/إزالة القاعات من الجدول (في حدود قاعات المستخدم فقط)"""

    def post(self, request, pk):
        tmpl = get_object_or_404(ScheduleTemplate, pk=pk)
        selected = {int(v) for v in request.POST.getlist('halls') if v.isdigit()}
        added = removed = 0
        with transaction.atomic():
            for hall in _halls_for(request.user):
                if hall.pk in selected and hall.schedule_template_id != tmpl.pk:
                    hall.schedule_template = tmpl
                    hall.save(update_fields=['schedule_template'])
                    added += 1
                elif hall.pk not in selected and hall.schedule_template_id == tmpl.pk:
                    hall.schedule_template = None
                    hall.save(update_fields=['schedule_template'])
                    removed += 1
        messages.success(request, f'✅ تم تحديث القاعات — أُضيفت {added} وأُزيلت {removed}')
        return redirect('halls:unified_detail', pk=pk)


class UnifiedSettingsView(GeneralSupervisorRequiredMixin, View):
    """تغيير الاسم / جعله افتراضياً / الحذف"""

    def post(self, request, pk):
        tmpl = get_object_or_404(ScheduleTemplate, pk=pk)
        action = request.POST.get('action')

        if not request.user.is_general_manager and action in ('default', 'delete'):
            messages.error(request, '❌ هذا الإجراء للمدير العام فقط')
            return redirect('halls:unified_detail', pk=pk)

        if action == 'rename':
            name = (request.POST.get('name') or '').strip()
            if name and _can_edit_grid(request.user, tmpl):
                tmpl.name = name
                tmpl.save(update_fields=['name'])
                messages.success(request, '✅ تم تغيير الاسم')
        elif action == 'default':
            tmpl.is_default = True
            tmpl.save()
            messages.success(request, f'✅ "{tmpl.name}" أصبح الجدول الافتراضي للقاعات الجديدة')
        elif action == 'delete':
            if tmpl.halls.exists():
                messages.error(request, f'❌ أزل القاعات ({tmpl.halls.count()}) من الجدول أولاً')
            else:
                tmpl.delete()
                messages.success(request, '✅ تم حذف الجدول')
                return redirect('halls:unified')
        return redirect('halls:unified_detail', pk=pk)


class UnifiedFromHallView(GeneralSupervisorRequiredMixin, View):
    """تحويل الجدول الخاص القديم لقاعة إلى جدول موحد، وإسناد القاعة إليه"""

    def post(self, request, hall_pk):
        hall = get_object_or_404(_halls_for(request.user), pk=hall_pk)
        sessions = list(hall.schedules.all())
        if not sessions:
            messages.warning(request, 'هذه القاعة ليس لها جدول خاص')
            return redirect('halls:unified')

        with transaction.atomic():
            tmpl = ScheduleTemplate.objects.create(
                name=f'جدول {hall.name}'[:100],
                is_default=not ScheduleTemplate.objects.filter(is_default=True).exists(),
            )
            ScheduleTemplateEntry.objects.bulk_create([
                ScheduleTemplateEntry(template=tmpl, subject_id=s.subject_id, day=s.day,
                                      start_time=s.start_time, end_time=s.end_time)
                for s in sessions
            ])
            hall.schedule_template = tmpl
            hall.save(update_fields=['schedule_template'])

        messages.success(request, f'✅ تم تحويل جدول {hall.name} إلى جدول موحد — يمكنك الآن إضافة قاعات أخرى إليه')
        return redirect('halls:unified_detail', pk=tmpl.pk)

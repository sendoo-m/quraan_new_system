from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.pagination import paginate
from students.models import Student
from .certificate_cohort import audience_for_month, cohort_students, grade_map, month_enrollments
from .certificate_forms import CohortFilter, MonthField, MonthlyIssueForm, RecipientFilter, base_templates
from .dashboard_views import director
from .models import MonthlyAward, MonthlyCertificateBatch, MonthlyExclusion
from .services import issue_monthly, write_gate


@director
def distribute(request):
    from .certificate_cohort import template_priority
    from halls.models import Hall
    params = request.POST.copy() if request.method == 'POST' else request.GET.copy()
    default = (timezone.localdate().replace(day=1)-timedelta(days=1)).replace(day=1)
    if not month_enrollments(default).exists() and month_enrollments(timezone.localdate().replace(day=1)).exists():
        default = timezone.localdate().replace(day=1)
    params['month'] = params.get('month') or default.strftime('%Y-%m')
    filters = RecipientFilter(params)
    valid = filters.is_valid()
    data = filters.cleaned_data if valid else {}
    month = data.get('month') or default
    templates = list(base_templates().select_related('morning_target__stage', 'morning_target__grade').order_by('-updated_at', '-pk'))
    ids = {int(pk) for pk in params.getlist('use') if pk.isascii() and pk.isdigit()}
    if request.method == 'GET' and 'chosen' not in params:
        ids = {t.pk for t in templates}
    chosen = sorted([t for t in templates if t.pk in ids], key=template_priority, reverse=True)
    students = cohort_students(month, stage=data.get('stage'), grade=data.get('grade'), query=data.get('q', '')) if valid else Student.all_objects.none()
    if data.get('hall'):
        students = students.filter(pk__in=month_enrollments(month).filter(hall=data['hall']).values('student_id'))
    fits = {t.pk: set(cohort_students(month, template=audience_for_month(t, month)).values_list('pk', flat=True)) for t in chosen}
    assignments = {s.pk: next((t for t in chosen if s.pk in fits[t.pk]), None) for s in students}
    excluded = set(MonthlyExclusion.objects.filter(month=month).values_list('student_id', flat=True))
    if request.method == 'POST' and valid:
        try:
            if not chosen:
                raise ValidationError('اختر تصميماً واحداً على الأقل للتوزيع.')
            with transaction.atomic():
                write_gate()
                count = sum(issue_monthly(request.user, month, t,
                    student_ids=[pk for pk, selected in assignments.items() if selected == t],
                    publish=params.get('publish') == '1') for t in chosen)
            messages.success(request, f'تم توزيع {count} شهادة حسب المرحلة والصف، دون تكرار الشهادات السابقة.')
            return redirect('morning:certificates:home')
        except ValidationError as error:
            filters.add_error(None, error)
    rows = rows_for(paginate(request, students.prefetch_related('memorized_surahs')), month)
    for row in rows:
        row['t'] = assignments[row['s'].pk]
        row['done'] = bool(row['cert'])
    return render(request, 'certificates/distribute.html', {'morning_mode': True,
        'cert_namespace': 'morning:certificates', 'month': month, 'filter_form': filters,
        'rows': rows, 'all_templates': templates, 'chosen_ids': ids,
        'chosen': [(t, sum(selected == t and pk not in excluded for pk, selected in assignments.items())) for t in chosen],
        'missing': sum(t is None for t in assignments.values()), 'halls': Hall.all_objects.filter(program_id='morning'),
        'hall': str(data['hall'].pk) if data.get('hall') else '',
        'filter_values': {'month': month.strftime('%Y-%m'), 'stage': data['stage'].pk if data.get('stage') else '',
            'grade': data['grade'].pk if data.get('grade') else '', 'q': data.get('q', '')}})


def rows_for(students, month, selected=()):
    from certificates.text import memorization_text
    students = list(students)
    issued = {a.student_id: a.certificate for a in MonthlyAward.objects.filter(batch__month=month,
        student_id__in=[s.pk for s in students]).select_related('certificate')}
    grades = {}
    for enrollment in month_enrollments(month, include_pending=True).select_related('grade__stage').order_by('-started_at'):
        grades.setdefault(enrollment.student_id, enrollment.grade)
    excluded = set(MonthlyExclusion.objects.filter(month=month).values_list('student_id', flat=True))
    return [{'student': s, 's': s, 'grade': grades.get(s.pk) or getattr(getattr(s, 'morning_profile', None), 'grade', None),
        'excluded': s.pk in excluded, 'selected': s.pk in selected, 'fits': True,
        'cert': issued.get(s.pk), 'blocked': s.pk in excluded or s.pk in issued,
        'mem': issued[s.pk].memorization_text if s.pk in issued else memorization_text(s),
        'gender': issued[s.pk].gender if s.pk in issued else s.gender} for s in students]


@director
def monthly(request, template_pk=None):
    template = get_object_or_404(base_templates(), pk=template_pk) if template_pk else None
    template_id = request.POST.get('template') if request.method == 'POST' else request.GET.get('template')
    if template is None and template_id:
        template = base_templates().filter(pk=template_id).first() if template_id.isdigit() else None
    default_month = (timezone.localdate().replace(day=1)-timedelta(days=1)).replace(day=1)
    if not cohort_students(default_month, template=template).exists() and cohort_students(timezone.localdate().replace(day=1), template=template).exists():
        default_month = timezone.localdate().replace(day=1)
    month_field = MonthField(required=False)
    try:
        month = month_field.clean(request.POST.get('month') if request.method == 'POST' else request.GET.get('month')) or default_month
    except ValidationError:
        month = default_month
    audience = audience_for_month(template, month) if template else None
    candidates = cohort_students(month, template=audience) if template else Student.all_objects.none()
    params = request.POST.copy() if request.method == 'POST' else request.GET.copy()
    params['month'] = params.get('month') or month.strftime('%Y-%m')
    filters = RecipientFilter(params)
    valid_filters = filters.is_valid()
    filter_data = filters.cleaned_data if valid_filters else {}
    if not valid_filters:
        candidates = candidates.none()
    else:
        if filter_data.get('stage'):
            candidates = candidates.filter(pk__in=month_enrollments(month).filter(grade__stage=filter_data['stage']).values('student_id'))
        if filter_data.get('grade'):
            candidates = candidates.filter(pk__in=month_enrollments(month).filter(grade=filter_data['grade']).values('student_id'))
        if filter_data.get('hall'):
            candidates = candidates.filter(pk__in=month_enrollments(month).filter(hall=filter_data['hall']).values('student_id'))
    from .certificate_cohort import matching_students
    candidates = matching_students(candidates, filter_data.get('q', ''))
    form = MonthlyIssueForm(request.POST if request.method == 'POST' else None, initial={'month': month, 'template': template})
    form.fields['excluded'].queryset = candidates
    if template_pk:
        form.fields['template'].disabled = True
    if request.method == 'POST' and form.is_valid() and valid_filters:
        data = form.cleaned_data
        try:
            with transaction.atomic():
                write_gate()
                if data['excluded'] and MonthlyCertificateBatch.objects.filter(month=data['month']).exists():
                    raise ValidationError('بدأ إصدار هذا الشهر؛ الاستثناءات معتمدة ولا يمكن إضافة استثناءات جديدة.')
                for student in data['excluded']:
                    MonthlyExclusion.objects.update_or_create(student=student, month=data['month'],
                        defaults={'reason': data['reason'], 'decided_by': request.user})
                action = request.POST.get('action', 'all')
                if action not in ('all', 'selected'):
                    raise ValidationError('اختر إصدار المحددين أو جميع المطابقين. الشهادات الشهرية الصادرة تحفظ كسجل دائم.')
                ids = {int(pk) for pk in request.POST.getlist('ids') if pk.isascii() and pk.isdigit()}
                allowed = set(candidates.values_list('pk', flat=True))
                if action == 'selected' and (not ids or not ids.issubset(allowed)):
                    raise ValidationError('حدد طلاباً من قائمة المستحقين الظاهرة ضمن هذه الفلاتر.')
                selected_ids = ids if action == 'selected' else allowed
                overrides = {pk: {'mem': request.POST.get(f'mem_{pk}', ''), 'gender': request.POST.get(f'gender_{pk}', '')} for pk in selected_ids}
                publish = request.POST.get('publish') == '1' if 'action' in request.POST else True
                count = issue_monthly(request.user, data['month'], data['template'],
                    student_ids=selected_ids, overrides=overrides, publish=publish)
            messages.success(request, f'تم إصدار {count} شهادة جديدة. الشهادات السابقة والاستثناءات المحفوظة لم تتغير.')
            return redirect('morning:certificates:home')
        except ValidationError as error:
            form.add_error(None, error)
    query = filter_data.get('q', '')
    visible = candidates.prefetch_related('memorized_surahs')
    selected = set(int(s) for s in request.POST.getlist('excluded') if s.isdigit()) if request.method == 'POST' else set()
    return render(request, 'morning/monthly_issue.html', {'form': form, 't': template,
        'month': month, 'q': query, 'audience': audience, 'rows': rows_for(paginate(request, visible), month, selected),
        'candidate_count': candidates.count(),
        'excluded_count': MonthlyExclusion.objects.filter(month=month, student__in=candidates).count(),
        'batches': MonthlyCertificateBatch.objects.select_related('template').order_by('-month'),
        'templates': base_templates(), 'locked': MonthlyCertificateBatch.objects.filter(month=month).exists(),
        'morning_mode': True, 'cert_namespace': 'morning:certificates', 'filter_form': filters,
        'issued_count': MonthlyAward.objects.filter(batch__month=month, student__in=candidates).count(),
        'completed_month': month < timezone.localdate().replace(day=1),
        'hall': str(filter_data['hall'].pk) if filter_data.get('hall') else '',
        'filter_values': {'month': month.strftime('%Y-%m'), 'template': template.pk if template else '',
            'stage': filter_data['stage'].pk if filter_data.get('stage') else '',
            'grade': filter_data['grade'].pk if filter_data.get('grade') else '',
            'hall': filter_data['hall'].pk if filter_data.get('hall') else '', 'q': query}})


@director
def bulk_exclusions(request):
    params = request.POST.copy() if request.method == 'POST' else request.GET.copy()
    if not params.get('month'):
        params['month'] = timezone.localdate().replace(day=1).strftime('%Y-%m')
    form = CohortFilter(params)
    valid = form.is_valid()
    data = form.cleaned_data if valid else {}
    month = data.get('month') or timezone.localdate().replace(day=1)
    qs = cohort_students(month, stage=data.get('stage'), grade=data.get('grade'), query=data.get('q', ''), include_pending=True) if valid else Student.all_objects.none()
    locked = MonthlyCertificateBatch.objects.filter(month=month).exists()
    errors = []
    selected = {int(pk) for pk in request.POST.getlist('students') if pk.isdigit()}
    if request.method == 'POST' and valid:
        chosen = qs if request.POST.get('all_results') == '1' else qs.filter(pk__in=selected)
        if locked:
            errors.append('صدرت دفعة هذا الشهر؛ لا يمكن تعديل استثناءاتها.')
        elif not chosen.exists():
            errors.append('حدد طالباً واحداً على الأقل لاستثنائه من شهادة الشهر المحدد.')
        elif not request.POST.get('reason', '').strip():
            errors.append('اكتب سبب استثناء الطلاب المحددين.')
        elif request.POST.get('all_results') != '1' and not selected.issubset(set(qs.values_list('pk', flat=True))):
            errors.append('بعض الطلاب المحددين خارج المرحلة أو الصف المختار.')
        else:
            with transaction.atomic():
                write_gate()
                if MonthlyCertificateBatch.objects.filter(month=month).exists():
                    errors.append('بدأ إصدار الشهر أثناء الحفظ؛ لم تتغير الاستثناءات.')
                else:
                    for student in chosen:
                        MonthlyExclusion.objects.update_or_create(student=student, month=month,
                            defaults={'reason': request.POST['reason'].strip(), 'decided_by': request.user})
                    messages.success(request, f'تم اعتماد استثناء {chosen.count()} طالب من شهادات {month:%Y-%m} فقط.')
                    return redirect('morning:exclusions')
    return render(request, 'morning/exclusion_select.html', {'filter_form': form, 'month': month,
        'rows': rows_for(paginate(request, qs), month, selected), 'total': qs.count(),
        'locked': locked, 'errors': errors, 'reason': request.POST.get('reason', ''),
        'grade_stages': grade_map(), 'filter_values': {'month': month.strftime('%Y-%m'),
            'stage': data['stage'].pk if data.get('stage') else '', 'grade': data['grade'].pk if data.get('grade') else '',
            'q': data.get('q', '')}})

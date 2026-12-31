from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.pagination import paginate
from students.models import Student
from .certificate_cohort import audience_for_month, cohort_students, grade_map, month_enrollments
from .certificate_forms import CohortFilter, MonthField, MonthlyIssueForm, base_templates
from .dashboard_views import director
from .models import MonthlyCertificateBatch, MonthlyExclusion
from .services import issue_monthly, write_gate


def rows_for(students, month, selected=()):
    grades = {}
    for enrollment in month_enrollments(month, include_pending=True).select_related('grade__stage').order_by('-started_at'):
        grades.setdefault(enrollment.student_id, enrollment.grade)
    excluded = set(MonthlyExclusion.objects.filter(month=month).values_list('student_id', flat=True))
    return [{'student': s, 'grade': grades.get(s.pk) or getattr(getattr(s, 'morning_profile', None), 'grade', None),
        'excluded': s.pk in excluded, 'selected': s.pk in selected} for s in students]


@director
def monthly(request, template_pk=None):
    template = get_object_or_404(base_templates(), pk=template_pk) if template_pk else None
    default_month = (timezone.localdate().replace(day=1)-timedelta(days=1)).replace(day=1)
    month_field = MonthField(required=False)
    try:
        month = month_field.clean(request.POST.get('month') if request.method == 'POST' else request.GET.get('month')) or default_month
    except ValidationError:
        month = default_month
    template_id = request.POST.get('template') if request.method == 'POST' else request.GET.get('template')
    if template is None and template_id:
        template = base_templates().filter(pk=template_id).first() if template_id.isdigit() else None
    audience = audience_for_month(template, month) if template else None
    candidates = cohort_students(month, template=audience) if template else Student.all_objects.none()
    form = MonthlyIssueForm(request.POST if request.method == 'POST' else None, initial={'month': month, 'template': template})
    form.fields['excluded'].queryset = candidates
    if template_pk:
        form.fields['template'].disabled = True
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        try:
            with transaction.atomic():
                write_gate()
                if data['excluded'] and MonthlyCertificateBatch.objects.filter(month=data['month']).exists():
                    raise ValidationError('بدأ إصدار هذا الشهر؛ الاستثناءات معتمدة ولا يمكن إضافة استثناءات جديدة.')
                for student in data['excluded']:
                    MonthlyExclusion.objects.update_or_create(student=student, month=data['month'],
                        defaults={'reason': data['reason'], 'decided_by': request.user})
                count = issue_monthly(request.user, data['month'], data['template'])
            messages.success(request, f'تم إصدار ونشر {count} شهادة. الشهادات السابقة والاستثناءات المحفوظة لم تتغير.')
            return redirect('morning:certificates:home')
        except ValidationError as error:
            form.add_error(None, error)
    query = request.GET.get('q', '').strip()[:100]
    from .certificate_cohort import matching_students
    visible = matching_students(candidates, query)
    selected = set(int(s) for s in request.POST.getlist('excluded') if s.isdigit()) if request.method == 'POST' else set()
    return render(request, 'morning/monthly_issue.html', {'form': form, 't': template,
        'month': month, 'q': query, 'audience': audience, 'rows': rows_for(paginate(request, visible), month, selected),
        'candidate_count': candidates.count(),
        'excluded_count': MonthlyExclusion.objects.filter(month=month, student__in=candidates).count(),
        'batches': MonthlyCertificateBatch.objects.select_related('template').order_by('-month'),
        'templates': base_templates(), 'locked': MonthlyCertificateBatch.objects.filter(month=month).exists()})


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

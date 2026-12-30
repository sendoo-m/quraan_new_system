"""Morning evaluation and follow-up screens, scoped independently of summer."""
from django import forms
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone

from core.pagination import paginate
from evaluations.models import DailyFollowUp, StudentEvaluation
from students.models import Student
from .dashboard import search_students
from .forms import StyledForm
from .views import own_halls, staff


class ReviewFilter(StyledForm):
    q = forms.CharField(label='بحث', required=False)
    hall = forms.ModelChoiceField(label='القاعة', required=False, queryset=None)
    start = forms.DateField(label='من تاريخ', required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    end = forms.DateField(label='إلى تاريخ', required=False, widget=forms.DateInput(attrs={'type': 'date'}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['hall'].queryset = own_halls(user)

    def clean(self):
        data = super().clean()
        if data.get('start') and data.get('end') and data['end'] < data['start']:
            self.add_error('end', 'النهاية يجب ألا تسبق البداية.')
        return data


class EvaluationFilter(ReviewFilter):
    rating = forms.ChoiceField(label='تقييم الحفظ', required=False,
        choices=[('', 'كل التقييمات')] + StudentEvaluation.RATING_CHOICES)
    distinguished = forms.BooleanField(label='المتميزون فقط', required=False)
    needs_attention = forms.BooleanField(label='يحتاجون متابعة فقط', required=False)


def filter_records(qs, data, hall_field):
    if data['hall']:
        qs = qs.filter(**{hall_field: data['hall']})
    if data['start']:
        qs = qs.filter(date__gte=data['start'])
    if data['end']:
        qs = qs.filter(date__lte=data['end'])
    return qs


@staff
def evaluations(request):
    qs = StudentEvaluation.all_objects.filter(program_id='morning', hall_snapshot__in=own_halls(request.user))
    form = EvaluationFilter(request.GET, user=request.user)
    if form.is_valid():
        data = form.cleaned_data
        qs = filter_records(qs, data, 'hall_snapshot')
        if data['q']:
            qs = qs.filter(student__in=search_students(Student.all_objects.all(), data['q']))
        if data['rating']:
            qs = qs.filter(memorization_rating=data['rating'])
        if data['distinguished']:
            qs = qs.filter(is_distinguished=True)
        if data['needs_attention']:
            qs = qs.filter(needs_attention=True)
    else:
        qs = qs.none()
    counts = qs.aggregate(total=Count('pk'), distinguished=Count('pk', filter=Q(is_distinguished=True)),
        needs_attention=Count('pk', filter=Q(needs_attention=True)))
    return render(request, 'morning/evaluations.html', {'filter_form': form, 'counts': counts,
        'evaluations': paginate(request, qs.select_related('student', 'hall_snapshot', 'teacher').order_by('-date', '-pk'))})


@staff
def followups(request):
    qs = DailyFollowUp.all_objects.filter(program_id='morning', hall__in=own_halls(request.user))
    form = ReviewFilter(request.GET, user=request.user)
    if form.is_valid():
        data = form.cleaned_data
        qs = filter_records(qs, data, 'hall')
        if data['q']:
            qs = qs.filter(Q(hall__name__icontains=data['q']) | Q(homework__icontains=data['q'])
                | Q(memorization_task__icontains=data['q']) | Q(extra_notes__icontains=data['q']))
    else:
        qs = qs.none()
    counts = qs.aggregate(total=Count('pk'), halls=Count('hall', distinct=True),
        today=Count('pk', filter=Q(date=timezone.localdate())))
    return render(request, 'morning/followups.html', {'filter_form': form, 'counts': counts,
        'today': timezone.localdate(),
        'followups': paginate(request, qs.select_related('hall', 'created_by').order_by('-date', '-pk'))})


@staff
def evaluation_detail(request, pk):
    item = get_object_or_404(StudentEvaluation.all_objects.select_related('student', 'teacher', 'hall_snapshot'),
        pk=pk, program_id='morning', hall_snapshot__in=own_halls(request.user))
    can_edit = (item.date == timezone.localdate() and item.student.program_id == 'morning'
        and item.student.status == 'active'
        and own_halls(request.user).filter(pk=item.student.hall_id).exists())
    return render(request, 'morning/evaluation_detail.html', {'item': item, 'can_edit': can_edit})


@staff
def followup_detail(request, pk):
    item = get_object_or_404(DailyFollowUp.all_objects.select_related('hall', 'created_by').prefetch_related('media'),
        pk=pk, program_id='morning', hall__in=own_halls(request.user))
    return render(request, 'morning/followup_detail.html', {'item': item, 'today': timezone.localdate()})


@staff
def evaluate_hall(request, pk):
    hall = get_object_or_404(own_halls(request.user), pk=pk)
    students = Student.all_objects.filter(program_id='morning', hall=hall, status='active')
    today = timezone.localdate()
    # Mark previous-hall evaluations as saved without disclosing another teacher's notes.
    saved = {e.student_id: e for e in StudentEvaluation.all_objects.filter(program_id='morning',
        date=today, student__in=students)}
    visible_halls = set(own_halls(request.user).values_list('pk', flat=True))
    total, evaluated = students.count(), len(saved)
    query = request.GET.get('q', '').strip()[:100]
    if query:
        students = search_students(students, query)
    state = request.GET.get('state', '')
    if state == 'done':
        students = students.filter(pk__in=saved)
    elif state == 'pending':
        students = students.exclude(pk__in=saved)
    rows = []
    for student in paginate(request, students.select_related('parent').order_by('first_name', 'pk')):
        evaluation = saved.get(student.pk)
        visible = evaluation is not None and evaluation.hall_snapshot_id in visible_halls
        rows.append({'student': student, 'saved': evaluation is not None,
            'evaluation': evaluation if visible else None,
            'edit_url': reverse('morning:evaluate', args=[student.pk]) if evaluation is None or visible else ''})
    return render(request, 'morning/evaluate_hall.html', {'hall': hall, 'today': today,
        'rows': rows, 'q': query, 'state': state, 'total': total, 'evaluated': evaluated, 'pending': total-evaluated})

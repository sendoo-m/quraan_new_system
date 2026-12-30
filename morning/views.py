from datetime import date, datetime, timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import SiteSettings, User
from attendance.models import StudentAttendance
from certificates.models import CertificateTemplate, IssuedCertificate
from core.pagination import paginate
from evaluations.forms import DailyFollowUpForm, StudentEvaluationForm
from evaluations.models import DailyFollowUp, StudentEvaluation
from evaluations.media import editor_context, parse_media, save_media
from halls.models import Hall
from students.models import Student
from .forms import MorningHallForm, MorningJoinForm, SummerJoinForm, style_form
from .models import (AcademicYear, GradeLevel, MonthlyAward, MonthlyExclusion,
    MonthlyCertificateBatch, MorningCurriculum, MorningTeacherAttendance, PlacementLog, Program, ProgramEnrollment)
from .services import (active_year, enabled, issue_monthly, join_morning, join_summer,
    manager_only, owns_student, teacher_or_manager, write_gate)


def staff(fn):
    @login_required
    @wraps(fn)
    def wrapped(request, *args, **kwargs):
        teacher_or_manager(request.user)
        return fn(request, *args, **kwargs)
    return wrapped


def own_halls(user):
    qs = Hall.all_objects.filter(program_id='morning')
    return qs if user.is_general_manager else qs.filter(teacher=user)


def student_for(request, pk):
    student = get_object_or_404(Student.all_objects, pk=pk)
    if request.user.is_general_manager or (request.user.is_parent and student.parent_id == request.user.pk):
        return student
    if request.user.is_teacher and student.program_id == 'morning' and student.hall_id and student.hall.teacher_id == request.user.pk:
        return student
    raise PermissionDenied


def show_form(request, form, title, template_name='morning/form.html', **context):
    style_form(form)
    return render(request, template_name, {'form': form, 'title': title, **context})


@login_required
def portal(request):
    user = request.user
    if not (user.is_parent or user.is_general_manager):
        return redirect('morning:dashboard')
    if user.is_parent:
        from certificates.auto import sync_children
        from .scope import program_scope
        with program_scope('summer'):
            sync_children(user)
    children = Student.all_objects.all() if user.is_general_manager else Student.all_objects.filter(parent=user)
    from .dashboard import quick_actions, search_students
    from accounts.today import greeting
    summary = {'total': children.count(), 'morning': children.filter(program_id='morning').count(),
        'summer': children.filter(program_id='summer').count(), 'pending': children.filter(status='pending').count()}
    query = request.GET.get('q', '').strip()[:100]
    selected_program = request.GET.get('program', '')
    selected_status = request.GET.get('status', '')
    if query:
        children = search_students(children, query)
    if selected_program in ('summer', 'morning'):
        children = children.filter(program_id=selected_program)
    if selected_status in dict(Student.STATUS_CHOICES):
        children = children.filter(status=selected_status)
    children = children.select_related('program', 'hall', 'morning_profile__grade__stage').prefetch_related(
        Prefetch('program_enrollments', queryset=ProgramEnrollment.objects.select_related('program', 'academic_year'))).order_by('program_id', 'first_name', 'pk')
    page = paginate(request, children)
    attendance = {(row.student_id, row.program_id): row for row in StudentAttendance.all_objects.filter(
        student_id__in=[c.pk for c in page], date=timezone.localdate())}
    for child in page:
        child.today_attendance = attendance.get((child.pk, child.program_id))
    greet, icon = greeting()
    return render(request, 'morning/portal.html', {
        'children': page, 'summary': summary, 'q': query, 'selected_program': selected_program,
        'selected_status': selected_status, 'statuses': Student.STATUS_CHOICES,
        'today': timezone.localdate(), 'greet': greet, 'greet_icon': icon,
        'shortcuts': quick_actions(user) if user.is_parent else [],
        'summer': SiteSettings.get_settings().summer_enabled,
        'morning': SiteSettings.get_settings().morning_enabled,
    })


@login_required
def enroll_morning(request, pk=None):
    if not (request.user.is_parent or request.user.is_general_manager):
        raise PermissionDenied
    # Keep one permanent child identity under the selected or signed-in parent.
    student = student_for(request, pk) if pk else None
    form = MorningJoinForm(request.POST if request.method == 'POST' else None, student=student)
    if pk is None and request.user.is_general_manager:
        from django import forms
        form.fields['parent'] = forms.ModelChoiceField(label='ولي الأمر',
            queryset=User.objects.filter(role='parent', is_active=True).order_by('first_name', 'pk'))
        form.order_fields(['parent'] + [name for name in form.fields if name != 'parent'])
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        try:
            with transaction.atomic():
                write_gate()
                enabled('morning')
                if student is None:
                    parent = data['parent'] if request.user.is_general_manager else request.user
                    if Student.all_objects.filter(parent=parent, first_name=data['first_name'], last_name=data['last_name']).exists():
                        raise ValidationError('الطالب مسجل بالفعل. اختره من قائمة أبنائك لاستكمال الالتحاق.')
                    student = Student.all_objects.create(program_id='morning', parent=parent, **{k: data[k] for k in
                        ('first_name', 'last_name', 'date_of_birth', 'gender', 'mobile', 'emergency_phone')})
                enrollment = join_morning(request.user, student, data['grade'], data['track'])
                student.mobile, student.emergency_phone = data['mobile'], data['emergency_phone']
                student.save(update_fields=['mobile', 'emergency_phone'])
            messages.success(request, 'تم الالتحاق وحفظ البيانات. ' + ('القاعة: ' + enrollment.hall.name if enrollment.hall_id else 'بانتظار قاعة مناسبة.'))
            return redirect('morning:portal')
        except (ValidationError, IntegrityError) as error:
            form.add_error(None, error if isinstance(error, ValidationError) else 'تعذر التسجيل؛ تحقق من عدم وجود الطالب مسبقاً.')
    year = AcademicYear.objects.filter(is_current=True).first()
    grade_value = form['grade'].value()
    selected_curriculum = MorningCurriculum.objects.filter(grade_id=grade_value, academic_year=year,
        semester=year.semester).prefetch_related('surahs').first() if year and str(grade_value).isdigit() else None
    return show_form(request, form, 'الالتحاق بالمقرأة الصباحية', template_name='morning/register.html',
        student=student, academic_year=year, registration_program=Program.objects.get(pk='morning'),
        selected_curriculum=selected_curriculum,
        grade_stages={str(pk): str(stage) for pk, stage in GradeLevel.objects.values_list('pk', 'stage_id')})


@login_required
def enroll_summer(request, pk):
    student = student_for(request, pk)
    owns_student(request.user, student)
    form = SummerJoinForm(request.POST or None, initial={
        'emergency_phone': student.emergency_phone, 'uses_bus': student.uses_bus,
        'bus_notes': student.bus_notes, 'memorized_surahs': student.memorized_surahs.all()})
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        try:
            enrollment = join_summer(request.user, student, data['memorized_surahs'], data['emergency_phone'], data['uses_bus'], data['bus_notes'])
            messages.success(request, 'تم الالتحاق بالصيفية بنفس ملف الطالب. ' + ('القاعة: ' + enrollment.hall.name if enrollment.hall_id else student.get_status_display()))
            return redirect('morning:portal')
        except ValidationError as error:
            form.add_error(None, error)
    return show_form(request, form, 'استكمال التحاق الصيفية — ' + student.get_full_name(), student=student)


@login_required
def curriculum(request):
    try:
        grade = GradeLevel.objects.get(pk=int(request.GET.get('grade', '0')))
    except (ValueError, GradeLevel.DoesNotExist):
        return JsonResponse({'text': '', 'grades': []})
    year = AcademicYear.objects.filter(is_current=True).first()
    item = MorningCurriculum.objects.filter(grade=grade, academic_year=year, semester=year.semester).first() if year else None
    return JsonResponse({'text': '، '.join(item.surahs.values_list('name_arabic', flat=True)) if item else 'لم يحدد منهج هذا الصف بعد.'})


@staff
def dashboard(request):
    from .dashboard import dashboard_context
    context = dashboard_context(request.user)
    context['rows'] = paginate(request, context['rows'], key='halls_page')
    return render(request, 'morning/dashboard.html', context)


@staff
def hall_select(request, action):
    from .dashboard import dashboard_context
    context = dashboard_context(request.user)
    task = request.GET.get('task', '')
    rows = context['rows']
    if task == 'attendance_pending':
        rows = [r for r in rows if r['has_session'] and r['students'] and not r['att_complete']]
    elif task == 'followup_pending':
        rows = [r for r in rows if r['has_session'] and r['students'] and not r['followup_done']]
    if action not in ('attendance', 'followup', 'evaluation'):
        raise Http404
    context.update({'action': action, 'rows': paginate(request, rows),
        'selection_title': {'attendance': 'حضور الطلاب', 'followup': 'المتابعة اليومية', 'evaluation': 'تقييم الطلاب'}[action]})
    return render(request, 'morning/hall_select.html', context)


@staff
def hall_create(request):
    from .dashboard_views import hall_edit
    return hall_edit(request)


@staff
def hall_day(request, pk):
    hall = get_object_or_404(own_halls(request.user), pk=pk)
    today = timezone.localdate()
    students = Student.all_objects.filter(program_id='morning', hall=hall, status='active')
    program = Program.objects.get(pk='morning')
    study_day = today.strftime('%A').lower() in program.study_days
    if request.method == 'POST':
        enabled('morning')
        profile = hall.morning_profile
        if (not study_day or not profile.academic_year.starts_on <= today <= profile.academic_year.ends_on) and not request.user.is_general_manager:
            raise PermissionDenied('اليوم ليس يوم دراسة. يمكن للمدير تسجيل الاستثناء.')
        action = request.POST.get('action')
        if action not in ('present', 'absent', 'excused', 'depart'):
            raise Http404
        selected = students if request.POST.get('all_hall') == '1' else students.filter(pk__in=request.POST.getlist('students'))
        now = timezone.localtime().time().replace(microsecond=0, tzinfo=None)
        limit = (datetime.combine(today, program.starts_at) + timedelta(minutes=program.late_minutes)).time()
        with transaction.atomic():
            write_gate()
            for student in selected:
                attendance, created = StudentAttendance.all_objects.get_or_create(student=student, program_id='morning', date=today,
                    defaults={'hall': hall, 'status': 'absent', 'recorded_by': request.user})
                if action == 'present' and attendance.arrival_time is None:
                    attendance.arrival_time = now
                    attendance.status = 'late' if now > limit else 'present'
                elif action == 'depart' and attendance.arrival_time and attendance.departure_time is None:
                    attendance.departure_time = now
                elif action in ('absent', 'excused') and attendance.arrival_time is None:
                    attendance.status = action
                attendance.recorded_by = request.user
                attendance.save()
        messages.success(request, 'تم حفظ الحضور بالوقت الفعلي. يسمح بتسجيل المتأخرين.')
        return redirect('morning:hall_day', pk=pk)
    attendance = {a.student_id: a for a in StudentAttendance.all_objects.filter(program_id='morning', hall=hall, date=today)}
    rows = [(s, attendance.get(s.pk)) for s in students]
    return render(request, 'morning/hall_day.html', {'hall': hall, 'rows': paginate(request, rows), 'today': today, 'study_day': study_day})


@staff
@require_POST
def teacher_clock(request):
    enabled('morning')
    if not request.user.is_teacher or not own_halls(request.user).exists():
        raise PermissionDenied
    today = timezone.localdate()
    program = Program.objects.get(pk='morning')
    if today.strftime('%A').lower() not in program.study_days or not own_halls(request.user).filter(
            morning_profile__academic_year__starts_on__lte=today, morning_profile__academic_year__ends_on__gte=today).exists():
        raise PermissionDenied('اليوم خارج أيام الدوام. تسجيل الاستثناء من المدير.')
    action = request.POST.get('action')
    if action not in ('in', 'out'):
        raise Http404
    with transaction.atomic():
        write_gate()
        record, _ = MorningTeacherAttendance.objects.get_or_create(teacher=request.user, date=timezone.localdate(), defaults={'recorded_by': request.user})
        now = timezone.localtime().time().replace(microsecond=0, tzinfo=None)
        if action == 'in' and record.check_in is None:
            record.check_in = now
            program = Program.objects.get(pk='morning')
            record.late_minutes = max(0, int((datetime.combine(record.date, now) - datetime.combine(record.date, program.starts_at)).total_seconds() // 60) - program.late_minutes)
            record.status = 'late' if record.late_minutes else 'present'
        if action == 'out' and record.check_in and record.check_out is None:
            record.check_out = now
        record.save()
    return redirect('morning:dashboard')


@staff
def followup(request, pk):
    hall = get_object_or_404(own_halls(request.user), pk=pk)
    existing = DailyFollowUp.all_objects.filter(program_id='morning', hall=hall, date=timezone.localdate()).first()
    form = DailyFollowUpForm(request.POST or None, instance=existing)
    if request.method == 'POST' and form.is_valid():
        enabled('morning')
        items, errors = parse_media(request.POST, user=request.user)
        if not errors:
            with transaction.atomic():
                item = form.save(commit=False)
                item.program_id, item.hall, item.date, item.created_by = 'morning', hall, timezone.localdate(), request.user
                item.save()
                save_media(item, items)
            messages.success(request, 'تم حفظ المتابعة.')
            return redirect('morning:followup_detail', pk=item.pk)
        for error in errors:
            form.add_error(None, error)
    context = editor_context(existing)
    context['morning_audio_upload'] = True
    return show_form(request, form, 'المتابعة اليومية — ' + hall.name, media_editor=True,
        notice='إضافة أو تعديل واجب اليوم والحفظ المطلوب والوسائط للقاعة.',
        back_url=reverse('morning:followups'), **context)


@staff
def evaluate(request, pk):
    student = student_for(request, pk)
    if student.program_id != 'morning' or student.status != 'active' or not student.hall_id:
        raise Http404
    existing = StudentEvaluation.all_objects.filter(program_id='morning', student=student, date=timezone.localdate()).first()
    if existing and not request.user.is_general_manager and not own_halls(request.user).filter(pk=existing.hall_snapshot_id).exists():
        raise PermissionDenied('التقييم محفوظ لقاعة خارج صلاحياتك. راجع المدير.')
    form = StudentEvaluationForm(request.POST or None, instance=existing)
    if request.method == 'POST' and form.is_valid():
        enabled('morning')
        item = form.save(commit=False)
        item.program_id, item.student, item.date, item.teacher = 'morning', student, timezone.localdate(), request.user
        if existing is None:
            item.hall_snapshot, item.academic_year = student.hall, student.morning_profile.academic_year
        item.save()
        messages.success(request, 'تم حفظ تقييم الطالب.')
        return redirect('morning:evaluate_hall', pk=student.hall_id)
    return show_form(request, form, 'تقييم — ' + student.get_full_name(),
        notice='تقييم اليوم للحفظ والسلوك والالتزام، مع الملاحظات والتميز والحاجة للمتابعة.',
        back_url=reverse('morning:evaluate_hall', args=[student.hall_id]))


@login_required
def history(request, pk):
    enrollment = get_object_or_404(ProgramEnrollment.objects.select_related('student', 'program', 'grade', 'hall', 'academic_year'), pk=pk)
    student = enrollment.student
    user = request.user
    if not (user.is_general_manager or (user.is_parent and student.parent_id == user.pk) or
            (user.is_teacher and enrollment.program_id == 'morning' and enrollment.placements.filter(hall__teacher=user).exists())):
        raise PermissionDenied
    filters = {'program_id': enrollment.program_id, 'student': student, 'date__gte': timezone.localtime(enrollment.started_at).date()}
    if enrollment.ended_at:
        filters['date__lte'] = timezone.localtime(enrollment.ended_at).date()
    placements = enrollment.placements.select_related('hall')
    if user.is_teacher:
        placements = placements.filter(hall__teacher=user)
    followup_filter = Q(pk__in=[])
    for placement in placements:
        rule = Q(hall_id=placement.hall_id, date__gte=placement.starts_on)
        if placement.ends_on:
            rule &= Q(date__lte=placement.ends_on)
        followup_filter |= rule
    certs = IssuedCertificate.all_objects.filter(student=student, program_id=enrollment.program_id, template__is_published=True)
    attendance_qs = StudentAttendance.all_objects.filter(**filters)
    evaluation_qs = StudentEvaluation.all_objects.filter(**filters)
    if user.is_teacher:
        attendance_qs = attendance_qs.filter(hall__teacher=user)
        evaluation_qs = evaluation_qs.filter(hall_snapshot__teacher=user)
        certs = certs.none()
    return render(request, 'morning/history.html', {
        'enrollment': enrollment,
        'attendances': paginate(request, attendance_qs.order_by('-date'), 'attendance_page'),
        'evaluations': paginate(request, evaluation_qs.order_by('-date'), 'evaluation_page'),
        'followups': paginate(request, DailyFollowUp.all_objects.filter(followup_filter, program_id=enrollment.program_id).prefetch_related('media').distinct(), 'followup_page'),
        'certs': paginate(request, certs, 'cert_page'),
    })


@staff
def monthly(request, template_pk=None):
    manager_only(request.user)
    from django import forms
    class MonthlyForm(forms.Form):
        month = forms.DateField(label='الشهر (اليوم الأول)', widget=forms.DateInput(attrs={'type': 'date'}))
        template = forms.ModelChoiceField(label='قالب الشهادة', queryset=CertificateTemplate.all_objects.filter(program_id='morning', monthlycertificatebatch__isnull=True))
        excluded = forms.ModelMultipleChoiceField(label='طلاب مستثنون بقرار المدير', required=False,
            queryset=Student.all_objects.filter(program_enrollments__program_id='morning').distinct())
        reason = forms.CharField(label='سبب الاستثناء', required=False, widget=forms.Textarea)
        def clean(self):
            data = super().clean()
            if data.get('excluded') and not data.get('reason', '').strip():
                self.add_error('reason', 'سبب الاستثناء مطلوب.')
            return data
    selected_template = get_object_or_404(CertificateTemplate.all_objects,
        pk=template_pk, program_id='morning', monthlycertificatebatch__isnull=True) if template_pk else None
    form = MonthlyForm(request.POST or None, initial={'template': selected_template})
    if selected_template:
        form.fields['template'].disabled = True
    form.fields['excluded'].widget = forms.CheckboxSelectMultiple()
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        try:
            with transaction.atomic():
                write_gate()
                if MonthlyAward.objects.filter(batch__month=data['month']).exists():
                    raise ValidationError('صدرت شهادات هذا الشهر بالفعل. لا يمكن تعديل استثناءات دفعة منشورة.')
                MonthlyExclusion.objects.filter(month=data['month']).delete()
                for student in data['excluded']:
                    MonthlyExclusion.objects.create(student=student, month=data['month'], reason=data['reason'], decided_by=request.user)
                count = issue_monthly(request.user, data['month'], data['template'])
            messages.success(request, f'تم إصدار ونشر {count} شهادة شهرية.')
            return redirect('morning:dashboard')
        except ValidationError as error:
            form.add_error(None, error)
    return show_form(request, form, 'الشهادات الشهرية — إدارة المدير العام',
        template_name='morning/monthly_issue.html', t=selected_template,
        monthly_management=True,
        batches=MonthlyCertificateBatch.objects.select_related('template').order_by('-month'),
        certificate_templates=CertificateTemplate.all_objects.filter(program_id='morning', monthlycertificatebatch__isnull=True))


@login_required
def certificate(request, pk):
    from certificates.views import _render_certs
    cert = get_object_or_404(IssuedCertificate.all_objects.select_related('template', 'student'), pk=pk)
    student_for(request, cert.student_id)
    if not request.user.is_general_manager and not (request.user.is_parent and cert.template.is_published):
        raise PermissionDenied
    return _render_certs(request, [cert], cert.template.name,
        back=reverse('morning:certificates:home') if request.user.is_general_manager else reverse('morning:certificates:mine'))


def parent_account(request):
    from django.contrib.auth import login
    from students.forms import ParentRegisterForm
    if request.user.is_authenticated:
        return redirect('morning:portal')
    settings = SiteSettings.get_settings()
    if not settings.morning_enabled or not settings.allow_registration:
        return render(request, 'students/registration_closed.html')
    form = ParentRegisterForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        parent = form.save(commit=False)
        parent.role = User.ROLE_PARENT
        parent.set_password(form.cleaned_data['password'])
        parent.save()
        login(request, parent, backend='accounts.backends.UsernameOrPhoneBackend')
        return redirect('morning:join')
    return show_form(request, form, 'إنشاء حساب ولي أمر للصباحية', template_name='morning/parent_account.html')


@staff
def template_create(request):
    from .certificate_views import create
    return create(request)


@staff
def template_design(request, pk):
    manager_only(request.user)
    from certificates.views import DesignerView
    template = get_object_or_404(CertificateTemplate.all_objects, pk=pk, program_id='morning')
    if hasattr(template, 'monthlycertificatebatch'):
        raise PermissionDenied('التصاميم الصادرة محفوظة تاريخياً. عدل القالب الأساسي فقط.')
    return DesignerView.as_view()(request, pk=pk)


@login_required
def quick_search(request):
    query = request.GET.get('q', '').strip()[:100]
    if request.user.is_parent:
        qs = Student.all_objects.filter(parent=request.user)
    elif request.user.is_general_manager or request.user.is_teacher:
        qs = Student.all_objects.filter(program_id='morning')
    else:
        raise PermissionDenied
    if request.user.is_teacher:
        qs = qs.filter(hall__in=own_halls(request.user))
    from .dashboard import search_students
    rows = []
    if len(query) >= 2:
        for student in search_students(qs, query).select_related('hall', 'morning_profile').prefetch_related('program_enrollments')[:10]:
            url = reverse('morning:student_detail', args=[student.pk]) if hasattr(student, 'morning_profile') else reverse('morning:dashboard')
            if request.user.is_parent:
                enrollment = next((en for en in student.program_enrollments.all() if en.program_id == student.program_id), None)
                url = reverse('morning:history', args=[enrollment.pk]) if enrollment else (
                    reverse('dashboard:student_report', args=[student.pk]) if student.program_id == 'summer' else reverse('morning:portal'))
            rows.append({'name': student.get_full_name(), 'g': student.gender, 'hall': student.hall.name if student.hall else '',
                         'url': url})
    return JsonResponse({'results': rows})


@staff
def reports(request):
    from django import forms
    class FilterForm(forms.Form):
        start = forms.DateField(label='من', required=False, widget=forms.DateInput(attrs={'type': 'date'}))
        end = forms.DateField(label='إلى', required=False, widget=forms.DateInput(attrs={'type': 'date'}))
        hall = forms.ModelChoiceField(label='القاعة', required=False, queryset=own_halls(request.user))
        academic_year = forms.ModelChoiceField(label='العام الدراسي', required=False, queryset=AcademicYear.objects.all())
        def clean(self):
            data = super().clean()
            if data.get('start') and data.get('end') and data['end'] < data['start']:
                self.add_error('end', 'النهاية يجب ألا تسبق البداية.')
            return data
    form = style_form(FilterForm(request.GET))
    attendances = StudentAttendance.all_objects.none()
    teachers = MorningTeacherAttendance.objects.none()
    evaluations = StudentEvaluation.all_objects.none()
    followups = DailyFollowUp.all_objects.none()
    if form.is_valid():
        data = form.cleaned_data
        halls = own_halls(request.user)
        if data.get('hall'):
            halls = halls.filter(pk=data['hall'].pk)
        start, end = data.get('start') or timezone.localdate()-timedelta(days=30), data.get('end') or timezone.localdate()
        year = data.get('academic_year')
        if year:
            start, end = max(start, year.starts_on), min(end, year.ends_on)
        attendances = StudentAttendance.all_objects.filter(program_id='morning', hall__in=halls, date__range=(start, end)).select_related('student', 'hall')
        evaluations = StudentEvaluation.all_objects.filter(program_id='morning', hall_snapshot__in=halls, date__range=(start, end)).select_related('student', 'hall_snapshot')
        followups = DailyFollowUp.all_objects.filter(program_id='morning', hall__in=halls, date__range=(start, end)).select_related('hall')
        teachers = MorningTeacherAttendance.objects.filter(date__range=(start, end)).select_related('teacher')
        if not request.user.is_general_manager:
            teachers = teachers.filter(teacher=request.user)
        elif data.get('hall'):
            teachers = teachers.filter(teacher=data['hall'].teacher)
    counts = attendances.aggregate(total=Count('pk'), present=Count('pk', filter=Q(status__in=['present', 'late'])),
                                   late=Count('pk', filter=Q(status='late')), absent=Count('pk', filter=Q(status='absent')))
    return render(request, 'morning/reports.html', {'form': form, 'counts': counts,
        'attendances': paginate(request, attendances.order_by('-date', 'pk'), 'attendance_page'),
        'teachers': paginate(request, teachers.order_by('-date', 'pk'), 'teacher_page'),
        'evaluations': paginate(request, evaluations.order_by('-date', 'pk'), 'evaluation_page'),
        'followups': paginate(request, followups.order_by('-date', 'pk'), 'followup_page')})


@staff
@require_POST
def assign_pending(request):
    manager_only(request.user)
    enabled('morning')
    from .services import _assign_morning
    with transaction.atomic():
        write_gate()
        students = Student.all_objects.filter(program_id='morning', status='pending', hall__isnull=True)
        assigned = 0
        for student in students.order_by('pk'):
            if hasattr(student, 'morning_profile') and student.morning_profile.academic_year.is_current:
                assigned += bool(_assign_morning(student))
    messages.success(request, f'تم تسكين {assigned} طالب من قائمة الانتظار. لم يتغير الطلاب المسكنون بالفعل.')
    return redirect('morning:dashboard')


@staff
def batch_print(request, pk):
    manager_only(request.user)
    from certificates.views import _render_certs
    batch = get_object_or_404(MonthlyCertificateBatch.objects.select_related('template'), pk=pk)
    certs = IssuedCertificate.all_objects.filter(monthlyaward__batch=batch, program_id='morning').select_related('template', 'student').order_by('hall_name', 'student_name')
    return _render_certs(request, certs, f'شهادات الصباحية {batch.month:%Y-%m}', back=reverse('morning:certificates:home'))

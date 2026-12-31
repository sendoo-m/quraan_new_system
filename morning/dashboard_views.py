"""Morning configuration and administration in the regular RTL dashboard."""
from functools import wraps

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import SiteSettings
from core.pagination import ConfiguredPaginator, paginate
from halls.models import Hall
from students.models import Student
from .dashboard_forms import (AcademicYearForm, CurriculumForm, ExclusionForm, GradeForm,
    HallManagementForm, MorningSettingsForm, PromotionForm, StageForm, StudentManagementForm,
    TeacherAttendanceForm, TrackForm)
from .models import (AcademicYear, EducationStage, GradeLevel, MonthlyAward, MonthlyCertificateBatch,
    MonthlyExclusion, MorningCurriculum, MorningHallProfile, MorningStudentProfile,
    MorningTeacherAttendance, PlacementLog, Program, ProgramEnrollment, PromotionLog, TrackChangeLog)
from .services import (_assign_morning, change_track, manager_only, promote, promotion_plan,
                       sync_enrollment, write_gate)
from .views import own_halls, show_form, staff
from .forms import StyledForm, style_form


def director(fn):
    @login_required
    @wraps(fn)
    def wrapped(request, *args, **kwargs):
        manager_only(request.user)
        return fn(request, *args, **kwargs)
    return wrapped


def bound_data(request):
    return request.POST if request.method == 'POST' else None


def editor(request, model, form_class, title, destination, pk=None, initial=None, **context):
    instance = get_object_or_404(model, pk=pk) if pk else None
    form = form_class(bound_data(request), instance=instance, initial=initial or {})
    if request.method == 'POST':
        try:
            with transaction.atomic():
                write_gate()
                if form.is_valid():
                    form.save()
                    messages.success(request, 'تم حفظ البيانات بنجاح.')
                    return redirect(destination)
        except IntegrityError:
            form.add_error(None, 'هذه البيانات مسجلة بالفعل. راجع القيم وأعد المحاولة.')
    return show_form(request, form, title, back_url=reverse(destination), **context)


def list_page(request, title, headers, rows, add_name=None, **context):
    return render(request, 'morning/manage_list.html', {'title': title, 'headers': headers,
        'rows': paginate(request, rows), 'add_url': reverse(add_name) if add_name else '', **context})


class AcademicFilter(StyledForm):
    q = forms.CharField(label='بحث', required=False, widget=forms.TextInput(attrs={'placeholder': 'الاسم أو رقم الهاتف'}))
    academic_year = forms.ModelChoiceField(label='العام الدراسي', required=False, queryset=AcademicYear.objects.all())
    stage = forms.ModelChoiceField(label='المرحلة', required=False, queryset=EducationStage.objects.all())


class StudentFilter(AcademicFilter):
    status = forms.ChoiceField(label='الحالة', required=False, choices=[('', 'كل الحالات')] + Student.STATUS_CHOICES)
    current_program = forms.ChoiceField(label='البرنامج الحالي', required=False,
        choices=[('', 'كل البرامج'), ('morning', 'الصباحية'), ('summer', 'الصيفية')])
    hall = forms.ModelChoiceField(label='القاعة', required=False, queryset=Hall.all_objects.none())
    task = forms.ChoiceField(label='مهام اليوم', required=False, choices=[('', 'كل الطلاب'),
        ('not_evaluated', 'لم يقيموا اليوم'), ('attendance_pending', 'لم يسجل حضورهم اليوم')])

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['hall'].queryset = own_halls(user)


class HallFilter(AcademicFilter):
    active = forms.ChoiceField(label='الحالة', required=False,
        choices=[('', 'كل القاعات'), ('1', 'نشطة'), ('0', 'غير نشطة')])


@director
def settings_home(request):
    program = Program.objects.get(pk='morning')
    settings = SiteSettings.get_settings()
    form = MorningSettingsForm(bound_data(request), instance=program,
        initial={'morning_enabled': settings.morning_enabled})
    style_form(form)
    if request.method == 'POST':
        with transaction.atomic():
            write_gate()
            if form.is_valid():
                form.save()
                settings.morning_enabled = form.cleaned_data['morning_enabled']
                settings.updated_by = request.user
                settings.save(update_fields=['morning_enabled', 'updated_by', 'updated_at'])
                messages.success(request, 'تم حفظ أيام ومواعيد وإعدادات الصباحية.')
                return redirect('morning:settings')
    current = AcademicYear.objects.filter(is_current=True).first()
    return render(request, 'morning/settings.html', {'form': form, 'current_year': current,
        'program_enabled': settings.morning_enabled, 'year_count': AcademicYear.objects.count(),
        'stage_count': EducationStage.objects.count(), 'grade_count': GradeLevel.objects.count(),
        'curriculum_count': MorningCurriculum.objects.count(),
        'hall_count': Hall.all_objects.filter(program_id='morning').count()})


@director
def years(request):
    rows = [{'cells': [year.name, year.starts_on, year.ends_on, f'الفصل {year.semester}', 'الحالي' if year.is_current else '—'],
             'edit_url': reverse('morning:year_edit', args=[year.pk]),
             'activate_url': '' if year.is_current else reverse('morning:year_activate', args=[year.pk])}
            for year in AcademicYear.objects.all()]
    return list_page(request, 'الأعوام الدراسية', ['العام', 'بداية الدراسة', 'نهاية الدراسة', 'الفصل', 'الحالة'], rows, 'morning:year_create',
        description='تحديد العام الحالي لا ينقل الطلاب بين الصفوف. استخدم معاينة الترقية بعد نهاية العام.')


@director
def year_edit(request, pk=None):
    return editor(request, AcademicYear, AcademicYearForm, 'تعديل العام الدراسي' if pk else 'إضافة عام دراسي', 'morning:years', pk)


@director
@require_POST
def year_activate(request, pk):
    with transaction.atomic():
        write_gate()
        year = get_object_or_404(AcademicYear, pk=pk)
        AcademicYear.objects.filter(is_current=True).exclude(pk=pk).update(is_current=False)
        AcademicYear.objects.filter(pk=pk).update(is_current=True)
    messages.success(request, f'تم تحديد {year.name} عاماً حالياً للصباحية.')
    return redirect('morning:years')


@director
def stages(request):
    qs = EducationStage.objects.annotate(n=Count('grades'))
    rows = [{'cells': [stage.name, stage.order, stage.n], 'edit_url': reverse('morning:stage_edit', args=[stage.pk])} for stage in qs]
    return list_page(request, 'المراحل التعليمية', ['المرحلة', 'الترتيب', 'عدد الصفوف'], rows, 'morning:stage_create')


@director
def stage_edit(request, pk=None):
    return editor(request, EducationStage, StageForm, 'تعديل المرحلة' if pk else 'إضافة مرحلة', 'morning:stages', pk)


@director
def grades(request):
    form = AcademicFilter(request.GET)
    qs = GradeLevel.objects.select_related('stage', 'next_grade__stage')
    if form.is_valid():
        if form.cleaned_data['stage']:
            qs = qs.filter(stage=form.cleaned_data['stage'])
        if form.cleaned_data['q']:
            qs = qs.filter(name__icontains=form.cleaned_data['q'])
    else:
        qs = qs.none()
    rows = [{'cells': [grade.stage.name, grade.name, grade.order,
                str(grade.next_grade) if grade.next_grade_id else '—', 'نعم — يؤرشف الطالب بعده' if grade.is_final else 'لا'],
             'edit_url': reverse('morning:grade_edit', args=[grade.pk])} for grade in qs]
    return list_page(request, 'الصفوف وتسلسل الترقية', ['المرحلة', 'الصف', 'الترتيب', 'الصف التالي', 'صف نهائي'], rows,
        'morning:grade_create', filter_form=form,
        description='راجع تسلسل الصفوف قبل الترقية. يحتفظ النظام بالطلاب والسجلات عند الوصول إلى الصف النهائي.')


@director
def grade_edit(request, pk=None):
    return editor(request, GradeLevel, GradeForm, 'تعديل الصف' if pk else 'إضافة صف', 'morning:grades', pk)


@director
def curricula(request):
    form = AcademicFilter(request.GET)
    qs = MorningCurriculum.objects.select_related('academic_year', 'grade__stage').prefetch_related('surahs')
    if form.is_valid():
        data = form.cleaned_data
        if data['academic_year']:
            qs = qs.filter(academic_year=data['academic_year'])
        if data['stage']:
            qs = qs.filter(grade__stage=data['stage'])
        if data['q']:
            qs = qs.filter(Q(grade__name__icontains=data['q']) | Q(notes__icontains=data['q']))
    else:
        qs = qs.none()
    qs = qs.order_by('-academic_year__starts_on', 'grade__stage__order', 'grade__order', 'semester')
    page = paginate(request, qs)
    rows = []
    for item in page:
        surahs = list(item.surahs.all())
        text = '، '.join(s.name_arabic for s in surahs[:5])
        if len(surahs) > 5:
            text += f' … ({len(surahs)} سورة)'
        rows.append({'cells': [item.academic_year.name, str(item.grade), f'الفصل {item.semester}', text or 'لم تحدد سور', item.notes],
                     'edit_url': reverse('morning:curriculum_edit', args=[item.pk])})
    return render(request, 'morning/manage_list.html', {'title': 'المناهج الدراسية', 'headers': ['العام', 'الصف', 'الفصل', 'السور المقررة', 'ملاحظات'],
        'rows': rows, 'filter_form': form, 'add_url': reverse('morning:curriculum_create')})


@director
def curriculum_edit(request, pk=None):
    year = AcademicYear.objects.filter(is_current=True).first()
    return editor(request, MorningCurriculum, CurriculumForm, 'تعديل المنهج' if pk else 'إضافة منهج', 'morning:curricula', pk,
        initial={'academic_year': year, 'semester': year.semester if year else 1}, surah_picker=True)


@staff
def halls(request):
    qs = own_halls(request.user).select_related('teacher', 'morning_profile__grade__stage', 'morning_profile__academic_year')
    form = HallFilter(request.GET)
    if form.is_valid():
        data = form.cleaned_data
        if data['academic_year']:
            qs = qs.filter(morning_profile__academic_year=data['academic_year'])
        if data['stage']:
            qs = qs.filter(morning_profile__grade__stage=data['stage'])
        if data['q']:
            qs = qs.filter(Q(name__icontains=data['q']) | Q(teacher__first_name__icontains=data['q']))
        if data['active']:
            qs = qs.filter(is_active=data['active'] == '1')
    else:
        qs = qs.none()
    qs = qs.annotate(occupied=Count('students', filter=Q(students__program_id='morning', students__status='active')))
    total = qs.count()
    active = qs.filter(is_active=True).count()
    return render(request, 'morning/halls.html', {'halls': paginate(request, qs.order_by('name', 'pk')),
        'filter_form': form, 'total': total, 'active': active})


@staff
def hall_detail(request, pk):
    from .models import WEEKDAYS
    hall = get_object_or_404(own_halls(request.user).select_related('teacher',
        'morning_profile__grade__stage', 'morning_profile__academic_year'), pk=pk)
    program = Program.objects.get(pk='morning')
    profile = hall.morning_profile
    curriculum = MorningCurriculum.objects.filter(grade=profile.grade, academic_year=profile.academic_year,
        semester=profile.academic_year.semester).prefetch_related('surahs').first()
    students = Student.all_objects.filter(program_id='morning', hall=hall, status='active').select_related('parent')
    return render(request, 'morning/hall_detail.html', {'hall': hall, 'profile': profile, 'program': program,
        'study_days': [label for code, label in WEEKDAYS if code in program.study_days], 'curriculum': curriculum,
        'students': paginate(request, students.order_by('first_name', 'pk'))})


@director
def hall_edit(request, pk=None):
    hall = get_object_or_404(Hall.all_objects.select_related('morning_profile__grade'), pk=pk, program_id='morning') if pk else None
    form = HallManagementForm(bound_data(request), instance=hall)
    if request.method == 'POST':
        try:
            with transaction.atomic():
                write_gate()
                if hall:
                    hall = get_object_or_404(Hall.all_objects.select_related('morning_profile__grade'), pk=pk, program_id='morning')
                form = HallManagementForm(request.POST, instance=hall)
                if form.is_valid():
                    form.save()
                    messages.success(request, 'تم حفظ القاعة الصباحية.')
                    return redirect('morning:halls')
        except (ValidationError, IntegrityError) as error:
            form.add_error(None, error if isinstance(error, ValidationError) else 'تعذر الحفظ. راجع بيانات القاعة.')
    return show_form(request, form, 'تعديل القاعة — ' + hall.name if hall else 'إضافة قاعة صباحية',
        template_name='morning/hall_form.html', action='تعديل' if hall else 'إضافة',
        back_url=reverse('morning:halls'), grade_stage_filter=True)


def profile_queryset(user):
    qs = MorningStudentProfile.objects.select_related('student__parent', 'student__program', 'student__hall', 'grade__stage', 'academic_year')
    if not user.is_general_manager:
        qs = qs.filter(student__program_id='morning', student__hall__in=own_halls(user))
    return qs


@staff
def students(request):
    form = StudentFilter(request.GET, user=request.user)
    qs = profile_queryset(request.user)
    if form.is_valid():
        data = form.cleaned_data
        if data['academic_year']:
            qs = qs.filter(academic_year=data['academic_year'])
        if data['stage']:
            qs = qs.filter(grade__stage=data['stage'])
        if data['q']:
            from .dashboard import search_students
            qs = qs.filter(student__in=search_students(Student.all_objects.all(), data['q']).values('pk'))
        if data['status']:
            qs = qs.filter(student__status=data['status'])
        if data['current_program']:
            qs = qs.filter(student__program_id=data['current_program'])
        if data['hall']:
            qs = qs.filter(student__hall=data['hall'])
        if data['task']:
            from .dashboard import task_students
            qs = qs.filter(student__in=task_students(request.user, data['task']).values('pk'))
    else:
        qs = qs.none()
    return render(request, 'morning/students.html', {'profiles': paginate(request, qs.order_by('student__first_name', 'pk')),
        'filter_form': form, 'evaluation_button_label': 'تقييم اليوم'})


@staff
def student_detail(request, pk):
    profile = get_object_or_404(profile_queryset(request.user), student_id=pk)
    enrollments = ProgramEnrollment.objects.filter(student_id=pk, program_id='morning').select_related('academic_year', 'grade__stage', 'hall')
    tracks = TrackChangeLog.objects.filter(student_id=pk).select_related('actor', 'old_hall', 'new_hall').order_by('-created_at')
    return render(request, 'morning/student_detail.html', {'profile': profile,
        'enrollments': paginate(request, enrollments, 'enrollment_page'),
        'track_logs': paginate(request, tracks, 'track_page'),
        'promotion_logs': paginate(request, PromotionLog.objects.filter(student_id=pk).select_related('from_year', 'to_year', 'old_grade__stage', 'new_grade__stage').order_by('-created_at'), 'promotion_page')})


@director
def student_edit(request, pk):
    profile = get_object_or_404(profile_queryset(request.user), student_id=pk, student__program_id='morning')
    form = StudentManagementForm(bound_data(request), instance=profile.student)
    if request.method == 'POST':
        try:
            with transaction.atomic():
                write_gate()
                profile = get_object_or_404(profile_queryset(request.user), student_id=pk, student__program_id='morning')
                form = StudentManagementForm(request.POST, instance=profile.student)
                if form.is_valid():
                    form.save()
                    messages.success(request, 'تم تحديث ملف الطالب دون تغيير مساره أو صفه.')
                    return redirect('morning:student_detail', pk=pk)
        except IntegrityError:
            form.add_error(None, 'يوجد ملف آخر بهذه البيانات لدى ولي الأمر.')
    return show_form(request, form, 'تعديل بيانات ' + profile.student.get_full_name(),
        back_url=reverse('morning:student_detail', args=[pk]))


@director
def student_track(request, pk):
    profile = get_object_or_404(profile_queryset(request.user), student_id=pk, student__program_id='morning', graduated_at__isnull=True)
    form = TrackForm(bound_data(request), initial={'track': profile.track})
    if request.method == 'POST' and form.is_valid():
        try:
            change_track(request.user, profile.student, form.cleaned_data['track'], form.cleaned_data['reason'])
            messages.success(request, 'تم تغيير المسار وإعادة التسكين وحفظ سجل النقل.')
            return redirect('morning:student_detail', pk=pk)
        except ValidationError as error:
            form.add_error(None, error)
    return show_form(request, form, 'تغيير المسار — ' + profile.student.get_full_name(),
        back_url=reverse('morning:student_detail', args=[pk]),
        notice='قرار المدير يعيد تسكين الطالب تلقائياً مع حفظ سبب النقل والقاعة السابقة والجديدة.')


@director
@require_POST
def student_bulk(request):
    action = request.POST.get('action')
    if action not in ('assign', 'activate', 'deactivate'):
        raise Http404
    ids = [v for v in request.POST.getlist('students') if v.isascii() and v.isdigit()]
    with transaction.atomic():
        write_gate()
        qs = Student.all_objects.filter(pk__in=ids, program_id='morning', morning_profile__graduated_at__isnull=True,
            morning_profile__isnull=False, status__in=['active', 'inactive', 'pending', 'rejected'])
        if qs.count() > 1000:
            messages.error(request, 'حدد 1000 طالب أو أقل في العملية الواحدة.')
            return redirect('morning:students')
        changed = 0
        for student in qs.order_by('pk'):
            if action == 'deactivate':
                if student.status == 'inactive':
                    continue
                student.status = 'inactive'
                student.save(update_fields=['status'])
                sync_enrollment(student)
            elif action == 'assign':
                if student.hall_id or student.status not in ('pending', 'rejected'):
                    continue
                _assign_morning(student)
            else:
                if student.status == 'active':
                    continue
                _assign_morning(student)
            changed += 1
    messages.success(request, f'تم تنفيذ الإجراء على {changed} طالب. الطلاب غير المؤهلين للإجراء لم يتغيروا.')
    return redirect('morning:students')


def promotion_snapshot(source, target):
    rows = promotion_plan(source, target)
    enrollment_status = dict(ProgramEnrollment.objects.filter(program_id='morning', academic_year=source).values_list('student_id', 'status'))
    rows = [row for row in rows if enrollment_status.get(row.student_id) != 'withdrawn']
    payload = {'source': source.pk, 'target': target.pk, 'dates': [str(source.ends_on), str(target.starts_on), str(target.ends_on)],
        'students': [[row.student_id, row.grade_id, row.grade.next_grade_id, row.grade.is_final,
            row.track, row.student.program_id, row.student.status, row.student.hall_id, enrollment_status.get(row.student_id)] for row in rows]}
    return rows, payload


@director
def promotions(request):
    form = PromotionForm(bound_data(request))
    rows, token = None, ''
    if request.method == 'POST' and form.is_valid():
        source, target = form.cleaned_data['from_year'], form.cleaned_data['to_year']
        try:
            if request.POST.get('action') == 'execute':
                with transaction.atomic():
                    write_gate()
                    rows, payload = promotion_snapshot(source, target)
                    supplied = signing.loads(request.POST.get('preview_token', ''), salt='morning.promotion', max_age=900)
                    if supplied != payload:
                        raise ValidationError('تغيرت بيانات الخطة. أعد المعاينة قبل التنفيذ.')
                    count = promote(source, target)
                messages.success(request, f'اكتملت ترقية أو أرشفة {count} طالب مع الاحتفاظ بالسجلات.')
                return redirect('morning:promotions')
            else:
                rows, payload = promotion_snapshot(source, target)
                token = signing.dumps(payload, salt='morning.promotion', compress=True)
        except (ValidationError, signing.BadSignature) as error:
            rows = None
            form.add_error(None, error if isinstance(error, ValidationError) else 'انتهت صلاحية المعاينة أو تغير طلبها. أعد المعاينة.')
    plan_page = ConfiguredPaginator(rows).get_page(request.POST.get('preview_page', 1)) if rows is not None else None
    return render(request, 'morning/promotions.html', {'form': form, 'plan': rows, 'preview_token': token,
        'plan_page': plan_page, 'plan_count': len(rows) if rows is not None else 0,
        'logs': paginate(request, PromotionLog.objects.select_related('student', 'from_year', 'to_year', 'old_grade__stage', 'new_grade__stage').order_by('-created_at'), 'log_page')})


@director
def exclusions(request):
    qs = MonthlyExclusion.objects.select_related('student', 'decided_by').order_by('-month', 'student__first_name')
    rows = [{'cells': [item.month, item.student.get_full_name(), item.reason, item.decided_by.get_full_name()],
             'edit_url': reverse('morning:exclusion_edit', args=[item.pk]),
             'remove_url': reverse('morning:exclusion_remove', args=[item.pk]) if not MonthlyCertificateBatch.objects.filter(month=item.month).exists() else ''} for item in qs]
    return list_page(request, 'استثناءات الشهادات الشهرية', ['الشهر', 'الطالب', 'السبب', 'قرار المدير'], rows, 'morning:exclusion_create',
        description='يمكن تجهيز الاستثناءات قبل نهاية الشهر. الدفعات التي صدرت شهاداتها محفوظة ولا تقبل تغيير الاستثناءات.')


@director
def exclusion_edit(request, pk=None):
    if pk is None and (request.method == 'GET' or request.POST.get('bulk') == '1'):
        from .certificate_workflow import bulk_exclusions
        return bulk_exclusions(request)
    instance = get_object_or_404(MonthlyExclusion, pk=pk) if pk else None
    form = ExclusionForm(bound_data(request), instance=instance)
    if request.method == 'POST':
        with transaction.atomic():
            write_gate()
            if form.is_valid():
                month = form.cleaned_data['month']
                if MonthlyCertificateBatch.objects.filter(month=month).exists():
                    form.add_error(None, 'صدرت دفعة هذا الشهر؛ لا يمكن تعديل استثناءاتها.')
                else:
                    item = form.save(commit=False)
                    item.decided_by = request.user
                    item.save()
                    messages.success(request, 'تم حفظ استثناء الطالب بقرار المدير.')
                    return redirect('morning:exclusions')
    return show_form(request, form, 'تعديل الاستثناء' if pk else 'إضافة استثناء للشهادات', back_url=reverse('morning:exclusions'))


@director
@require_POST
def exclusion_remove(request, pk):
    with transaction.atomic():
        write_gate()
        item = get_object_or_404(MonthlyExclusion, pk=pk)
        if MonthlyCertificateBatch.objects.filter(month=item.month).exists():
            messages.error(request, 'لا يمكن إلغاء استثناء بعد إصدار شهادات الشهر.')
        else:
            item.delete()
            messages.success(request, 'تم إلغاء الاستثناء قبل إصدار الشهادات.')
    return redirect('morning:exclusions')


@staff
def teacher_attendance(request):
    qs = MorningTeacherAttendance.objects.select_related('teacher', 'recorded_by').order_by('-date', 'teacher__first_name')
    if not request.user.is_general_manager:
        qs = qs.filter(teacher=request.user)
    return render(request, 'morning/teacher_attendance.html', {'records': paginate(request, qs)})


@director
def teacher_attendance_edit(request, pk=None):
    instance = get_object_or_404(MorningTeacherAttendance, pk=pk) if pk else None
    form = TeacherAttendanceForm(bound_data(request), instance=instance, initial={'date': timezone.localdate()})
    if request.method == 'POST':
        try:
            with transaction.atomic():
                write_gate()
                if form.is_valid():
                    record = form.save(commit=False)
                    record.recorded_by = request.user
                    record.save()
                    messages.success(request, 'تم اعتماد سجل حضور المعلم بقرار المدير.')
                    return redirect('morning:teacher_attendance')
        except IntegrityError:
            form.add_error(None, 'يوجد سجل لهذا المعلم في هذا اليوم؛ عدل السجل الموجود.')
    return show_form(request, form, 'اعتماد حضور المعلم' if pk else 'تسجيل حضور أو استثناء لمعلم',
        back_url=reverse('morning:teacher_attendance'), notice='اعتماد وتعديل الأوقات والحالة من اختصاص المدير العام فقط.')


@director
def logs(request):
    kind = request.GET.get('kind', 'tracks')
    choices = [('tracks', 'تغيير المسار'), ('enrollments', 'المشاركات'), ('placements', 'التسكين')]
    if kind == 'enrollments':
        qs = ProgramEnrollment.objects.filter(program_id='morning').select_related('student', 'academic_year', 'hall').order_by('-started_at')
        headers = ['الطالب', 'الفترة', 'القاعة', 'الحالة', 'بدأت', 'انتهت']
        rows = [{'cells': [en.student.get_full_name(), en.display_period, en.hall.name if en.hall else '—',
                 dict(Student.STATUS_CHOICES).get(en.status, en.status), en.started_at, en.ended_at or 'مستمرة'],
                 'view_url': reverse('morning:history', args=[en.pk])} for en in paginate(request, qs)]
    elif kind == 'placements':
        qs = PlacementLog.objects.filter(enrollment__program_id='morning').select_related('enrollment__student', 'hall').order_by('-starts_on', '-pk')
        headers = ['الطالب', 'القاعة', 'من', 'إلى']
        rows = [{'cells': [p.enrollment.student.get_full_name(), p.hall.name if p.hall else '—', p.starts_on, p.ends_on or 'مستمرة'],
                 'view_url': reverse('morning:history', args=[p.enrollment_id])} for p in paginate(request, qs)]
    else:
        kind = 'tracks'
        qs = TrackChangeLog.objects.select_related('student', 'actor', 'old_hall', 'new_hall').order_by('-created_at')
        labels = dict(TrackForm.base_fields['track'].choices)
        headers = ['الطالب', 'المسار السابق', 'المسار الجديد', 'القاعة السابقة', 'القاعة الجديدة', 'السبب', 'المدير', 'التاريخ']
        rows = [{'cells': [log.student.get_full_name(), labels.get(log.old_track, log.old_track), labels.get(log.new_track, log.new_track),
                 log.old_hall.name if log.old_hall else '—', log.new_hall.name if log.new_hall else 'بانتظار التسكين', log.reason,
                 log.actor.get_full_name(), log.created_at], 'view_url': reverse('morning:student_detail', args=[log.student_id])} for log in paginate(request, qs)]
    return render(request, 'morning/manage_list.html', {'title': 'سجلات الصباحية', 'headers': headers, 'rows': rows,
        'log_choices': choices, 'log_kind': kind, 'description': 'سجلات للقراءة والمراجعة، دون حذف التاريخ أو تعديله.'})

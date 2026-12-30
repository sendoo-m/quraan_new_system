"""Role-scoped dashboard data and links for the morning program."""
from urllib.parse import urlencode

from django.db.models import Count, F, Max, Q
from django.db.models.functions import Concat
from django.db.models import Value
from django.urls import reverse
from django.utils import timezone

from accounts.today import greeting
from accounts.models import SiteSettings
from attendance.models import StudentAttendance
from evaluations.models import DailyFollowUp, StudentEvaluation
from halls.models import Hall
from students.models import Student
from .models import AcademicYear, Program, MorningTeacherAttendance


def link(name, **query):
    return reverse(name) + ('?' + urlencode(query) if query else '')


def halls_for(user):
    qs = Hall.all_objects.filter(program_id='morning')
    if user.is_general_manager:
        return qs
    if user.is_teacher:
        return qs.filter(teacher=user)
    return qs.none()


def students_for(user):
    qs = Student.all_objects.filter(program_id='morning')
    if user.is_general_manager:
        return qs
    if user.is_teacher:
        return qs.filter(hall__in=halls_for(user))
    return qs.none()


def scheduled_halls(user, today=None):
    today = today or timezone.localdate()
    program = Program.objects.get(pk='morning')
    qs = halls_for(user).filter(is_active=True, morning_profile__academic_year__starts_on__lte=today,
                               morning_profile__academic_year__ends_on__gte=today)
    return qs if today.strftime('%A').lower() in program.study_days else qs.none()


def task_students(user, task, today=None):
    today = today or timezone.localdate()
    qs = students_for(user).filter(status='active', hall__in=scheduled_halls(user, today))
    if task == 'not_evaluated':
        done = StudentEvaluation.all_objects.filter(program_id='morning', date=today).values('student_id')
    elif task == 'attendance_pending':
        done = StudentAttendance.all_objects.filter(program_id='morning', date=today,
            hall_id=F('student__hall_id')).values('student_id')
    else:
        return qs.none()
    return qs.exclude(pk__in=done)


def search_students(qs, query):
    qs = qs.annotate(search_name=Concat('first_name', Value(' '), 'last_name'))
    for word in query.split()[:8]:
        qs = qs.filter(Q(search_name__icontains=word) | Q(parent__phone__icontains=word)
            | Q(mobile__icontains=word) | Q(hall__name__icontains=word))
    return qs


def quick_actions(user):
    def action(label, icon, name, *args):
        return {'label': label, 'icon': icon, 'url': reverse(name, args=args), 'badge': None}
    if user.is_parent:
        settings = SiteSettings.get_settings()
        actions = []
        if settings.allow_registration and settings.morning_enabled:
            actions.append(action('تسجيل ابن بالصباحية', 'bi-person-plus', 'morning:join'))
        if settings.allow_registration and settings.summer_enabled:
            actions.append(action('تسجيل ابن بالصيفية', 'bi-person-plus', 'students:register'))
        actions += [action('شهادات الصباحية', 'bi-award', 'morning:certificates:mine'),
                    action('بياناتي', 'bi-person-gear', 'dashboard:parent_profile')]
        return actions
    if user.is_general_manager:
        return [action('تسجيل طالب بالصباحية', 'bi-person-plus', 'morning:join'),
                action('حضور الطلاب', 'bi-check2-square', 'morning:attendance_select'),
                action('المتابعة اليومية', 'bi-journal-plus', 'morning:followup_select'),
                action('تقييم الطلاب', 'bi-star-half', 'morning:evaluation_select'),
                action('إضافة قاعة', 'bi-building-add', 'morning:hall_create'),
                action('حضور المعلمين', 'bi-person-check', 'morning:teacher_attendance'),
                action('إصدار الشهادات', 'bi-award', 'morning:monthly')]
    if user.is_teacher:
        clock = action('حضوري وانصرافي', 'bi-person-check', 'morning:dashboard')
        clock['url'] += '#teacher-clock'
        return [action('حضور طلابي', 'bi-check2-square', 'morning:attendance_select'),
                action('متابعة اليوم', 'bi-journal-plus', 'morning:followup_select'),
                action('تقييم طلابي', 'bi-star-half', 'morning:evaluation_select'),
                clock]
    return []


def dashboard_context(user):
    today = timezone.localdate()
    program = Program.objects.get(pk='morning')
    halls = halls_for(user).filter(is_active=True).select_related('teacher', 'morning_profile__academic_year')
    scope = students_for(user)
    active = scope.filter(status='active')
    scheduled = set(scheduled_halls(user, today).values_list('pk', flat=True))
    counts = dict(active.values_list('hall_id').annotate(n=Count('pk')))
    attendance = StudentAttendance.all_objects.filter(program_id='morning', date=today,
        hall__in=halls_for(user), student__in=active, hall_id=F('student__hall_id'))
    att_counts = {row['hall_id']: row for row in attendance.values('hall_id').annotate(
        done=Count('pk'), present=Count('pk', filter=Q(status__in=['present', 'late'])))}
    followups = set(DailyFollowUp.all_objects.filter(program_id='morning', date=today, hall__in=halls).values_list('hall_id', flat=True))
    evals = dict(StudentEvaluation.all_objects.filter(program_id='morning', date=today,
        student__in=active).values_list('student__hall_id').annotate(n=Count('pk')))
    rows = []
    for hall in halls:
        n = counts.get(hall.pk, 0)
        att = att_counts.get(hall.pk, {})
        rows.append({'hall': hall, 'students': n, 'has_session': hall.pk in scheduled,
            'first_time': program.starts_at, 'att_done': att.get('done', 0),
            'att_complete': n > 0 and att.get('done', 0) >= n, 'present': att.get('present', 0),
            'followup_done': hall.pk in followups, 'eval_done': evals.get(hall.pk, 0),
            'fill': min(100, round(n * 100 / hall.max_students)) if hall.max_students else 0,
            'attendance_url': reverse('morning:hall_day', args=[hall.pk]),
            'followup_url': reverse('morning:followup', args=[hall.pk]),
            'evaluation_url': reverse('morning:evaluate_hall', args=[hall.pk]),
            'detail_url': reverse('morning:hall_detail', args=[hall.pk])})
    rows.sort(key=lambda r: (not r['has_session'], r['att_complete'] and r['followup_done'], r['hall'].name))
    present = attendance.filter(status__in=['present', 'late']).count()
    expected = active.filter(hall_id__in=scheduled).count()
    denominator = max(expected, attendance.values('student_id').distinct().count())
    rate = round(present * 100 / denominator) if denominator else 0
    summary = {'halls': len(rows), 'students': active.count(), 'present': present,
        'att_pending': sum(r['has_session'] and r['students'] > 0 and not r['att_complete'] for r in rows),
        'fu_pending': sum(r['has_session'] and r['students'] > 0 and not r['followup_done'] for r in rows)}
    remaining = task_students(user, 'not_evaluated', today).select_related('hall')
    pending = scope.filter(status='pending').count()
    attendance_url = link('morning:reports', start=today, end=today)
    kpis = []
    def kpi(value, label, icon, tone, url):
        return {'value': value, 'label': label, 'icon': icon, 'tone': tone, 'url': url}
    if user.is_general_manager:
        kpis = [kpi(summary['students'], 'طالب نشط', 'bi-mortarboard', 'ic-teal', link('morning:students', status='active', current_program='morning')),
            kpi(pending, 'ينتظر التسكين', 'bi-hourglass-split', 'ic-gold', link('morning:students', status='pending', current_program='morning')),
            kpi(f'{rate}%', f'حضور اليوم ({present} طالب)', 'bi-graph-up-arrow', 'ic-blue', attendance_url),
            kpi(summary['halls'], 'قاعة نشطة', 'bi-building', 'ic-violet', link('morning:halls', active=1))]
    else:
        kpis = [kpi(summary['halls'], 'قاعاتي النشطة', 'bi-door-open', 'ic-teal', link('morning:halls', active=1)),
            kpi(summary['students'], 'طلابي النشطون', 'bi-people', 'ic-blue', link('morning:students', status='active', current_program='morning')),
            kpi(remaining.count(), 'لم يقيموا اليوم', 'bi-star-half', 'ic-gold', link('morning:students', task='not_evaluated')),
            kpi(f'{rate}%', 'حضور طلابي اليوم', 'bi-graph-up-arrow', 'ic-green', attendance_url)]
    alerts = []
    if user.is_general_manager and pending:
        alerts.append(('bi-hourglass-split', 'ic-gold', f'{pending} طالب ينتظر التسكين', 'راجع ملفات الطلاب والقاعات المتاحة', link('morning:students', status='pending', current_program='morning')))
    if summary['att_pending']:
        alerts.append(('bi-check2-square', 'ic-blue', f'{summary["att_pending"]} قاعة لم يكتمل حضورها', 'افتح القاعات المطلوب تسجيل حضورها', link('morning:attendance_select', task='attendance_pending')))
    if summary['fu_pending']:
        alerts.append(('bi-journal-plus', 'ic-violet', f'{summary["fu_pending"]} قاعة تحتاج متابعة يومية', 'أضف واجب اليوم والحفظ والتسجيلات', link('morning:followup_select', task='followup_pending')))
    if remaining.exists():
        alerts.append(('bi-star-half', 'ic-gold', f'{remaining.count()} طالب ينتظر التقييم', 'تقييم الحفظ والسلوك والالتزام', link('morning:students', task='not_evaluated')))
    if user.is_general_manager and not AcademicYear.objects.filter(is_current=True, ends_on__gte=today).exists():
        alerts.append(('bi-calendar3', 'ic-rose', 'راجع إعداد العام الدراسي', 'حدد العام الحالي أو راجع الترقية بعد انتهاء الدراسة', reverse('morning:years')))
    greet, icon = greeting()
    recent = scope.exclude(status='withdrawn').annotate(joined_at=Max('program_enrollments__started_at',
        filter=Q(program_enrollments__program_id='morning'))).select_related('hall').order_by('-joined_at', '-pk')[:6]
    return {'today': today, 'program': program, 'rows': rows, 'summary': summary, 'kpis': kpis,
        'alerts': alerts, 'shortcuts': quick_actions(user), 'greet': greet, 'greet_icon': icon,
        'hero_stats': [(summary['students'], 'طالب نشط', link('morning:students', status='active', current_program='morning')),
            (summary['halls'], 'قاعة', link('morning:halls', active=1)), (f'{rate}%', 'حضور اليوم', attendance_url)],
        'not_evaluated_today': remaining, 'not_evaluated_count': remaining.count(),
        'recent_students': recent, 'pending': pending, 'active': summary['students'], 'total': scope.count(),
        'is_study_day': bool(scheduled), 'teacher_attendance': MorningTeacherAttendance.objects.filter(teacher=user, date=today).first()}

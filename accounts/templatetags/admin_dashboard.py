from datetime import date, timedelta

from django import template
from django.db.models import Count, Q

register = template.Library()


@register.simple_tag
def admin_dashboard_stats():
    """Numbers for the admin home page."""
    from accounts.models import User
    from attendance.models import StudentAttendance
    from certificates.models import IssuedCertificate
    from evaluations.models import DailyFollowUp, StudentEvaluation
    from halls.models import Hall
    from students.models import Student

    today = date.today()
    st = Student.objects.aggregate(
        active=Count('id', filter=Q(status='active')), pending=Count('id', filter=Q(status='pending')),
        rejected=Count('id', filter=Q(status='rejected')), removed=Count('id', filter=Q(status='withdrawn')),
        boys=Count('id', filter=Q(status='active', gender='m')), girls=Count('id', filter=Q(status='active', gender='f')),
        new_week=Count('id', filter=Q(registration_date__gte=today - timedelta(days=7))))
    from morning.scope import current_program
    program = current_program()
    accounts = User.objects.filter(
        ~Q(role__in=['teacher', 'parent']) |
        Q(role='teacher', teaching_halls__program_id=program) | Q(role='teacher', teaching_halls__isnull=True) |
        Q(role='parent', children__program_id=program) | Q(role='parent', children__isnull=True))
    roles = dict(accounts.values_list('role').annotate(c=Count('id', distinct=True)))
    att = StudentAttendance.objects.filter(date=today).aggregate(
        total=Count('id'), present=Count('id', filter=Q(status__in=['present', 'late'])))
    halls = list(Hall.objects.filter(is_active=True)
                 .annotate(n=Count('students', filter=Q(students__status='active'), distinct=True))
                 .values('id', 'name', 'n', 'max_students'))
    for h in halls:
        h['pct'] = min(100, round(h['n'] * 100 / h['max_students'])) if h['max_students'] else 0
    halls.sort(key=lambda h: -h['pct'])
    return {
        'students': st, 'roles': roles,
        'teachers': roles.get('teacher', 0), 'parents': roles.get('parent', 0),
        'staff': sum(v for k, v in roles.items() if k != 'parent'),
        'halls_count': len(halls), 'full_halls': sum(1 for h in halls if h['pct'] >= 100),
        'top_halls': halls[:8],
        'att': att, 'att_rate': round(att['present'] * 100 / att['total']) if att['total'] else None,
        'followups_today': DailyFollowUp.objects.filter(date=today).count(),
        'evals_today': StudentEvaluation.objects.filter(date=today).count(),
        'certs': IssuedCertificate.objects.count(),
        'today': today,
    }

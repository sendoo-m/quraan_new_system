"""
«مهام اليوم» لكل قاعة: هل سُجِّل الحضور؟ هل أُضيفت المتابعة؟ كم طالبًا قُيِّم؟
تُستخدم في لوحات المشرف والمعلم والمدير لعرض زر واحد واضح لكل مهمة مع حالتها.
"""
from datetime import date

from django.db.models import Count, Q

WEEKDAY_KEYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']


def hall_tasks(halls, today=None):
    from attendance.models import StudentAttendance
    from evaluations.models import DailyFollowUp, StudentEvaluation

    today = today or date.today()
    day_key = WEEKDAY_KEYS[today.weekday()]
    halls = list(halls.annotate(n_students=Count('students', filter=Q(students__status='active'), distinct=True))
                 .select_related('teacher', 'supervisor', 'schedule_template'))
    ids = [h.pk for h in halls]
    att = dict(StudentAttendance.objects.filter(hall_id__in=ids, date=today)
               .values_list('hall_id').annotate(c=Count('id')))
    present = dict(StudentAttendance.objects.filter(hall_id__in=ids, date=today, status__in=['present', 'late'])
                   .values_list('hall_id').annotate(c=Count('id')))
    fu = set(DailyFollowUp.objects.filter(hall_id__in=ids, date=today).values_list('hall_id', flat=True))
    ev = dict(StudentEvaluation.objects.filter(student__hall_id__in=ids, date=today)
              .values_list('student__hall_id').annotate(c=Count('id')))
    rows = []
    for h in halls:
        sessions = [s for s in h.get_effective_sessions() if s.day == day_key]
        n = h.n_students or 0
        rows.append({
            'hall': h, 'students': n,
            'has_session': bool(sessions),
            'first_time': sessions[0].start_time if sessions else None,
            'att_done': att.get(h.pk, 0), 'att_complete': n > 0 and att.get(h.pk, 0) >= n,
            'present': present.get(h.pk, 0),
            'followup_done': h.pk in fu,
            'eval_done': ev.get(h.pk, 0),
            'fill': min(100, round(n * 100 / h.max_students)) if h.max_students else 0,
        })
    # القاعات التي عندها حصة اليوم أولًا
    rows.sort(key=lambda r: (not r['has_session'], r['hall'].name))
    summary = {
        'halls': len(rows), 'with_session': sum(r['has_session'] for r in rows),
        'att_pending': sum(1 for r in rows if r['has_session'] and r['students'] and not r['att_complete']),
        'fu_pending': sum(1 for r in rows if r['has_session'] and not r['followup_done']),
        'students': sum(r['students'] for r in rows),
        'present': sum(r['present'] for r in rows),
    }
    return rows, summary


def greeting(now=None):
    from django.utils import timezone
    h = (now or timezone.localtime()).hour
    if h < 12:
        return 'صباح الخير', 'bi-brightness-high'
    if h < 17:
        return 'مساء النور', 'bi-sun'
    return 'مساء الخير', 'bi-moon-stars'

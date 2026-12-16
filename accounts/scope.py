"""نطاق المستخدم: القاعات والطلاب الذين يحق له رؤيتهم (مصدر واحد للقوائم السريعة واللوحات)"""
from django.db.models import Q


def halls_for(user):
    from halls.models import Hall
    qs = Hall.objects.filter(is_active=True)
    if user.is_general_manager:
        return qs
    if user.is_general_supervisor:
        return qs.filter(Q(general_supervisor_assignments__supervisor=user) | Q(general_supervisor=user)).distinct()
    if user.is_hall_supervisor:
        return qs.filter(supervisor=user)
    if user.is_teacher:
        return qs.filter(teacher=user)
    return qs.none()


def students_for(user):
    from students.models import Student
    qs = Student.objects.exclude(status=Student.STATUS_WITHDRAWN)
    if user.is_general_manager:
        return qs
    if user.is_parent:
        return qs.filter(parent=user)
    hall_ids = halls_for(user).values_list('pk', flat=True)
    if user.is_general_supervisor:
        return qs.filter(Q(hall_id__in=hall_ids) | Q(hall__isnull=True))
    return qs.filter(hall_id__in=hall_ids)

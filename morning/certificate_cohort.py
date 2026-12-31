from django.db.models import Q

from accounts.utils import normalize_ar_name, normalize_phone
from students.models import Student
from .models import ProgramEnrollment


def month_enrollments(month, include_pending=False):
    from .services import month_bounds
    start, end = month_bounds(month)
    return ProgramEnrollment.objects.filter(program_id='morning', started_at__date__lte=end,
        academic_year__starts_on__lte=end, academic_year__ends_on__gte=start,
        status__in=['active', 'archived', 'pending'] if include_pending else ['active', 'archived']).filter(
            Q(ended_at__isnull=True) | Q(ended_at__date__gte=start))


def target_enrollments(qs, template):
    target = getattr(template, 'morning_target', None)
    if target and target.stage_id:
        qs = qs.filter(grade__stage_id=target.stage_id)
    if target and target.grade_id:
        qs = qs.filter(grade_id=target.grade_id)
    if template.target_gender:
        qs = qs.filter(student__gender=template.target_gender)
    return qs


def audience_for_month(template, month):
    from .models import MonthlyCertificateDesign
    run = MonthlyCertificateDesign.objects.filter(batch__month=month, source=template).select_related('snapshot').first()
    return run.snapshot if run else template


def matching_students(qs, query):
    """Full/partial multiword names and normalized phones, including Arabic digits."""
    query = query.strip()[:100]
    if not query:
        return qs
    from certificates.search import phone_key
    digits = phone_key(query)
    phone_query = len(digits) >= 3 and not any(c.isalpha() for c in query)
    words = [normalize_ar_name(word) for word in query.split() if any(c.isalpha() for c in word)]
    words = [word for word in words if word]
    ids = []
    for student in qs.select_related('parent'):
        if phone_query:
            phones = (student.mobile, student.emergency_phone, student.parent.phone, student.parent.username)
            fits = any(digits in phone_key(p) for p in phones)
        else:
            name = normalize_ar_name(student.get_full_name())
            fits = bool(words) and all(word in name for word in words)
        if fits:
            ids.append(student.pk)
    return qs.filter(pk__in=ids)


def cohort_students(month, *, template=None, stage=None, grade=None, query='', include_pending=False):
    enrollments = month_enrollments(month, include_pending=include_pending)
    if template:
        enrollments = target_enrollments(enrollments, template)
    if stage:
        enrollments = enrollments.filter(grade__stage=stage)
    if grade:
        enrollments = enrollments.filter(grade=grade)
    students = Student.all_objects.filter(pk__in=enrollments.values('student_id')).select_related('parent', 'hall', 'morning_profile__grade__stage')
    return matching_students(students, query).order_by('first_name', 'last_name', 'pk')


def grade_map():
    from .models import GradeLevel
    return {str(pk): str(stage) for pk, stage in GradeLevel.objects.values_list('pk', 'stage_id')}


def template_priority(template):
    target = getattr(template, 'morning_target', None)
    return (4 if target and target.grade_id else 0) + (2 if target and target.stage_id else 0) + bool(template.target_gender)

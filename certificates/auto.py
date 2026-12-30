"""
التوزيع التلقائي: أي نموذج له قاعدة (سن و/أو نوع) يُسند تلقائيًا للطلاب المناسبين فقط.
- كل طالب يأخذ شهادة واحدة من بين «نماذج القواعد»: الأنسب لسنه ونوعه (الأدق يفوز ثم الأحدث).
- لو كبر الطالب أو تغيّرت القاعدة تنتقل شهادته للنموذج الجديد بنفس الكود والرقم التسلسلي.
- الطالب الذي لا يناسب أي نموذج تُلغى شهادته من نماذج القواعد.
- النماذج بلا قواعد (للجميع) لا تُمس: تُصدر يدويًا كما كانت.
"""
from datetime import date

from django.db import transaction

from students.models import Student
from .models import CertificateTemplate, IssuedCertificate
from .text import guess_gender, memorization_text

EXCLUDED = [Student.STATUS_WITHDRAWN, Student.STATUS_REJECTED]


def rule_templates():
    return [t for t in CertificateTemplate.objects.filter(program_id='summer').order_by('-updated_at') if t.has_rules()]


def pick_template(templates, student, today=None):
    """أنسب نموذج للطالب حسب النوع والسن (الأدق يفوز، ثم الأحدث)"""
    from students.age_policy import age_in_years
    age = age_in_years(student.date_of_birth, today or date.today()) if student.date_of_birth else None
    gender = student.gender or guess_gender(student.first_name)
    fits = [t for t in templates if (age is not None or (t.min_age is None and t.max_age is None))
            and t.matches(gender, age if age is not None else 0)]
    if not fits:
        return None, age
    return max(fits, key=lambda t: (t.specificity(), t.updated_at)), age


def sync_student(s, templates=None, by=None, today=None):
    """يرجع: 'new' | 'moved' | 'removed' | None"""
    if s.program_id != 'summer':
        return None
    templates = rule_templates() if templates is None else templates
    if not templates:
        return None
    ids = [t.pk for t in templates]
    mine = list(IssuedCertificate.objects.filter(student=s, template_id__in=ids))
    best = None if s.status in EXCLUDED else pick_template(templates, s, today)[0]
    if best is None:
        if mine:
            IssuedCertificate.objects.filter(pk__in=[c.pk for c in mine]).delete()
            return 'removed'
        return None
    keep = next((c for c in mine if c.template_id == best.pk), None)
    result = None
    if keep is None and mine:          # انقل أقدم شهادة للنموذج الصحيح (يبقى نفس الكود)
        keep = mine[0]
        keep.template = best
        keep.save()
        result = 'moved'
    elif keep is None:
        keep = IssuedCertificate.objects.create(
            template=best, student=s, student_name=s.get_full_name(),
            gender=s.gender or guess_gender(s.first_name), memorization_text=memorization_text(s),
            hall_name=s.hall.name if s.hall else '', issued_by=by)
        result = 'new'
    extra = [c.pk for c in mine if c.pk != keep.pk]
    if extra:
        IssuedCertificate.objects.filter(pk__in=extra).delete()
    return result


@transaction.atomic
def sync_all(by=None, today=None):
    templates = rule_templates()
    stats = {'new': 0, 'moved': 0, 'removed': 0}
    if not templates:
        return stats
    for s in Student.objects.select_related('hall').prefetch_related('memorized_surahs'):
        r = sync_student(s, templates, by, today)
        if r:
            stats[r] += 1
    return stats


def sync_children(parent):
    templates = rule_templates()
    if templates:
        with transaction.atomic():
            for s in Student.objects.filter(parent=parent).select_related('hall'):
                sync_student(s, templates)


def stats_text(stats):
    from .text import count_ar
    parts = []
    if stats['new']:
        parts.append('إصدار ' + count_ar(stats['new'], 'شهادة', 'شهادتين', 'شهادات', 'شهادة'))
    if stats['moved']:
        parts.append('نقل ' + count_ar(stats['moved'], 'شهادة', 'شهادتين', 'شهادات', 'شهادة') + ' للنموذج المناسب لسن الطالب')
    if stats['removed']:
        parts.append('إلغاء ' + count_ar(stats['removed'], 'شهادة', 'شهادتين', 'شهادات', 'شهادة') + ' لا تناسب سن الطالب')
    return ' و'.join(parts)

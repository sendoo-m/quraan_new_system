import calendar
import time as clock
from datetime import date, datetime, time, timedelta
from functools import wraps

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import OperationalError, transaction
from django.db.models import Count, F, Q
from django.utils import timezone

from .models import (AcademicYear, GradeLevel, MonthlyAward, MonthlyCertificateBatch,
                     MonthlyExclusion, MorningHallProfile, MorningStudentProfile,
                     PlacementLog, Program, ProgramEnrollment, PromotionLog, TrackChangeLog)
from .scope import allow_program_switch, program_scope


def manager_only(actor):
    if not actor or not actor.is_authenticated or not actor.is_active or not actor.is_general_manager:
        raise PermissionDenied('هذا الإجراء للمدير العام فقط.')


def teacher_or_manager(actor):
    if not actor.is_authenticated or not actor.is_active or not (actor.is_teacher or actor.is_general_manager):
        raise PermissionDenied('هذا الإجراء للمعلم والمدير العام فقط.')


def enabled(code):
    from accounts.models import SiteSettings
    settings = SiteSettings.get_settings()
    if not getattr(settings, f'{code}_enabled'):
        raise ValidationError('هذا البرنامج غير متاح للتسجيل حالياً.')


def retry_busy(fn):
    @wraps(fn)
    def run(*args, **kwargs):
        for attempt in range(4):
            try:
                return fn(*args, **kwargs)
            except OperationalError as error:
                if 'locked' not in str(error).lower() or attempt == 3:
                    raise
                clock.sleep(.1 * (attempt + 1))
    return run


def write_gate():
    # The first statement in an atomic service is a write. This serializes SQLite
    # placement changes; select_for_update alone does not lock rows on SQLite.
    Program.objects.filter(pk='morning').update(name=F('name'))


def owns_student(actor, student):
    if not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied
    if not actor.is_general_manager and not (actor.is_parent and student.parent_id == actor.pk):
        raise PermissionDenied


def active_year():
    year = AcademicYear.objects.filter(is_current=True).first()
    if not year:
        raise ValidationError('لم يحدد المدير العام الدراسي الحالي بعد.')
    return year


def capture_current(student):
    """Snapshot before switching programs; never rewrite another program's history."""
    enrollment = ProgramEnrollment.objects.filter(student=student, program_id=student.program_id,
                                                   ended_at__isnull=True).first()
    if enrollment is None:
        if student.program_id == 'morning':
            # Graduation closes the academic participation. A later summer join
            # must retain that closed record, including its last hall and end date.
            profile = MorningStudentProfile.objects.filter(student=student).first()
            historical = ProgramEnrollment.objects.filter(student=student, program_id='morning',
                academic_year_id=profile.academic_year_id).first() if profile else None
            if historical:
                return historical
            raise ValidationError('سجل مشاركة الصباحية غير مكتمل؛ يرجى مراجعة المدير.')
        enrollment = ProgramEnrollment.objects.create(student=student, program_id=student.program_id,
            period='legacy', started_at=timezone.make_aware(datetime.combine(student.registration_date, time.min)),
            hall=student.hall, status=student.status, archived_at=student.archived_at)
    enrollment.status, enrollment.hall = student.status, student.hall
    enrollment.archived_at = student.archived_at
    enrollment.save()
    if student.hall_id and not enrollment.placements.filter(hall_id=student.hall_id, ends_on__isnull=True).exists():
        PlacementLog.objects.create(enrollment=enrollment, hall=student.hall, starts_on=student.registration_date)
    return enrollment


def close_current(student):
    enrollment = capture_current(student)
    if enrollment.ended_at is not None:
        return enrollment
    enrollment.ended_at = timezone.now()
    enrollment.save(update_fields=['ended_at'])
    enrollment.placements.filter(ends_on__isnull=True).update(ends_on=timezone.localdate())
    return enrollment


def sync_enrollment(student):
    enrollment = ProgramEnrollment.objects.filter(student=student, program_id=student.program_id,
                                                   ended_at__isnull=True).first()
    if enrollment:
        enrollment.status, enrollment.hall = student.status, student.hall
        enrollment.archived_at = student.archived_at
        enrollment.save(update_fields=['status', 'hall', 'archived_at'])


def morning_hall_accepts(hall, student):
    if not hall.is_active or not hall.teacher_id or hall.supervisor_id or hall.general_supervisor_id:
        return False, 'القاعة الصباحية غير نشطة أو لم يُضبط معلمها.'
    try:
        hp, sp = hall.morning_profile, student.morning_profile
    except (MorningHallProfile.DoesNotExist, MorningStudentProfile.DoesNotExist):
        return False, 'بيانات الصف والمسار غير مكتملة.'
    if (hp.grade_id, hp.academic_year_id, hp.gender, hp.track) != (
            sp.grade_id, sp.academic_year_id, student.gender, sp.track):
        return False, 'الصف أو النوع أو المسار أو العام الدراسي غير مطابق.'
    if not hall.has_available_seats():
        return False, 'القاعة مكتملة العدد.'
    return True, ''


def _assign_morning(student):
    from students.models import Student
    from halls.models import Hall
    profile = MorningStudentProfile.objects.select_related('grade').get(student=student)
    halls = Hall.all_objects.filter(program_id='morning', is_active=True, teacher__is_active=True,
        supervisor__isnull=True, general_supervisor__isnull=True,
        morning_profile__grade=profile.grade, morning_profile__academic_year=profile.academic_year,
        morning_profile__gender=student.gender, morning_profile__track=profile.track,
    ).annotate(occupancy=Count('students', filter=Q(students__status='active'))).filter(
        occupancy__lt=F('max_students')).order_by('occupancy', 'pk')
    hall = halls.first()
    enrollment = ProgramEnrollment.objects.get(student=student, program_id='morning', academic_year=profile.academic_year)
    enrollment.placements.filter(ends_on__isnull=True).update(ends_on=timezone.localdate())
    student.hall = hall
    student.status = Student.STATUS_ACTIVE if hall else Student.STATUS_PENDING
    student.save()
    enrollment.hall, enrollment.status = hall, student.status
    enrollment.save(update_fields=['hall', 'status'])
    if hall:
        PlacementLog.objects.create(enrollment=enrollment, hall=hall)
    return hall


@retry_busy
@transaction.atomic
def join_morning(actor, student, grade, track, year=None):
    write_gate()
    student.refresh_from_db()
    enabled('morning')
    owns_student(actor, student)
    from accounts.models import SiteSettings
    if not SiteSettings.get_settings().allow_registration and not actor.is_general_manager:
        raise ValidationError('التسجيل مغلق حالياً.')
    year = year or active_year()
    if year.ends_on < timezone.localdate():
        raise ValidationError('العام المحدد انتهى؛ يرجى مراجعة الإدارة لتحديد العام الجديد.')
    if track not in ('curriculum', 'advanced') or not student.gender:
        raise ValidationError('اختر النوع والمسار.')
    profile = MorningStudentProfile.objects.filter(student=student).first()
    if profile:
        if profile.graduated_at:
            raise ValidationError('أتم الطالب المرحلة النهائية للصباحية؛ يمكنه الالتحاق بالصيفية وفق شروطها.')
        if profile.academic_year_id != year.pk:
            raise ValidationError('يرجى مراجعة المدير لإجراء الترقية السنوية أولاً.')
        grade, track = profile.grade, profile.track
    current = ProgramEnrollment.objects.filter(student=student, program_id='morning', academic_year=year).first()
    if current and student.program_id == 'morning' and current.ended_at is None:
        return current
    if student.program_id != 'morning' or ProgramEnrollment.objects.filter(student=student).exists():
        close_current(student)
    if profile is None:
        profile = MorningStudentProfile.objects.create(student=student, grade=grade, academic_year=year, track=track)
    enrollment, _ = ProgramEnrollment.objects.get_or_create(student=student, program_id='morning', academic_year=year,
        defaults={'period': f'year-{year.pk}', 'grade': grade, 'track': track})
    enrollment.ended_at = None
    enrollment.save(update_fields=['ended_at'])
    with allow_program_switch():
        student.program_id, student.hall, student.status = 'morning', None, 'pending'
        student.age_group = None
        student.archived_at = None
        student.save()
    _assign_morning(student)
    enrollment.refresh_from_db()
    return enrollment


@retry_busy
@transaction.atomic
def join_summer(actor, student, surahs, emergency_phone='', uses_bus=False, bus_notes=''):
    from students.age_policy import check_registration_age
    from students.utils import auto_assign_hall
    write_gate()
    student.refresh_from_db()
    enabled('summer')
    owns_student(actor, student)
    from accounts.models import SiteSettings
    if not SiteSettings.get_settings().allow_registration and not actor.is_general_manager:
        raise ValidationError('التسجيل مغلق حالياً.')
    error = check_registration_age(student.date_of_birth)
    if error:
        raise ValidationError(error)
    if student.program_id == 'morning':
        profile = MorningStudentProfile.objects.get(student=student)
        if profile.academic_year.starts_on <= timezone.localdate() <= profile.academic_year.ends_on and not actor.is_general_manager:
            raise ValidationError('العام الصباحي لم ينته بعد؛ نقل الالتحاق قبل نهايته يتطلب المدير.')
    period = f'summer-{timezone.localdate().year}'
    existing = ProgramEnrollment.objects.filter(student=student, program_id='summer', period=period).first()
    if existing and existing.ended_at is None and student.program_id == 'summer':
        return existing
    close_current(student)
    with allow_program_switch(), program_scope('summer'):
        student.program_id, student.hall, student.status = 'summer', None, 'pending'
        student.archived_at = None
        student.emergency_phone = emergency_phone or student.emergency_phone
        student.uses_bus, student.bus_notes = uses_bus, bus_notes if uses_bus else ''
        student.save()
        student.memorized_surahs.set(surahs)
        enrollment, _ = ProgramEnrollment.objects.get_or_create(student=student, program_id='summer', period=period)
        enrollment.ended_at = None
        enrollment.save(update_fields=['ended_at'])
        auto_assign_hall(student)
        sync_enrollment(student)
        if student.hall_id:
            PlacementLog.objects.create(enrollment=enrollment, hall=student.hall)
    enrollment.refresh_from_db()
    return enrollment


@retry_busy
@transaction.atomic
def change_track(actor, student, new_track, reason):
    manager_only(actor)
    write_gate()
    student.refresh_from_db()
    if student.program_id != 'morning' or new_track not in ('curriculum', 'advanced') or not reason.strip():
        raise ValidationError('حدد طالباً صباحياً ومساراً صالحاً وسبب التغيير.')
    profile = MorningStudentProfile.objects.get(student=student)
    if profile.graduated_at or student.status == 'archived':
        raise ValidationError('ملف الصباحية مؤرشف بعد إتمام الدراسة؛ لا يمكن تغيير مساره.')
    if profile.track == new_track:
        return student.hall
    old_track, old_hall = profile.track, student.hall
    profile.track = new_track
    profile.save(update_fields=['track'])
    ProgramEnrollment.objects.filter(student=student, program_id='morning', ended_at__isnull=True).update(track=new_track)
    with program_scope('morning'):
        student.hall = None
        student.save()
        hall = _assign_morning(student)
    TrackChangeLog.objects.create(student=student, old_track=old_track, new_track=new_track,
        old_hall=old_hall, new_hall=hall, actor=actor, reason=reason)
    return hall


def promotion_plan(from_year, to_year):
    if from_year.ends_on >= timezone.localdate():
        raise ValidationError('لا تنفذ الترقية قبل انتهاء العام الدراسي.')
    if to_year.starts_on <= from_year.ends_on:
        raise ValidationError('العام الجديد يجب أن يبدأ بعد نهاية العام السابق.')
    profiles = MorningStudentProfile.objects.filter(academic_year=from_year, graduated_at__isnull=True).select_related(
        'student__program', 'grade__stage', 'grade__next_grade__stage').order_by('student_id')
    rows = []
    for profile in profiles:
        if PromotionLog.objects.filter(student=profile.student, from_year=from_year).exists():
            continue
        if not profile.grade.is_final and not profile.grade.next_grade_id:
            raise ValidationError(f'لم يحدد الصف التالي لـ {profile.grade}. لم تنفذ أي ترقية.')
        rows.append(profile)
    return rows


@retry_busy
@transaction.atomic
def promote(from_year, to_year):
    write_gate()
    rows = promotion_plan(from_year, to_year)
    count = 0
    for profile in rows:
        student, old_grade = profile.student, profile.grade
        enrollment = ProgramEnrollment.objects.filter(student=student, program_id='morning', academic_year=from_year).first()
        if enrollment and enrollment.status == 'withdrawn':
            continue
        if student.program_id == 'morning':
            close_current(student)
        if old_grade.is_final:
            profile.graduated_at = timezone.now()
            profile.save(update_fields=['graduated_at'])
            if enrollment:
                enrollment.status, enrollment.archived_at = 'archived', timezone.now()
                enrollment.save(update_fields=['status', 'archived_at'])
            if student.program_id == 'morning':
                student.status, student.archived_at, student.hall = 'archived', timezone.now(), None
                student.save()
            new_grade = None
        else:
            profile.grade, profile.academic_year = old_grade.next_grade, to_year
            profile.save(update_fields=['grade', 'academic_year'])
            new_grade = profile.grade
            target, _ = ProgramEnrollment.objects.get_or_create(student=student, program_id='morning', academic_year=to_year,
                defaults={'period': f'year-{to_year.pk}', 'grade': new_grade, 'track': profile.track,
                          'status': 'inactive' if enrollment and enrollment.status == 'inactive' else 'pending'})
            if student.program_id == 'morning':
                student.hall = None
                if target.status == 'inactive':
                    student.status = 'inactive'
                    student.save()
                else:
                    with program_scope('morning'):
                        _assign_morning(student)
        PromotionLog.objects.create(student=student, from_year=from_year, to_year=to_year,
            old_grade=old_grade, new_grade=new_grade, archived=old_grade.is_final)
        count += 1
    return count


def month_bounds(month):
    if month.day != 1:
        raise ValidationError('حدد أول يوم من الشهر.')
    return month, month.replace(day=calendar.monthrange(month.year, month.month)[1])


@retry_busy
@transaction.atomic
def issue_monthly(actor, month, template, *, student_ids=None, overrides=None, publish=True):
    from certificates.models import CertificateTemplate, IssuedCertificate
    from certificates.text import memorization_text
    manager_only(actor)
    write_gate()
    start, end = month_bounds(month)
    if end >= timezone.localdate():
        raise ValidationError('إصدار الشهادات الشهرية بعد انتهاء الشهر.')
    if template.program_id != 'morning':
        raise ValidationError('اختر قالباً خاصاً بالصباحية.')
    from .models import MonthlyCertificateDesign, MorningCertificateTarget
    from .certificate_cohort import month_enrollments, target_enrollments
    if hasattr(template, 'monthlycertificatebatch') or hasattr(template, 'morning_monthly_design'):
        raise ValidationError('اختر القالب الأساسي، وليس نسخة شهرية صادرة.')
    batch = MonthlyCertificateBatch.objects.filter(month=month).first()
    design = MonthlyCertificateDesign.objects.filter(batch=batch, source=template).select_related('snapshot').first() if batch else None
    audience = design.snapshot if design else template
    if batch and not batch.designs.exists():
        audience = batch.template
    excluded = set(MonthlyExclusion.objects.filter(month=month).values_list('student_id', flat=True))
    candidates = target_enrollments(month_enrollments(month), audience).exclude(student_id__in=excluded)
    if student_ids is not None:
        candidates = candidates.filter(student_id__in=student_ids)
    candidates = candidates.exclude(student_id__in=MonthlyAward.objects.filter(batch__month=month).values('student_id'))
    if not candidates.exists():
        return 0
    # Legacy batches have no source mapping. Keep their snapshot and certificates intact.
    if batch and not batch.designs.exists():
        snapshot = batch.template
    elif design:
        snapshot = design.snapshot
    else:
        clone = CertificateTemplate.all_objects.get(pk=template.pk)
        clone.pk = None
        clone.name = f'{template.name} — {month:%Y-%m}'[:120]
        clone.min_age, clone.max_age = None, None
        clone.is_published = publish
        clone.save()
        target = getattr(template, 'morning_target', None)
        if target:
            MorningCertificateTarget.objects.create(template=clone, stage=target.stage, grade=target.grade)
        if batch is None:
            batch = MonthlyCertificateBatch.objects.create(month=month, template=clone, created_by=actor)
        MonthlyCertificateDesign.objects.create(batch=batch, source=template, snapshot=clone)
        snapshot = clone
    if publish:
        CertificateTemplate.all_objects.filter(pk=template.pk).update(is_published=True)
    if publish and not snapshot.is_published:
        CertificateTemplate.all_objects.filter(pk=snapshot.pk).update(is_published=True)
    # Historical enrollment, not Student.program, determines this month's cohort.
    candidates = candidates.select_related('student', 'hall')
    count = 0
    for enrollment in candidates:
        student = enrollment.student
        if student.pk in excluded or MonthlyAward.objects.filter(batch=batch, student=student).exists():
            continue
        values = (overrides or {}).get(student.pk, {})
        gender = values.get('gender') if values.get('gender') in ('m', 'f') else student.gender
        mem = str(values.get('mem') or '').strip()[:300] or memorization_text(student)
        cert = IssuedCertificate.all_objects.create(program_id='morning', template=snapshot, student=student,
            student_name=student.get_full_name(), gender=gender,
            memorization_text=mem, hall_name=enrollment.hall.name if enrollment.hall else '', issued_by=actor)
        MonthlyAward.objects.create(batch=batch, student=student, certificate=cert)
        count += 1
    return count

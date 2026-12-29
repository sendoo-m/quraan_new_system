from .models import Student, AgeGroup
from halls.models import Hall


def _place_in_first_accepting(student, halls):
    for hall in halls:
        accepted, _reason = hall.accepts_student(student)
        if accepted:
            student.age_group = hall.age_group
            student.hall      = hall
            student.status    = Student.STATUS_ACTIVE
            student.save()
            return hall
    return None


def _reject(student, age_groups, message):
    student.age_group = age_groups.order_by('order', 'min_age').first()
    student.status    = Student.STATUS_REJECTED
    student.save()
    return None, message


def is_beyond_classification(completed_juz, last_juz):
    """
    هل حفظ الطالب بعد آخر جزء في التصنيف؟
    الحفظ من جزء 30 نزولاً، فمن أكمل (30 - last_juz + 1) جزءاً فقد أتمّ الجزء last_juz.
    مثال: آخر جزء = 23 (جزء الزمر) → من أكمل 8 أجزاء (30..23) يذهب للمستوى الأعلى.
    """
    return completed_juz >= 30 - last_juz + 1


def auto_assign_hall(student, allowed_halls=None):
    from accounts.models import SiteSettings

    age           = student.calculate_age()
    completed_juz = student.get_completed_juz_count()
    last_juz      = SiteSettings.get_settings().classification_last_juz

    # الجزء المستحق = 30 - عدد الأجزاء المكتملة
    # مثال: أكمل 0 → جزء 30 | أكمل 1 → جزء 29 | أكمل 3 → جزء 27
    target_juz = max(30 - completed_juz, 1)

    # الفئات العمرية المناسبة لعمر الطالب
    matching_age_groups = AgeGroup.objects.filter(
        min_age__lte=age,
        max_age__gte=age,
        is_active=True
    )

    if not matching_age_groups.exists():
        student.status    = Student.STATUS_REJECTED
        student.age_group = None
        student.save(update_fields=['status', 'age_group'])
        return None, f'لا توجد فئة عمرية تناسب عمر الطالب ({age} سنة)'

    base = Hall.objects.filter(
        age_group__in=matching_age_groups,
        is_active=True,
        required_completed_juz_count__lte=completed_juz,
    )
    if allowed_halls is not None:
        base = base.filter(pk__in=allowed_halls)

    # ① حفظ بعد آخر جزء في التصنيف (مثلاً بعد الزمر والشورى) → قاعة مستوى أعلى فقط
    if is_beyond_classification(completed_juz, last_juz):
        hall = _place_in_first_accepting(
            student, base.filter(is_advanced=True).order_by('-required_completed_juz_count', 'name'))
        if hall:
            return hall, f'تم تسكين {student.get_full_name()} في {hall.name} (مستوى أعلى)'
        return _reject(student, matching_age_groups,
                       f'الطالب أتمّ {completed_juz} أجزاء (بعد جزء {last_juz}) — '
                       'لا توجد قاعة «مستوى أعلى» مناسبة لعمره أو اكتمل عددها')

    # قاعات المستوى الأعلى بدون شرط أجزاء (مثل «الإجازات والختمة») لا تستقبل إلا من حفظ بعد آخر جزء؛
    # أما التي لها شرط أجزاء (مثل «مستوى أعلى» جزء 25 بعد 5 أجزاء) فتستقبل من حقق شرطها.
    base = base.exclude(is_advanced=True, required_completed_juz_count=0)

    # ② قاعة تبدأ من الجزء المستحق للطالب تماماً
    hall = _place_in_first_accepting(
        student, base.filter(current_juz=target_juz).order_by('-required_completed_juz_count', 'name'))
    if hall:
        return hall, f'تم تسكين {student.get_full_name()} في {hall.name}'

    # ③ أقرب قاعة بجزء أعلى أو مساوٍ (أقل حفظاً مطلوباً)
    hall = _place_in_first_accepting(
        student, base.filter(current_juz__gte=target_juz)
                     .order_by('current_juz', '-required_completed_juz_count', 'name'))
    if hall:
        return hall, f'تم تسكين {student.get_full_name()} في {hall.name}'

    return _reject(student, matching_age_groups,
                   'لا توجد قاعة مناسبة لمستوى الحفظ والعمر أو تم اكتمال العدد')


def transfer_student(student, new_hall):
    accepted, reason = new_hall.accepts_student(student)
    if not accepted:
        return False, reason

    student.hall      = new_hall
    student.age_group = new_hall.age_group
    student.status    = Student.STATUS_ACTIVE
    student.save()
    return True, f'تم نقل {student.get_full_name()} إلى {new_hall.name}'

# from .models import Student, AgeGroup
# from halls.models import Hall


# def auto_assign_hall(student):
#     age = student.calculate_age()
#     student_juz = student.get_completed_juz_count()

#     # جلب كل الفئات التي يقع عمر الطالب ضمنها
#     matching_age_groups = AgeGroup.objects.filter(
#         min_age__lte=age,
#         max_age__gte=age,
#         is_active=True
#     )

#     if not matching_age_groups.exists():
#         student.status = Student.STATUS_REJECTED
#         student.age_group = None
#         student.save(update_fields=['status', 'age_group'])
#         return None, f'لا توجد فئة عمرية تناسب عمر الطالب ({age} سنة)'

#     # جلب كل القاعات من كل الفئات المطابقة للعمر
#     # مع فلترة الأجزاء مباشرة وترتيب تنازلي بالمستوى
#     available_halls = Hall.objects.filter(
#         age_group__in=matching_age_groups,
#         is_active=True,
#         required_completed_juz_count__lte=student_juz
#     ).order_by('-required_completed_juz_count', 'name')

#     for hall in available_halls:
#         accepted, reason = hall.accepts_student(student)
#         if accepted:
#             student.age_group = hall.age_group  # ← الفئة من القاعة المختارة
#             student.hall = hall
#             student.status = Student.STATUS_ACTIVE
#             student.save()
#             return hall, f'تم تسكين {student.get_full_name()} في {hall.name}'

#     # لم تُقبل في أي قاعة — نحفظ الفئة الأنسب للعمر فقط
#     best_age_group = matching_age_groups.order_by('order', 'min_age').first()
#     student.age_group = best_age_group
#     student.status = Student.STATUS_REJECTED
#     student.save()
#     return None, 'لا توجد قاعة مناسبة لمستوى الحفظ والعمر أو تم اكتمال العدد'


# def transfer_student(student, new_hall):
#     accepted, reason = new_hall.accepts_student(student)
#     if not accepted:
#         return False, reason

#     student.hall = new_hall
#     student.age_group = new_hall.age_group  # ← تحديث الفئة عند النقل أيضاً
#     student.status = Student.STATUS_ACTIVE
#     student.save()
#     return True, f'تم نقل {student.get_full_name()} إلى {new_hall.name}'

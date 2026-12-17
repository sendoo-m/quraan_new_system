"""
أدوات تنظيف التكرار: دمج طالبين أو حسابي ولي أمر بدون ضياع بيانات.

- دمج طالب في طالب: يُنقل الحضور والتقييمات والشهادات والسور المحفوظة للتسجيل المُبقى عليه.
  اليوم/الشهادة الموجودة عند الاتنين تفضل عند المُبقى عليه (السجل المتعارض يتمسح مع النسخة).
  بعدها النسخة الزيادة تتشطب من الكشوف بسبب «تسجيل مكرر»، أو تتمسح نهائياً لو طُلب ذلك.
- دمج ولي أمر في ولي أمر: الأبناء ينتقلوا، ولو نفس الطفل متسجّل عند الاتنين يتدمج (مش يتمسح).
"""
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.utils import normalize_ar_name
from .models import Student

FILL_IF_EMPTY = ('emergency_phone', 'notes', 'bus_notes', 'gender')


def activity(student):
    """عدد السجلات المرتبطة بالطالب: {'attendances': 12, 'evaluations': 3, …, 'surahs': 20, 'total': 35}"""
    out = {'surahs': student.memorized_surahs.count()}
    for rel in Student._meta.related_objects:
        if rel.one_to_many:
            out[rel.get_accessor_name()] = getattr(student, rel.get_accessor_name()).count()
    out['total'] = sum(out.values())
    return out


def best_keeper(group):
    """التسجيل الأولى بالبقاء: الأكثر بيانات، ثم النشط في قاعة، ثم الأقدم."""
    return max(group, key=lambda s: (activity(s)['total'], s.status == Student.STATUS_ACTIVE and s.hall_id is not None,
                                     -s.pk))


def merge_students(keep, drop, hard_delete=False):
    """ينقل بيانات drop إلى keep ثم يشطبه (أو يمسحه). يرجّع عدد السجلات المنقولة."""
    if keep.pk == drop.pk:
        return 0
    moved = 0
    with transaction.atomic():
        for rel in Student._meta.related_objects:
            if not rel.one_to_many:
                continue
            for obj in rel.related_model.objects.filter(**{rel.field.name: drop}):
                try:
                    with transaction.atomic():  # savepoint: لو اليوم ده متسجّل للمُبقى عليه نسيبه
                        setattr(obj, rel.field.name, keep)
                        obj.save(update_fields=[rel.field.name])
                        moved += 1
                except IntegrityError:
                    pass
        keep.memorized_surahs.add(*drop.memorized_surahs.all())
        changed = [f for f in FILL_IF_EMPTY if not getattr(keep, f) and getattr(drop, f)]
        for f in changed:
            setattr(keep, f, getattr(drop, f))
        if drop.uses_bus and not keep.uses_bus:
            keep.uses_bus, changed = True, changed + ['uses_bus']
        if changed:
            keep.save(update_fields=changed)
        if hard_delete:
            drop.delete()
        else:
            remove_duplicate(drop)
    return moved


def remove_duplicate(student):
    """شطب من الكشوف بسبب «تسجيل مكرر» (يرجع من «استرجاع»)."""
    if student.status == Student.STATUS_WITHDRAWN and student.removal_reason == 'duplicate':
        return
    if student.status != Student.STATUS_WITHDRAWN:
        student.last_hall = student.hall or student.last_hall
        student.hall = None
        student.status = Student.STATUS_WITHDRAWN
        student.removed_at = timezone.now()
    student.removal_reason = 'duplicate'
    student.save()


def merge_parents(keep, drop):
    """ينقل أبناء drop إلى keep (ويدمج الطفل المتسجّل عند الاتنين) ويعطّل drop. يرجّع (نُقل، دُمج)."""
    moved = merged = 0
    with transaction.atomic():
        existing = {normalize_ar_name(c.get_full_name()): c for c in keep.children.all()}
        for child in list(drop.children.all()):
            twin = existing.get(normalize_ar_name(child.get_full_name()))
            if twin is not None:
                # نفس الطفل عند الحسابين: نخلّي اسمه مميّز قبل النقل علشان قيد (ولي الأمر + الاسم)
                child.last_name = f'{child.last_name} (مكرر #{child.pk})'[:150]
                child.parent = keep
                child.save()
                merge_students(twin, child)
                merged += 1
            else:
                child.parent = keep
                child.save()
                existing[normalize_ar_name(child.get_full_name())] = child
                moved += 1
        drop.is_active = False
        if drop.phone and not keep.phone:
            keep.phone, drop.phone = drop.phone, None
            drop.save()
            keep.save()
        else:
            drop.save()
    return moved, merged

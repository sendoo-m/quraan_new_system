"""
إدارة الكشوف: حذف الطالب من الكشوف (مع بقاء سجله) واسترجاعه، الحذف النهائي،
وصفحة التسجيلات المكررة مع دمج حسابات أولياء الأمور.
"""
from collections import defaultdict

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from accounts.models import User
from accounts.permissions import GeneralManagerRequiredMixin, GeneralSupervisorRequiredMixin, user_can_access_student
from accounts.utils import normalize_ar_name
from halls.models import Hall
from .models import Student


def _back(request, default='students:list'):
    nxt = request.POST.get('next') or ''
    return redirect(nxt) if nxt.startswith('/') and not nxt.startswith('//') else redirect(default)


def _supervisor_hall_ids(user):
    return set(user.hall_assignments.values_list('hall_id', flat=True))


def can_manage(user, student):
    """المدير العام دائماً؛ المشرف العام لطلاب قاعاته (أو قاعتهم السابقة إن كانوا محذوفين)."""
    if user.is_general_manager:
        return True
    if not user.is_general_supervisor:
        return False
    if student.status == Student.STATUS_WITHDRAWN:
        return student.last_hall_id is None or student.last_hall_id in _supervisor_hall_ids(user)
    return user_can_access_student(user, student)


class StudentRemoveView(GeneralSupervisorRequiredMixin, View):
    def post(self, request, pk):
        student = get_object_or_404(Student, pk=pk)
        if not can_manage(request.user, student):
            messages.error(request, '❌ ليس لديك صلاحية على هذا الطالب')
            return _back(request)
        reason = request.POST.get('reason') or 'other'
        if reason not in dict(Student.REMOVAL_REASONS):
            reason = 'other'
        student.last_hall = student.hall
        student.hall = None
        student.status = Student.STATUS_WITHDRAWN
        student.removed_at = timezone.now()
        student.removal_reason = reason
        student.removal_note = (request.POST.get('note') or '')[:200]
        student.save()
        messages.success(request, f'🗑️ تم حذف «{student.get_full_name()}» من الكشوف '
                                  f'({student.get_removal_reason_display()}) — يمكن استرجاعه من فلتر «المحذوفون»')
        return _back(request)


class StudentRestoreView(GeneralSupervisorRequiredMixin, View):
    def post(self, request, pk):
        student = get_object_or_404(Student, pk=pk, status=Student.STATUS_WITHDRAWN)
        if not can_manage(request.user, student):
            messages.error(request, '❌ ليس لديك صلاحية على هذا الطالب')
            return _back(request)
        hall = student.last_hall
        student.removed_at = None
        student.removal_reason = ''
        student.removal_note = ''
        if hall and hall.is_active and hall.accepts_student(student)[0]:
            student.hall, student.status = hall, Student.STATUS_ACTIVE
            msg = f'✅ تم استرجاع «{student.get_full_name()}» إلى {hall.name}'
        else:
            student.hall, student.status = None, Student.STATUS_PENDING
            msg = f'✅ تم استرجاع «{student.get_full_name()}» — في انتظار التسكين (قاعته السابقة غير متاحة)'
        student.save()
        messages.success(request, msg)
        return _back(request)


class StudentDeleteView(GeneralManagerRequiredMixin, View):
    """حذف نهائي — للمدير العام فقط، ويُحذف معه سجل الحضور والتقييمات"""
    def post(self, request, pk):
        student = get_object_or_404(Student, pk=pk)
        name = student.get_full_name()
        student.delete()
        messages.success(request, f'🗑️ تم حذف «{name}» نهائياً')
        return _back(request)


class DuplicatesView(GeneralSupervisorRequiredMixin, View):
    """التسجيلات المكررة: طلاب بنفس الاسم وتاريخ الميلاد، وأولياء أمور بنفس الاسم"""
    template_name = 'students/duplicates.html'

    def get(self, request):
        students = (Student.objects.exclude(status=Student.STATUS_WITHDRAWN)
                    .select_related('parent', 'hall').order_by('registration_date', 'pk'))
        if request.user.is_general_supervisor:
            ids = _supervisor_hall_ids(request.user)
            students = [s for s in students if s.hall_id is None or s.hall_id in ids]

        by_key = defaultdict(list)
        for s in students:
            by_key[(normalize_ar_name(s.get_full_name()), s.date_of_birth)].append(s)
        student_groups = sorted((g for g in by_key.values() if len(g) > 1),
                                key=lambda g: g[0].get_full_name())

        parents = User.objects.filter(role=User.ROLE_PARENT).order_by('date_joined', 'pk').prefetch_related('children')
        by_name = defaultdict(list)
        for p in parents:
            full = p.get_full_name().strip()
            if full:
                by_name[normalize_ar_name(full)].append(p)
        parent_groups = sorted((g for g in by_name.values() if len(g) > 1),
                               key=lambda g: g[0].get_full_name())

        return render(request, self.template_name, {
            'student_groups': student_groups,
            'parent_groups': parent_groups,
            'can_merge': request.user.is_general_manager,
        })


class MergeParentsView(GeneralManagerRequiredMixin, View):
    """دمج حسابي ولي أمر مكررين: تُنقل الأبناء للحساب المُبقى عليه ويُعطَّل الآخر"""
    def post(self, request):
        keep = get_object_or_404(User, pk=request.POST.get('keep'), role=User.ROLE_PARENT)
        drop = get_object_or_404(User, pk=request.POST.get('drop'), role=User.ROLE_PARENT)
        if keep.pk == drop.pk:
            messages.error(request, 'اختر حسابين مختلفين')
            return redirect('students:duplicates')
        moved = removed = 0
        with transaction.atomic():
            existing = {normalize_ar_name(c.get_full_name()) for c in keep.children.all()}
            for child in drop.children.all():
                if normalize_ar_name(child.get_full_name()) in existing:
                    # نفس الطفل مسجل في الحسابين: نحذف النسخة المكررة
                    child.delete()
                    removed += 1
                else:
                    child.parent = keep
                    child.save()
                    moved += 1
            drop.is_active = False
            if drop.phone and not keep.phone:
                keep.phone, drop.phone = drop.phone, None
                drop.save(); keep.save()
            else:
                drop.save()
        messages.success(request, f'✅ تم الدمج في حساب «{keep.get_full_name()}» — نُقل {moved} وحُذف {removed} مكرر، '
                                  f'وعُطِّل الحساب الآخر ({drop.username})')
        return redirect('students:duplicates')


class QuickSearchView(View):
    """بحث فوري عن طالب من شريط البحث العلوي (حسب صلاحيات المستخدم)"""

    def get(self, request):
        from django.http import JsonResponse
        from django.urls import reverse
        from accounts.scope import students_for
        if not request.user.is_authenticated or request.user.is_parent:
            return JsonResponse({'results': []})
        q = (request.GET.get('q') or '').strip()
        if len(q) < 2:
            return JsonResponse({'results': []})
        key = normalize_ar_name(q)
        words = q.split()
        qs = students_for(request.user).select_related('hall', 'parent')
        for w in words[:3]:
            from django.db.models import Q
            qs = qs.filter(Q(first_name__icontains=w) | Q(last_name__icontains=w) | Q(parent__phone__contains=w))
        out = []
        for s in qs.order_by('first_name')[:8]:
            out.append({'name': s.get_full_name(), 'hall': s.hall.name if s.hall else s.get_status_display(),
                        'url': reverse('students:detail', args=[s.pk]), 'g': s.gender})
        if not out:  # بحث متسامح مع الهمزات والتاء المربوطة
            for s in students_for(request.user).select_related('hall')[:2000]:
                if key in normalize_ar_name(s.get_full_name()):
                    out.append({'name': s.get_full_name(), 'hall': s.hall.name if s.hall else s.get_status_display(),
                                'url': reverse('students:detail', args=[s.pk]), 'g': s.gender})
                    if len(out) >= 8:
                        break
        return JsonResponse({'results': out})

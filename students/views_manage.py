from accounts.role_permissions import has_extra_permission
"""
إدارة الكشوف: حذف الطالب من الكشوف (مع بقاء سجله) واسترجاعه، الحذف النهائي،
وصفحة التسجيلات المكررة مع دمج حسابات أولياء الأمور.
"""
from collections import defaultdict

from core.pagination import paginate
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
    if user.is_general_manager or has_extra_permission(user, 'students'):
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
    """التسجيلات المكررة: طلاب بنفس الاسم وتاريخ الميلاد، وأولياء أمور بنفس الاسم — مع أدوات جماعية"""
    template_name = 'students/duplicates.html'

    def get(self, request):
        from .dedupe import activity, best_keeper
        students = (Student.objects.exclude(status=Student.STATUS_WITHDRAWN)
                    .select_related('parent', 'hall').order_by('registration_date', 'pk'))
        if request.user.is_general_supervisor:
            ids = _supervisor_hall_ids(request.user)
            students = [s for s in students if s.hall_id is None or s.hall_id in ids]

        by_key = defaultdict(list)
        for s in students:
            by_key[(normalize_ar_name(s.get_full_name()), s.date_of_birth)].append(s)
        student_groups = []
        for g in sorted((g for g in by_key.values() if len(g) > 1), key=lambda g: g[0].get_full_name()):
            for s in g:
                s.act = activity(s)
            keeper = best_keeper(g)
            student_groups.append({
                'items': g, 'keeper': keeper,
                'same_parent': len({s.parent_id for s in g}) == 1,
            })

        # الحسابات المعطّلة (اللي اتدمجت قبل كده) ما تتحسبش تكرار
        parents = (User.objects.filter(role=User.ROLE_PARENT, is_active=True)
                   .order_by('date_joined', 'pk').prefetch_related('children'))
        by_name = defaultdict(list)
        for p in parents:
            full = p.get_full_name().strip()
            if full:
                by_name[normalize_ar_name(full)].append(p)
        parent_groups = []
        for g in sorted((g for g in by_name.values() if len(g) > 1), key=lambda g: g[0].get_full_name()):
            phones = {p.phone for p in g if p.phone}
            # الأولى بالبقاء: النشط اللي عليه رقم وأبناء أكتر، ثم الأقدم
            keeper = max(g, key=lambda p: (bool(p.phone), len(p.children.all()), -p.pk))
            parent_groups.append({
                'items': g, 'keeper': keeper,
                'phones_differ': len(phones) > 1,   # غالباً أشخاص مختلفين بنفس الاسم
            })

        return render(request, self.template_name, {
            'student_groups': paginate(request, student_groups, key='student_page', label='Student duplicates'),
            'parent_groups': paginate(request, parent_groups, key='parent_page', label='Parent duplicates'),
            'can_merge': request.user.is_general_manager,
            'safe_parent_groups': sum(1 for g in parent_groups if not g['phones_differ']),
        })


def _bulk_groups(request, prefix):
    """يقرأ المجموعات المحددة: [(keep_pk, [drop_pk, …]), …] من g=<i>, <prefix>keep-<i>, <prefix>drop-<i>"""
    out = []
    for i in request.POST.getlist(f'{prefix}g'):
        keep = request.POST.get(f'{prefix}keep-{i}')
        drops = [d for d in request.POST.getlist(f'{prefix}drop-{i}') if d and d != keep]
        if keep and drops:
            out.append((int(keep), [int(d) for d in drops]))
    return out


class BulkStudentDuplicatesView(GeneralSupervisorRequiredMixin, View):
    """تنفيذ جماعي على الطلاب المكررين: دمج / شطب / حذف نهائي"""

    def post(self, request):
        from .dedupe import merge_students, remove_duplicate
        action = request.POST.get('action')
        if action not in ('merge', 'remove', 'delete'):
            messages.error(request, 'اختر الإجراء')
            return redirect('students:duplicates')
        if action == 'delete' and not request.user.is_general_manager:
            messages.error(request, '❌ الحذف النهائي للمدير العام فقط')
            return redirect('students:duplicates')
        groups = _bulk_groups(request, 's')
        done = moved = skipped = 0
        with transaction.atomic():
            for keep_pk, drop_pks in groups:
                keep = Student.objects.filter(pk=keep_pk).first()
                if keep is None or not can_manage(request.user, keep):
                    skipped += len(drop_pks)
                    continue
                for drop in Student.objects.filter(pk__in=drop_pks):
                    if not can_manage(request.user, drop):
                        skipped += 1
                        continue
                    if action == 'remove':
                        remove_duplicate(drop)
                    else:
                        moved += merge_students(keep, drop, hard_delete=(action == 'delete'))
                    done += 1
        if not groups:
            messages.warning(request, 'لم تحدد أي مجموعة')
        else:
            verb = {'merge': 'دُمج', 'remove': 'شُطب من الكشوف', 'delete': 'حُذف نهائياً بعد نقل بياناته'}[action]
            msg = f'✅ {verb}: {done} تسجيل مكرر في {len(groups)} مجموعة'
            if moved:
                msg += f' — نُقل {moved} سجل (حضور/تقييم/شهادة)'
            if skipped:
                msg += f' — تُخطّي {skipped} لعدم الصلاحية'
            messages.success(request, msg)
        return redirect('students:duplicates')


class BulkMergeParentsView(GeneralManagerRequiredMixin, View):
    """دمج جماعي لحسابات أولياء الأمور المكررة"""

    def post(self, request):
        from .dedupe import merge_parents
        groups = _bulk_groups(request, 'p')
        accounts = moved = merged = 0
        with transaction.atomic():
            for keep_pk, drop_pks in groups:
                keep = User.objects.filter(pk=keep_pk, role=User.ROLE_PARENT).first()
                if keep is None:
                    continue
                for drop in User.objects.filter(pk__in=drop_pks, role=User.ROLE_PARENT):
                    m, d = merge_parents(keep, drop)
                    moved, merged, accounts = moved + m, merged + d, accounts + 1
        if not groups:
            messages.warning(request, 'لم تحدد أي مجموعة')
        else:
            messages.success(request, f'✅ دُمج {accounts} حساب في {len(groups)} مجموعة — نُقل {moved} ابن، '
                                      f'ودُمج {merged} طفل كان متسجّل عند الحسابين')
        return redirect('students:duplicates')


class MergeParentsView(GeneralManagerRequiredMixin, View):
    """دمج حسابي ولي أمر مكررين: تُنقل الأبناء للحساب المُبقى عليه ويُعطَّل الآخر"""
    def post(self, request):
        from .dedupe import merge_parents
        keep = get_object_or_404(User, pk=request.POST.get('keep'), role=User.ROLE_PARENT)
        drop = get_object_or_404(User, pk=request.POST.get('drop'), role=User.ROLE_PARENT)
        if keep.pk == drop.pk:
            messages.error(request, 'اختر حسابين مختلفين')
            return redirect('students:duplicates')
        moved, merged = merge_parents(keep, drop)
        messages.success(request, f'✅ تم الدمج في حساب «{keep.get_full_name()}» — نُقل {moved} ودُمج {merged} مكرر، '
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

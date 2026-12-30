from core.pagination import paginate
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.views import View
from django.urls import reverse
from django.db.models import Count, Q, F
from django.db import transaction
from datetime import date

from accounts.permissions import (
    GeneralManagerRequiredMixin,
    GeneralSupervisorRequiredMixin,
    HallSupervisorRequiredMixin,
    TeacherRequiredMixin,
    ParentRequiredMixin,
)
from accounts.forms_settings import ParentProfileForm
from students.models import Student
from students.forms import StudentUpdateForm
from halls.models import Hall
from accounts.models import User, SiteSettings
from attendance.models import StudentAttendance, StaffAttendance
from evaluations.models import DailyFollowUp, StudentEvaluation
from accounts.today import hall_tasks, greeting


# ============================================================
# 🔴 مدير عام
# ============================================================
class ManagerDashboard(GeneralManagerRequiredMixin, View):
    def get(self, request):
        return render(request, 'dashboard/overview.html', overview_context(request, manager=True))


def overview_context(request, manager):
    """لوحة المدير والمشرف العام: مؤشرات قابلة للضغط + ما يحتاج انتباهك + حالة القاعات اليوم."""
    from accounts.scope import halls_for
    today = date.today()
    halls = halls_for(request.user).filter(is_active=True)
    rows, summary = hall_tasks(halls, today)
    greet, icon = greeting()
    pending = Student.objects.filter(status=Student.STATUS_PENDING)
    rejected = Student.objects.filter(status=Student.STATUS_REJECTED).count()
    staff_absent = StaffAttendance.objects.filter(date=today, status='absent').select_related('staff')
    att_rate = round(summary['present'] * 100 / summary['students']) if summary['students'] else 0
    alerts = []
    if pending.exists():
        alerts.append(('bi-hourglass-split', 'ic-gold', f'{pending.count()} طلب تسجيل ينتظر التوزيع',
                       'وزّعهم على القاعات من قائمة الطلاب', reverse('students:list') + '?status=pending'))
    if rejected:
        alerts.append(('bi-x-octagon', 'ic-rose', f'{rejected} طالب لم تُقبل قاعته', 'راجعهم ووزّعهم يدويًا',
                       reverse('students:list') + '?status=rejected'))
    late_att = [r for r in rows if r['has_session'] and r['students'] and not r['att_complete']]
    if late_att:
        alerts.append(('bi-check2-square', 'ic-blue', f'{len(late_att)} قاعة لم يكتمل حضورها اليوم',
                       '، '.join(r['hall'].name for r in late_att[:3]) + ('…' if len(late_att) > 3 else ''),
                       reverse('attendance:students')))
    late_fu = [r for r in rows if r['has_session'] and not r['followup_done']]
    if late_fu:
        alerts.append(('bi-journal-plus', 'ic-violet', f'{len(late_fu)} قاعة بدون متابعة اليوم',
                       '، '.join(r['hall'].name for r in late_fu[:3]) + ('…' if len(late_fu) > 3 else ''),
                       reverse('evaluations:add_followup')))
    full = [r for r in rows if r['fill'] >= 100]
    if full:
        alerts.append(('bi-door-closed', 'ic-slate', f'{len(full)} قاعة ممتلئة', 'قد تحتاج قاعة جديدة لنفس الفئة',
                       reverse('halls:list')))
    if staff_absent:
        alerts.append(('bi-person-x', 'ic-rose', f'{len(staff_absent)} موظف غائب اليوم',
                       '، '.join((a.staff.get_full_name() or a.staff.username) for a in staff_absent[:3]),
                       reverse('attendance:staff')))
    return {
        'is_manager': manager, 'today': today, 'greet': greet, 'greet_icon': icon,
        'rows': rows, 'summary': summary, 'att_rate': att_rate, 'alerts': alerts,
        'hero_stats': [(summary['students'], 'طالب نشط'), (summary['halls'], 'قاعة'), (f'{att_rate}%', 'حضور اليوم')],
        'total_students': Student.objects.filter(status='active').count(),
        'pending_count': pending.count(),
        'total_teachers': User.objects.filter(role='teacher', is_active=True).filter(Q(teaching_halls__program_id=request.program_code) | Q(teaching_halls__isnull=True)).distinct().count(),
        'total_parents': User.objects.filter(role='parent').filter(Q(children__program_id=request.program_code) | Q(children__isnull=True)).distinct().count(),
        'recent_students': Student.objects.exclude(status=Student.STATUS_WITHDRAWN)
                                   .select_related('hall').order_by('-registration_date', '-pk')[:6],
    }


# ============================================================
# 🟠 مشرف عام
# ============================================================
class GeneralSupervisorDashboard(GeneralSupervisorRequiredMixin, View):
    def get(self, request):
        return render(request, 'dashboard/overview.html', overview_context(request, manager=False))


# ============================================================
# 🟡 مشرف قاعة
# ============================================================
class HallSupervisorDashboard(HallSupervisorRequiredMixin, View):
    def get(self, request):
        today = date.today()
        rows, summary = hall_tasks(Hall.objects.filter(supervisor=request.user, is_active=True), today)
        greet, icon = greeting()
        context = {
            'rows': rows, 'summary': summary, 'today': today,
            'greet': greet, 'greet_icon': icon,
        }
        return render(request, 'dashboard/hall_supervisor.html', context)


# ============================================================
# 🟢 معلم
# ============================================================
class TeacherDashboard(TeacherRequiredMixin, View):
    def get(self, request):
        today       = date.today()
        my_halls    = Hall.objects.filter(teacher=request.user)
        my_students = Student.objects.filter(
            hall__in=my_halls,
            status='active'
        ).select_related('hall')

        rows, summary = hall_tasks(my_halls.filter(is_active=True), today)
        greet, icon = greeting()
        context = {
            'my_halls':            my_halls,
            'rows': rows, 'summary': summary,
            'greet': greet, 'greet_icon': icon,
            'total_students':      my_students.count(),
            'today':               today,
            'not_evaluated_today': my_students.exclude(evaluations__date=today).order_by('hall__name', 'first_name'),
        }
        return render(request, 'dashboard/teacher.html', context)

# ============================================================
# 🔵 ولي الأمر
# ============================================================
class ParentDashboard(ParentRequiredMixin, View):
    def get(self, request):
        from morning.models import ProgramEnrollment
        if SiteSettings.get_settings().morning_enabled or ProgramEnrollment.objects.filter(student__parent=request.user, program_id='morning').exists():
            return redirect('morning:portal')
        today = date.today()
        from certificates.auto import sync_children
        sync_children(request.user)   # شهادة كل ابن حسب سنه تظهر تلقائيًا

        children = Student.objects.filter(
            parent=request.user
        ).select_related(
            'hall',
            'age_group'
        ).prefetch_related(
            'memorized_surahs',
            'evaluations',
            'attendances'
        )

        children_data = []

        for child in children:
            last_eval = child.evaluations.order_by('-date').first()

            today_attend = child.attendances.filter(
                date=today
            ).select_related(
                'hall',
                'recorded_by'
            ).first()

            followups = DailyFollowUp.objects.filter(
                hall=child.hall
            ).prefetch_related('media').order_by('-date')[:5] if child.hall else []

            from datetime import timedelta
            recent = child.attendances.filter(date__gte=today - timedelta(days=30))
            n_rec = recent.count()
            n_ok = recent.filter(status__in=['present', 'late']).count()
            surahs = child.memorized_surahs.count()
            stars = child.evaluations.filter(is_distinguished=True).count() + \
                child.evaluations.filter(memorization_rating='excellent').count()
            children_data.append({
                'att_rate': round(n_ok * 100 / n_rec) if n_rec else None,
                'att_count': n_ok, 'att_total': n_rec,
                'stars': stars,
                'progress': round(surahs * 100 / 114),
                'student': child,
                'last_eval': last_eval,
                'today_attend': today_attend,
                'followups': followups,
                'surahs_count': child.memorized_surahs.count(),
                'certificates': child.certificates.filter(template__is_published=True).select_related('template'),
            })

        greet, icon = greeting()
        context = {
            'children_data': children_data,
            'children': children,
            'today': today,
            'greet': greet, 'greet_icon': icon,
        }

        return render(request, 'dashboard/parent.html', context)


# ============================================================
# 📊 تقرير طالب لولي الأمر
# ============================================================
class ParentStudentReportView(ParentRequiredMixin, View):
    def get(self, request, student_id):
        child = get_object_or_404(
            Student.objects.select_related(
                'hall',
                'age_group',
                'parent'
            ),
            pk=student_id,
            parent=request.user
        )

        all_attendance = child.attendances.select_related(
            'hall',
            'recorded_by'
        ).all()

        recent_attendances = paginate(request, all_attendance.order_by('-date'), key='attendance_page', label='Attendance')

        attend_stats = {
            'present': all_attendance.filter(
                status='present'
            ).count(),

            'absent': all_attendance.filter(
                status='absent'
            ).count(),

            'late': all_attendance.filter(
                status='late'
            ).count(),

            'excused': all_attendance.filter(
                status='excused'
            ).count(),

            'total': all_attendance.count(),
        }

        all_evals = child.evaluations.all()

        eval_stats = {
            'total': all_evals.count(),

            'excellent': all_evals.filter(
                memorization_rating='excellent'
            ).count(),

            'good': all_evals.filter(
                memorization_rating='good'
            ).count(),

            'average': all_evals.filter(
                memorization_rating='average'
            ).count(),

            'weak': all_evals.filter(
                memorization_rating='weak'
            ).count(),

            'distinguished': all_evals.filter(
                is_distinguished=True
            ).count(),

            'needs_attention': all_evals.filter(
                needs_attention=True
            ).count(),
        }

        recent_evals = paginate(request, all_evals.select_related('teacher').order_by('-date'), key='evaluation_page', label='Evaluations')

        followups = DailyFollowUp.objects.filter(
            hall=child.hall
        ).prefetch_related('media').order_by('-date') if child.hall else []

        context = {
            'child': child,
            'attend_stats': attend_stats,
            'recent_attendances': recent_attendances,
            'eval_stats': eval_stats,
            'recent_evals': recent_evals,
            'followups': paginate(request, followups, key='followup_page', label='Follow-ups'),
            'surahs_count': child.memorized_surahs.count(),
        }

        return render(request, 'dashboard/student_report.html', context)


# ============================================================
# 👤 ملف ولي الأمر الشخصي
# ============================================================
class ParentProfileView(ParentRequiredMixin, View):
    template_name = 'dashboard/parent_profile.html'

    def get(self, request):
        form = ParentProfileForm(instance=request.user)

        return render(
            request,
            self.template_name,
            {
                'form': form,
            }
        )

    def post(self, request):
        form = ParentProfileForm(
            request.POST,
            instance=request.user
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                '✅ تم تحديث بياناتك بنجاح'
            )

            return redirect('dashboard:parent_profile')

        return render(
            request,
            self.template_name,
            {
                'form': form,
            }
        )
    

# ============================================================
# ✏️ تعديل بيانات الطالب من ولي الأمر
# ============================================================

from students.forms import ParentStudentUpdateForm
from django.contrib.auth.mixins import LoginRequiredMixin


class _RollBack(Exception):
    """للتراجع عن الحفظ عند رفض القاعة المختارة"""


class ParentStudentUpdateView(LoginRequiredMixin, View):
    template_name = 'dashboard/parent_student_edit.html'

    def get_available_halls(self, child):
        student_age = child.calculate_age()
        return Hall.objects.filter(
            is_active=True,
            age_group__is_active=True,
            age_group__min_age__lte=student_age,
            age_group__max_age__gte=student_age,
        ).annotate(
            current_students_count=Count('students', filter=Q(students__status='active'))
        ).filter(
            current_students_count__lt=F('max_students')
        ).select_related('age_group')

    def get(self, request, student_id):
        child = get_object_or_404(Student, pk=student_id, parent=request.user)
        form = ParentStudentUpdateForm(instance=child)
        available_halls = self.get_available_halls(child)

        return render(request, self.template_name, {
            'child': child,
            'form': form,
            'available_halls': available_halls,
        })

    def post(self, request, student_id):
        child = get_object_or_404(Student, pk=student_id, parent=request.user)
        form = ParentStudentUpdateForm(request.POST, instance=child)
        available_halls = self.get_available_halls(child)

        if form.is_valid():
            selected_hall_id = request.POST.get('selected_hall') or ''
            ctx = {'child': child, 'form': form, 'available_halls': available_halls}

            error = None
            try:
                with transaction.atomic():
                    student = form.save()   # نحفظ العمر/السور أولاً ثم نفحص القاعة بالبيانات الجديدة

                    if selected_hall_id and selected_hall_id != str(student.hall_id or ''):
                        hall = Hall.objects.select_for_update().filter(
                            pk=selected_hall_id if selected_hall_id.isdigit() else 0, is_active=True
                        ).first()
                        if student.status != Student.STATUS_ACTIVE:
                            error = 'لا يمكن تغيير القاعة قبل اعتماد تسكين الطالب من الإدارة'
                        elif hall is None:
                            error = 'القاعة المختارة غير متاحة'
                        else:
                            ok, reason = hall.accepts_student(student)
                            if ok:
                                student.hall = hall
                                student.save(update_fields=['hall', 'age_group'])
                            else:
                                error = reason
                        if error:
                            raise _RollBack()
            except _RollBack:
                messages.error(request, f'❌ {error}')
                return render(request, self.template_name, ctx)

            messages.success(request, '✅ تم حفظ التعديلات بنجاح')
            return redirect('dashboard:parent')

        # إذا فشل الـ form — أعِد العرض مع الأخطاء
        return render(request, self.template_name, {
            'child': child,
            'form': form,
            'available_halls': available_halls,
        })

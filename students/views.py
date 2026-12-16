from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.views import View
from django.db.models import Q, Count
from django.core.paginator import Paginator
from django.db import transaction
from django.contrib.auth import login

from accounts.permissions import (
    StaffRequiredMixin,
    GeneralSupervisorRequiredMixin,
    user_can_access_student,
)
from accounts.models import User, SiteSettings
from halls.models import Hall
from .models import Student, AgeGroup
from .forms import (
    StudentRegistrationForm,
    TransferStudentForm,
    StudentUpdateForm,
    ParentRegisterForm,
    surahs_grouped_by_juz,
)
from .utils import auto_assign_hall, transfer_student


class StudentListView(StaffRequiredMixin, View):

    def get_base_queryset(self, request):
        user = request.user
        qs = Student.objects.select_related(
            'parent', 'hall', 'age_group'
        ).prefetch_related('memorized_surahs')

        if user.is_general_manager:
            return qs

        if user.is_general_supervisor:
            hall_ids = user.hall_assignments.values_list('hall_id', flat=True)
            return qs.filter(hall_id__in=hall_ids)

        if user.is_hall_supervisor:
            return qs.filter(hall__supervisor=user)

        if user.is_teacher:
            return qs.filter(hall__teacher=user)

        return qs.none()

    def get(self, request):
        students  = self.get_base_queryset(request)
        status    = request.GET.get('status', '')
        age_group = request.GET.get('age_group', '')
        hall_id   = request.GET.get('hall', '')
        search    = request.GET.get('q', '')

        scope = students  # كل طلاب صلاحية المستخدم — للإحصائيات
        if status:
            students = students.filter(status=status)
        else:
            # المحذوفون من الكشوف لا يظهرون ولا يُحسبون إلا عند اختيار فلترهم
            students = students.exclude(status=Student.STATUS_WITHDRAWN)
        students = students.annotate(
            absences=Count('attendances', filter=Q(attendances__status='absent'), distinct=True)
        ).order_by('first_name', 'last_name', 'pk')
        min_abs = request.GET.get('absent', '')
        if min_abs.isdigit():
            students = students.filter(absences__gte=int(min_abs)).order_by('-absences')
        if age_group:
            students = students.filter(age_group__id=age_group)
        if hall_id:
            students = students.filter(hall_id=hall_id)
        if search:
            students = students.filter(
                Q(first_name__icontains=search) |
                Q(last_name__icontains=search)  |
                Q(parent__first_name__icontains=search) |
                Q(parent__last_name__icontains=search)  |
                Q(parent__username__icontains=search)
            )

        paginator = Paginator(students, 10)
        page      = request.GET.get('page', 1)
        students  = paginator.get_page(page)

        halls = Hall.objects.filter(is_active=True)
        if request.user.is_general_supervisor:
            hall_ids = request.user.hall_assignments.values_list('hall_id', flat=True)
            halls = halls.filter(id__in=hall_ids)
        elif request.user.is_hall_supervisor:
            halls = halls.filter(supervisor=request.user)
        elif request.user.is_teacher:
            halls = halls.filter(teacher=request.user)

        context = {
            'students':   students,
            'halls':      halls,
            'age_groups': AgeGroup.objects.filter(is_active=True),
            'statuses':   Student.STATUS_CHOICES,
            'total':      paginator.count,
            'counts':     {r['status']: r['n'] for r in scope.values('status').annotate(n=Count('id'))},
            'removal_reasons': Student.REMOVAL_REASONS,
        }
        c = context['counts']
        context['count_current'] = sum(v for k, v in c.items() if k != Student.STATUS_WITHDRAWN)
        return render(request, 'students/list.html', context)


class StudentRegisterView(LoginRequiredMixin, View):
    template_name = 'students/register.html'

    def get(self, request):
        if not (
            request.user.is_parent or
            request.user.is_general_manager or
            request.user.is_general_supervisor
        ):
            messages.error(request, 'ليس لديك صلاحية تسجيل طالب')
            return redirect('dashboard')

        if request.user.is_parent:
            settings = SiteSettings.get_settings()
            if not settings.allow_registration:
                return render(request, 'students/registration_closed.html')

        form    = StudentRegistrationForm()
        parents = User.objects.filter(role=User.ROLE_PARENT, is_active=True)

        return render(request, self.template_name, {
            'form':    form,
            'parents': parents,
            'surah_groups': surahs_grouped_by_juz(),
        })

    def post(self, request):
        if request.user.is_parent:
            settings = SiteSettings.get_settings()
            if not settings.allow_registration:
                messages.error(request, '❌ التسجيل مغلق حالياً، لا يمكن إضافة طلاب جدد')
                return redirect('dashboard:parent')

        # ← تحديد ولي الأمر مبكراً لتمريره للفورم
        if request.user.is_parent:
            parent = request.user
        else:
            parent_id = request.POST.get('parent_id')
            parent = get_object_or_404(User, id=parent_id, role=User.ROLE_PARENT) if parent_id else None

        form    = StudentRegistrationForm(request.POST, parent=parent)  # ← تمرير parent
        parents = User.objects.filter(role=User.ROLE_PARENT, is_active=True)

        if not request.user.is_parent and not parent:
            messages.error(request, 'يجب اختيار ولي أمر')
            return render(request, self.template_name, {
                'form': form, 'parents': parents, 'surah_groups': surahs_grouped_by_juz(),
            })

        if form.is_valid():
            student        = form.save(commit=False)
            student.parent = parent
            student.status = Student.STATUS_PENDING
            student.save()
            form.save_m2m()

            settings = SiteSettings.get_settings()
            if settings.auto_assign_halls:
                hall, msg = auto_assign_hall(student)
                if hall:
                    messages.success(request, f'✅ تم تسجيل {student.get_full_name()} وتسكينه في {hall.name}')
                else:
                    messages.warning(request, f'✅ تم التسجيل — ⚠️ {msg}')
            else:
                messages.success(request, f'✅ تم تسجيل {student.get_full_name()} بنجاح')

            return redirect('dashboard:parent' if request.user.is_parent else 'students:list')

        return render(request, self.template_name, {
            'form': form, 'parents': parents, 'surah_groups': surahs_grouped_by_juz(),
        })


class StudentDetailView(LoginRequiredMixin, View):

    def get(self, request, pk):
        student = get_object_or_404(Student, pk=pk)

        if not user_can_access_student(request.user, student):
            messages.error(request, 'ليس لديك صلاحية عرض هذا الطالب')
            return redirect('dashboard')

        from evaluations.models import StudentEvaluation, DailyFollowUp
        from attendance.models import StudentAttendance

        context = {
            'student':     student,
            'evaluations': StudentEvaluation.objects.filter(
                               student=student).order_by('-date')[:10],
            'attendances': StudentAttendance.objects.filter(
                               student=student).order_by('-date')[:20],
            'followups':   DailyFollowUp.objects.filter(
                               hall=student.hall).order_by('-date')[:10]
                           if student.hall else [],
            'surahs':      student.memorized_surahs.all(),
        }
        return render(request, 'students/detail.html', context)


class AssignHallView(GeneralSupervisorRequiredMixin, View):

    def post(self, request, pk):
        student = get_object_or_404(Student, pk=pk)

        if not user_can_access_student(request.user, student):
            messages.error(request, 'ليس لديك صلاحية تسكين هذا الطالب')
            return redirect('students:list')

        hall, msg = auto_assign_hall(student)

        if hall:
            messages.success(request, f'✅ {msg}')
        else:
            messages.warning(request, f'⚠️ {msg}')

        return redirect('students:list')


class TransferStudentView(GeneralSupervisorRequiredMixin, View):
    template_name = 'students/transfer.html'

    def get(self, request, pk):
        student = get_object_or_404(Student, pk=pk)

        if not user_can_access_student(request.user, student):
            messages.error(request, 'ليس لديك صلاحية نقل هذا الطالب')
            return redirect('students:list')

        form = TransferStudentForm(student=student)
        return render(request, self.template_name, {'student': student, 'form': form})

    def post(self, request, pk):
        student = get_object_or_404(Student, pk=pk)

        if not user_can_access_student(request.user, student):
            messages.error(request, 'ليس لديك صلاحية نقل هذا الطالب')
            return redirect('students:list')

        form = TransferStudentForm(student=student, data=request.POST)

        if form.is_valid():
            new_hall = form.cleaned_data['new_hall']
            success, msg = transfer_student(student, new_hall)

            if success:
                messages.success(request, f'✅ {msg}')
                return redirect('students:list')
            messages.error(request, f'❌ {msg}')

        return render(request, self.template_name, {'student': student, 'form': form})


class StudentUpdateView(GeneralSupervisorRequiredMixin, View):
    template_name = 'students/update.html'

    def get(self, request, pk):
        student = get_object_or_404(Student, pk=pk)

        if not user_can_access_student(request.user, student):
            messages.error(request, 'ليس لديك صلاحية تعديل هذا الطالب')
            return redirect('students:list')

        form = StudentUpdateForm(instance=student)
        return render(request, self.template_name, {
            'student': student,
            'form':    form,
        })

    def post(self, request, pk):
        student = get_object_or_404(Student, pk=pk)

        if not user_can_access_student(request.user, student):
            messages.error(request, 'ليس لديك صلاحية تعديل هذا الطالب')
            return redirect('students:list')

        form = StudentUpdateForm(request.POST, instance=student)

        if form.is_valid():
            form.save()
            messages.success(request, f'✅ تم تعديل بيانات {student.get_full_name()} بنجاح')
            return redirect('students:detail', pk=pk)

        return render(request, self.template_name, {
            'student': student,
            'form':    form,
        })


class PublicRegisterView(View):
    """صفحة التسجيل العامة: إنشاء حساب ولي الأمر + تسجيل أول طالب في خطوة واحدة"""
    template_name = 'students/public_register.html'

    def _context(self, parent_form, student_form, settings):
        return {
            'parent_form':  parent_form,
            'student_form': student_form,
            'surah_groups': surahs_grouped_by_juz(),
            'min_months':   settings.min_age_months,
            'min_months_label': settings.get_min_age_months_display(),
            'max_age':      settings.max_age_limit,
            'ref_date':     settings.age_reference_date,
        }

    def get(self, request):
        if request.user.is_authenticated:
            # ولي الأمر المسجل يضيف أبناءه من لوحته، والطاقم يذهب للوحة التحكم
            if request.user.is_parent:
                return redirect('students:register')
            return redirect('dashboard')

        settings = SiteSettings.get_settings()
        if not settings.allow_registration:
            return render(request, 'students/registration_closed.html')

        return render(request, self.template_name, self._context(
            ParentRegisterForm(prefix='parent'), StudentRegistrationForm(prefix='student'), settings
        ))

    def post(self, request):
        if request.user.is_authenticated:
            return redirect('dashboard')

        settings = SiteSettings.get_settings()
        if not settings.allow_registration:
            messages.error(request, '❌ التسجيل مغلق حالياً')
            return redirect('home')

        # prefix ضروري: النموذجان فيهما first_name/last_name بنفس الاسم،
        # وبدونه كان اسم ولي الأمر يُستبدل باسم الطالب عند الحفظ
        parent_form  = ParentRegisterForm(request.POST, prefix='parent')
        student_form = StudentRegistrationForm(request.POST, prefix='student')

        if parent_form.is_valid() and student_form.is_valid():
            # كل شيء أو لا شيء: لا نترك حساب ولي أمر بدون طالب إذا فشل الحفظ
            with transaction.atomic():
                parent = parent_form.save(commit=False)
                parent.role = User.ROLE_PARENT
                parent.set_password(parent_form.cleaned_data['password'])
                parent.save()

                student = student_form.save(commit=False)
                student.parent = parent
                student.status = Student.STATUS_PENDING
                student.save()
                student_form.save_m2m()

                hall, assign_msg = (None, '')
                if settings.auto_assign_halls:
                    hall, assign_msg = auto_assign_hall(student)

            login(request, parent, backend='accounts.backends.UsernameOrPhoneBackend')
            messages.success(
                request,
                f'🎉 مرحباً {parent.get_full_name()}! تم تسجيل {student.get_full_name()} بنجاح'
            )
            if hall:
                messages.info(request, f'🏫 تم تسكين {student.first_name} في {hall.name}')
            elif settings.auto_assign_halls:
                messages.warning(request, f'⏳ {assign_msg} — ستتواصل معكم الإدارة قريباً')
            return redirect('dashboard:parent')

        return render(request, self.template_name, self._context(
            parent_form, student_form, settings
        ))


class ManualAssignHallView(GeneralSupervisorRequiredMixin, View):
    template_name = 'students/manual_assign.html'

    def get(self, request, pk):
        student = get_object_or_404(Student, pk=pk)

        if not user_can_access_student(request.user, student):
            messages.error(request, 'ليس لديك صلاحية تسكين هذا الطالب')
            return redirect('students:list')

        halls = Hall.objects.filter(is_active=True).select_related('age_group')
        if request.user.is_general_supervisor and not request.user.is_general_manager:
            hall_ids = request.user.hall_assignments.values_list('hall_id', flat=True)
            halls = halls.filter(id__in=hall_ids)

        return render(request, self.template_name, {
            'student': student,
            'halls':   halls,
        })

    def post(self, request, pk):
        student = get_object_or_404(Student, pk=pk)

        if not user_can_access_student(request.user, student):
            messages.error(request, 'ليس لديك صلاحية تسكين هذا الطالب')
            return redirect('students:list')

        hall_id = request.POST.get('hall_id')
        if not hall_id:
            messages.error(request, 'يجب اختيار قاعة')
            return redirect('students:manual_assign', pk=pk)

        allowed_halls = Hall.objects.filter(is_active=True)
        if request.user.is_general_supervisor and not request.user.is_general_manager:
            allowed_halls = allowed_halls.filter(
                id__in=request.user.hall_assignments.values_list('hall_id', flat=True)
            )
        hall = allowed_halls.filter(pk=hall_id).first()
        if hall is None:
            messages.error(request, 'هذه القاعة غير متاحة لك')
            return redirect('students:manual_assign', pk=pk)

        # التسكين اليدوي يتجاوز شروط العمر/الحفظ عمداً، لكن لا يتجاوز السعة
        if student.hall_id != hall.id and not hall.has_available_seats():
            messages.error(request, f'❌ {hall.name} مكتملة العدد ({hall.max_students} طالب)')
            return redirect('students:manual_assign', pk=pk)

        old_hall = student.hall.name if student.hall else 'بدون قاعة'

        student.hall   = hall
        student.status = Student.STATUS_ACTIVE
        student.save(update_fields=['hall', 'status'])

        messages.success(
            request,
            f'✅ تم تسكين {student.get_full_name()} في {hall.name} '
            f'(كان في: {old_hall})'
        )
        return redirect('students:list')
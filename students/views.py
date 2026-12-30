from accounts.role_permissions import has_extra_permission
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.mixins import LoginRequiredMixin
from core.pagination import paginate
from django.contrib import messages
from django.views import View
from django.db.models import Q, Count
from core.pagination import ConfiguredPaginator as Paginator
from django.db import transaction
from django.contrib.auth import login
from django.urls import reverse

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

        if user.is_general_manager or has_extra_permission(user, 'students'):
            return qs

        if user.is_general_supervisor:
            hall_ids = user.hall_assignments.values_list('hall_id', flat=True)
            return qs.filter(Q(hall_id__in=hall_ids) | Q(hall__general_supervisor=user) | Q(hall__isnull=True, status__in=['pending', 'rejected']))

        if user.is_hall_supervisor:
            return qs.filter(hall__supervisor=user)

        if user.is_teacher:
            return qs.filter(hall__teacher=user)

        return qs.none()

    def get_filtered_queryset(self, request):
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
            if not (age_group.isascii() and age_group.isdigit()):
                return students.none()
            students = students.filter(age_group__id=age_group)
        if hall_id:
            if not (hall_id.isascii() and hall_id.isdigit()):
                return students.none()
            students = students.filter(hall_id=hall_id)
        if search:
            students = students.filter(
                Q(first_name__icontains=search) |
                Q(last_name__icontains=search)  |
                Q(parent__first_name__icontains=search) |
                Q(parent__last_name__icontains=search)  |
                Q(parent__username__icontains=search)
            )

        return students

    def get(self, request):
        scope = self.get_base_queryset(request)
        students = self.get_filtered_queryset(request)

        paginator = Paginator(students, 10)
        page      = request.GET.get('page', 1)
        students  = paginator.get_page(page)

        halls = Hall.objects.filter(is_active=True)
        if request.user.is_general_supervisor and not has_extra_permission(request.user, 'students'):
            hall_ids = request.user.hall_assignments.values_list('hall_id', flat=True)
            halls = halls.filter(id__in=hall_ids)
        elif request.user.is_hall_supervisor and not has_extra_permission(request.user, 'students'):
            halls = halls.filter(supervisor=request.user)
        elif request.user.is_teacher and not has_extra_permission(request.user, 'students'):
            halls = halls.filter(teacher=request.user)

        context = {
            'students':   students,
            'can_bulk_assign': request.user.is_general_manager or request.user.is_general_supervisor or has_extra_permission(request.user, 'students', 'change'),
            'can_bulk_remove': request.user.is_general_manager or request.user.is_general_supervisor or has_extra_permission(request.user, 'students', 'delete'),
            'can_bulk_delete': request.user.is_general_manager or has_extra_permission(request.user, 'students', 'delete'),
            'halls':      halls,
            'age_groups': AgeGroup.objects.filter(is_active=True),
            'statuses':   Student.STATUS_CHOICES,
            'total':      paginator.count,
            'counts':     {r['status']: r['n'] for r in scope.values('status').annotate(n=Count('id'))},
            'removal_reasons': Student.REMOVAL_REASONS,
        }
        c = context['counts']
        context['can_bulk_actions'] = context['can_bulk_assign'] or context['can_bulk_remove'] or context['can_bulk_delete']
        context['count_current'] = sum(v for k, v in c.items() if k != Student.STATUS_WITHDRAWN)
        return render(request, 'students/list.html', context)


class StudentRegisterView(LoginRequiredMixin, View):
    template_name = 'students/register.html'

    def get(self, request):
        if not (
            request.user.is_parent or
            request.user.is_general_manager or
            request.user.is_general_supervisor or
            has_extra_permission(request.user, 'students', 'add')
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
        if not (request.user.is_parent or request.user.is_general_manager or request.user.is_general_supervisor or has_extra_permission(request.user, 'students', 'add')):
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied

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
            'evaluations': paginate(request, StudentEvaluation.objects.filter(student=student).order_by('-date'), key='evaluation_page', label='Evaluations'),
            'attendances': paginate(request, StudentAttendance.objects.filter(student=student).order_by('-date'), key='attendance_page', label='Attendance'),
            'followups': paginate(request, DailyFollowUp.objects.filter(hall=student.hall).order_by('-date'), key='followup_page', label='Follow-ups') if student.hall else [],
            'surahs':      student.memorized_surahs.all(),
        }
        return render(request, 'students/detail.html', context)


class BulkAssignHallView(GeneralSupervisorRequiredMixin, View):
    @transaction.atomic
    def post(self, request):
        scope = StudentListView().get_filtered_queryset(request)
        if request.POST.get('all_filtered') != '1':
            ids = {value for value in request.POST.getlist('student_ids') if value.isascii() and value.isdigit()}
            scope = scope.filter(pk__in=ids)
        scope = scope.filter(hall__isnull=True, status__in=['pending', 'rejected'])
        if scope.count() > 1000:
            messages.error(request, 'الحد الأقصى 1000 طالب في العملية. ضيّق البحث ثم أعد المحاولة.')
            return redirect('students:list')
        allowed_halls = Hall.objects.filter(is_active=True)
        if not (request.user.is_general_manager or has_extra_permission(request.user, 'students', 'change')):
            allowed_halls = allowed_halls.filter(
                Q(general_supervisor_assignments__supervisor=request.user) | Q(general_supervisor=request.user)).distinct()
        hall_ids = list(allowed_halls.values_list('pk', flat=True))
        # Lock candidate halls in a stable order so concurrent batches respect capacity.
        list(Hall.objects.select_for_update().filter(pk__in=hall_ids).order_by('pk'))
        student_ids = list(scope.values_list('pk', flat=True).distinct())
        students = Student.objects.select_for_update().filter(pk__in=student_ids).order_by('pk')
        assigned, failed, details = 0, 0, []
        for student in students:
            if student.hall_id or student.status not in ('pending', 'rejected'):
                continue
            hall, reason = auto_assign_hall(student, allowed_halls=hall_ids)
            if hall:
                assigned += 1
            else:
                failed += 1
                if len(details) < 5:
                    details.append(f'{student.get_full_name()}: {reason}')
        messages.success(request, f'تم تسكين {assigned} طالب. تعذّر تسكين {failed}. الطلاب المسكنون بالفعل لم يتغيروا.')
        if details:
            messages.warning(request, ' — '.join(details))
        query = request.GET.copy()
        query.pop('page', None)
        return redirect(reverse('students:list') + ('?' + query.urlencode() if query else ''))


class BulkStudentActionView(GeneralSupervisorRequiredMixin, View):
    @transaction.atomic
    def post(self, request):
        from django.utils import timezone
        from django.core.exceptions import PermissionDenied
        from django.urls import reverse
        action = request.POST.get('action')
        if action not in ('auto_assign', 'activate', 'deactivate', 'remove', 'delete'):
            messages.error(request, 'اختر إجراءً صالحاً للطلاب المحددين.')
            return redirect('students:list')
        if action == 'delete' and not (request.user.is_general_manager or has_extra_permission(request.user, 'students', 'delete')):
            raise PermissionDenied
        if action == 'auto_assign':
            return BulkAssignHallView().post(request)
        scope = StudentListView().get_filtered_queryset(request)
        if request.POST.get('all_filtered') != '1':
            ids = {value for value in request.POST.getlist('student_ids') if value.isascii() and value.isdigit()}
            scope = scope.filter(pk__in=ids)
        if scope.count() > 1000:
            messages.error(request, 'الحد الأقصى 1000 طالب. ضيّق البحث ثم أعد المحاولة.')
            return redirect('students:list')
        ids = list(scope.values_list('pk', flat=True).distinct())
        hall_ids = list(Student.objects.filter(pk__in=ids, hall__isnull=False).values_list('hall_id', flat=True))
        list(Hall.objects.select_for_update().filter(pk__in=hall_ids).order_by('pk'))
        changed, skipped = 0, 0
        for student in Student.objects.select_for_update().filter(pk__in=ids).order_by('pk'):
            if action == 'delete':
                if student.status != Student.STATUS_WITHDRAWN:
                    skipped += 1
                    continue
                if student.program_enrollments.filter(program_id='morning').exists():
                    skipped += 1
                    continue
                student.delete()
                changed += 1
                continue
            if student.status == Student.STATUS_WITHDRAWN:
                skipped += 1
                continue
            if action == 'activate':
                if student.status == Student.STATUS_ACTIVE or not student.hall_id or not student.hall.is_active or not student.hall.accepts_student(student)[0]:
                    skipped += 1
                    continue
                student.status = Student.STATUS_ACTIVE
            elif action == 'deactivate':
                if student.status != Student.STATUS_ACTIVE:
                    skipped += 1
                    continue
                student.status = Student.STATUS_INACTIVE
            else:
                student.last_hall = student.hall
                student.hall = None
                student.status = Student.STATUS_WITHDRAWN
                student.removed_at = timezone.now()
                student.removal_reason = 'other'
                student.removal_note = 'حذف جماعي من قائمة الطلاب'
            student.save()
            changed += 1
        verbs = {'activate': 'تنشيط', 'deactivate': 'إلغاء تنشيط', 'remove': 'حذف من الكشوف', 'delete': 'حذف نهائي'}
        messages.success(request, f'{verbs[action]}: تم تنفيذ الإجراء على {changed} طالب، وتخطي {skipped} لعدم انطباق الشروط.')
        if action == 'activate' and skipped:
            messages.info(request, 'التنشيط يتطلب تسكين الطالب في قاعة نشطة بها مكان وتناسبه. الطلاب النشطون بالفعل لا يتغيرون.')
        query = request.GET.copy()
        query.pop('page', None)
        return redirect(reverse('students:list') + ('?' + query.urlencode() if query else ''))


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
        if not settings.summer_enabled:
            return redirect('morning:parent_account') if settings.morning_enabled else render(request, 'students/registration_closed.html')
        if not settings.allow_registration:
            return render(request, 'students/registration_closed.html')

        return render(request, self.template_name, self._context(
            ParentRegisterForm(prefix='parent'), StudentRegistrationForm(prefix='student'), settings
        ))

    def post(self, request):
        if request.user.is_authenticated:
            return redirect('dashboard')

        settings = SiteSettings.get_settings()
        if not settings.summer_enabled:
            return redirect('morning:parent_account') if settings.morning_enabled else render(request, 'students/registration_closed.html')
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

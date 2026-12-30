from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from halls.models import Hall


# ════════════════════════════════════════════
#  Base
# ════════════════════════════════════════════

class BasePermissionMixin(UserPassesTestMixin):
    """
    - لو المستخدم غير مسجل: redirect لصفحة الدخول.
    - لو مسجل لكن ليس لديه صلاحية: 403 PermissionDenied.
    """
    def get_test_func(self):
        original = super().get_test_func()
        from .role_permissions import request_has_extra_permission
        return lambda: original() or request_has_extra_permission(self.request)

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return redirect('accounts:login')
        raise PermissionDenied("ليس لديك صلاحية للوصول إلى هذه الصفحة")


# ════════════════════════════════════════════
#  Mixins حسب الدور — من الأضيق للأوسع
# ════════════════════════════════════════════

class GeneralManagerRequiredMixin(BasePermissionMixin):
    def test_func(self):
        return (
            self.request.user.is_authenticated and
            self.request.user.is_general_manager
        )


class GeneralSupervisorRequiredMixin(BasePermissionMixin):
    """المدير العام + المشرف العام"""
    def test_func(self):
        user = self.request.user
        return user.is_authenticated and (
            user.is_general_manager or
            user.is_general_supervisor
        )


class HallSupervisorRequiredMixin(BasePermissionMixin):
    """المدير العام + المشرف العام + مشرف القاعة"""
    def test_func(self):
        user = self.request.user
        return user.is_authenticated and (
            user.is_general_manager or
            user.is_general_supervisor or
            user.is_hall_supervisor
        )


class TeacherRequiredMixin(BasePermissionMixin):
    """المدير العام + المشرف العام + المعلم"""
    def test_func(self):
        user = self.request.user
        return user.is_authenticated and (
            user.is_general_manager or
            user.is_general_supervisor or
            user.is_teacher
        )


class StaffRequiredMixin(BasePermissionMixin):
    """أي عضو في الطاقم (staff)"""
    def test_func(self):
        return (
            self.request.user.is_authenticated and
            self.request.user.is_staff_member
        )


class ParentRequiredMixin(BasePermissionMixin):
    def test_func(self):
        return (
            self.request.user.is_authenticated and
            self.request.user.is_parent
        )


# ════════════════════════════════════════════
#  دوال object-level permission
# ════════════════════════════════════════════

def _is_general_supervisor_for_hall(user, hall):
    """
    يتحقق من النظامين: الجديد (general_supervisor_assignments)
    والقديم (hall.general_supervisor) كـ fallback.
    """
    return (
        hall.general_supervisor_assignments.filter(supervisor=user).exists() or
        hall.general_supervisor_id == user.id
    )


def user_can_access_hall(user, hall, resource='halls'):
    if not user.is_authenticated:
        return False
    if hall.program_id == 'morning':
        return user.is_general_manager or (user.is_teacher and hall.teacher_id == user.pk)
    from .role_permissions import has_extra_permission
    if has_extra_permission(user, resource):
        return True
    if user.is_general_manager:
        return True
    if user.is_general_supervisor:
        return _is_general_supervisor_for_hall(user, hall)
    if user.is_hall_supervisor:
        return hall.supervisor_id == user.id
    if user.is_teacher:
        return hall.teacher_id == user.id
    return False


def user_can_access_student(user, student, resource='students'):
    if not user.is_authenticated:
        return False
    if student.program_id == 'morning':
        return (user.is_general_manager or (user.is_parent and student.parent_id == user.pk)
                or (user.is_teacher and student.hall_id and student.hall.teacher_id == user.pk))
    from .role_permissions import has_extra_permission
    if has_extra_permission(user, resource):
        return True
    if user.is_general_manager:
        return True
    if user.is_parent:
        return student.parent_id == user.id
    if not student.hall_id:
        # طالب غير مُسكَّن (في الانتظار / مرفوض):
        # يراه المشرف العام ليتمكن من تسكينه يدوياً
        return user.is_general_supervisor
    if user.is_general_supervisor:
        return _is_general_supervisor_for_hall(user, student.hall)
    if user.is_hall_supervisor:
        return student.hall.supervisor_id == user.id
    if user.is_teacher:
        return student.hall.teacher_id == user.id
    return False

# from django.contrib.auth.mixins import UserPassesTestMixin
# from django.core.exceptions import PermissionDenied
# from halls.models import Hall


# class BasePermissionMixin(UserPassesTestMixin):
#     def handle_no_permission(self):
#         raise PermissionDenied("ليس لديك صلاحية للوصول إلى هذه الصفحة")


# class GeneralManagerRequiredMixin(BasePermissionMixin):
#     def test_func(self):
#         return self.request.user.is_authenticated and self.request.user.is_general_manager


# class GeneralSupervisorRequiredMixin(BasePermissionMixin):
#     def test_func(self):
#         user = self.request.user
#         return user.is_authenticated and (
#             user.is_general_manager or
#             user.is_general_supervisor
#         )


# class HallSupervisorRequiredMixin(BasePermissionMixin):
#     def test_func(self):
#         user = self.request.user
#         return user.is_authenticated and (
#             user.is_general_manager or
#             user.is_general_supervisor or
#             user.is_hall_supervisor
#         )


# class TeacherRequiredMixin(BasePermissionMixin):
#     def test_func(self):
#         user = self.request.user
#         return user.is_authenticated and (
#             user.is_general_manager or
#             user.is_general_supervisor or
#             user.is_teacher
#         )


# class StaffRequiredMixin(BasePermissionMixin):
#     def test_func(self):
#         return self.request.user.is_authenticated and self.request.user.is_staff_member


# class ParentRequiredMixin(BasePermissionMixin):
#     def test_func(self):
#         return self.request.user.is_authenticated and self.request.user.is_parent


# def user_can_access_hall(user, hall):
#     if not user.is_authenticated:
#         return False
#     if user.is_general_manager:
#         return True
#     if user.is_general_supervisor:
#         return user.hall_assignments.filter(hall=hall).exists()
#     if user.is_hall_supervisor:
#         return hall.supervisor_id == user.id
#     if user.is_teacher:
#         return hall.teacher_id == user.id
#     return False


# def user_can_access_student(user, student):
#     if not user.is_authenticated:
#         return False
#     if user.is_general_manager:
#         return True
#     if user.is_general_supervisor:
#         return student.hall and user.hall_assignments.filter(hall=student.hall).exists()
#     if user.is_hall_supervisor:
#         return student.hall and student.hall.supervisor_id == user.id
#     if user.is_teacher:
#         return student.hall and student.hall.teacher_id == user.id
#     if user.is_parent:
#         return student.parent_id == user.id
#     return False

from django.shortcuts import render, redirect
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.views import View
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme

from .models import User, SiteSettings


class LoginView(View):
    template_name = 'registration/login.html'

    def _safe_next(self, request):
        nxt = request.POST.get('next') or request.GET.get('next') or ''
        if nxt and url_has_allowed_host_and_scheme(
            nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            return nxt
        return ''

    def get(self, request):
        if request.user.is_authenticated:
            return redirect('accounts:dashboard')
        return render(request, self.template_name, {
            'next': self._safe_next(request),
            'allow_registration': SiteSettings.get_settings().allow_registration,
        })

    def post(self, request):
        username = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''
        remember = request.POST.get('remember') == 'on'
        nxt      = self._safe_next(request)

        user = authenticate(request, username=username, password=password)

        if user:
            login(request, user)
            if not remember:
                request.session.set_expiry(0)  # تنتهي الجلسة بإغلاق المتصفح
            messages.success(request, f'مرحباً {user.get_full_name() or user.username} 👋')
            return redirect(nxt or 'accounts:dashboard')

        # حساب موجود لكنه موقوف؟ نوضح السبب بدل رسالة عامة
        inactive = User.objects.filter(username=username, is_active=False).exists()
        if inactive:
            messages.error(request, 'هذا الحساب موقوف حالياً — تواصل مع إدارة المقرأة')
        else:
            messages.error(request, 'اسم المستخدم / رقم الهاتف أو كلمة المرور غير صحيحة')

        return render(request, self.template_name, {
            'next': nxt,
            'username': username,
            'allow_registration': SiteSettings.get_settings().allow_registration,
        }, status=200)


class LogoutView(View):
    def post(self, request):
        logout(request)
        return redirect('accounts:login')


@method_decorator(login_required, name='dispatch')
class DashboardView(View):
    def get(self, request):
        user = request.user

        if user.is_general_manager:
            return redirect('dashboard:manager')
        elif user.is_general_supervisor:
            return redirect('dashboard:supervisor')
        elif user.is_hall_supervisor:
            return redirect('dashboard:hall_supervisor')
        elif user.is_teacher:
            from halls.models import Hall
            if SiteSettings.get_settings().morning_enabled and Hall.all_objects.filter(teacher=user, program_id='morning', is_active=True).exists() and not Hall.all_objects.filter(teacher=user, program_id='summer', is_active=True).exists():
                return redirect('morning:dashboard')
            return redirect('dashboard:teacher')
        elif user.is_parent:
            return redirect('dashboard:parent')

        # دور غير معروف — لا يوجد قالب لذلك، نخرجه برسالة واضحة بدل خطأ 500
        logout(request)
        messages.error(request, 'لم يتم تحديد دور لحسابك بعد — تواصل مع الإدارة')
        return redirect('accounts:login')
    
# from django.shortcuts import render, redirect
# from django.contrib.auth import login, logout, authenticate
# from django.contrib.auth.decorators import login_required
# from django.contrib import messages
# from django.views import View
# from django.utils.decorators import method_decorator
# from .models import User


# class LoginView(View):
#     template_name = 'accounts/login.html'

#     def get(self, request):
#         if request.user.is_authenticated:
#             return redirect('dashboard')
#         return render(request, self.template_name)

#     def post(self, request):
#         username = request.POST.get('username')
#         password = request.POST.get('password')
#         user     = authenticate(request, username=username, password=password)

#         if user:
#             login(request, user)
#             messages.success(request, f'مرحباً {user.get_full_name()} 👋')
#             return redirect('dashboard')

#         messages.error(request, 'اسم المستخدم أو كلمة المرور غير صحيحة')
#         return render(request, self.template_name)


# class LogoutView(View):
#     def post(self, request):
#         logout(request)
#         return redirect('accounts:login')


# @method_decorator(login_required, name='dispatch')
# class DashboardView(View):
#     def get(self, request):
#         user = request.user
#         context = {}

#         if user.is_general_manager:
#             return redirect('dashboard:manager')
#         elif user.is_general_supervisor:
#             return redirect('dashboard:supervisor')
#         elif user.is_hall_supervisor:
#             return redirect('dashboard:hall_supervisor')
#         elif user.is_teacher:
#             return redirect('dashboard:teacher')
#         elif user.is_parent:
#             return redirect('dashboard:parent')

#         return render(request, 'accounts/dashboard_base.html', context)

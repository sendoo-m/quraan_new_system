from django.contrib.auth import views as auth_views
from django.urls import path, include, reverse_lazy
from .views import LoginView, LogoutView, DashboardView

app_name = 'accounts'

urlpatterns = [
    path('login/', LoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('dashboard/', DashboardView.as_view(), name='dashboard'),
    path('password/', auth_views.PasswordChangeView.as_view(
        template_name='registration/password_change.html',
        success_url=reverse_lazy('accounts:password_done')), name='password_change'),
    path('password/done/', auth_views.PasswordChangeDoneView.as_view(
        template_name='registration/password_change.html',
        extra_context={'done': True}), name='password_done'),

    path('d/', include('accounts.urls_dashboard')),
    path('settings/', include('accounts.urls_settings')),
]
# from django.urls import path
# from . import views, views_dashboard

# app_name = 'accounts'

# urlpatterns = [
#     path('login/',    views.LoginView.as_view(),    name='login'),
#     path('logout/',   views.LogoutView.as_view(),   name='logout'),
#     path('',          views.DashboardView.as_view(), name='dashboard_redirect'),
# ]

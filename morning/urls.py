from django.urls import path
from evaluations.audio import upload_audio
from . import views

app_name = 'morning'
urlpatterns = [
    path('reports/', views.reports, name='reports'),
    path('search/', views.quick_search, name='quick_search'),
    path('assign-pending/', views.assign_pending, name='assign_pending'),
    path('account/', views.parent_account, name='parent_account'),
    path('templates/add/', views.template_create, name='template_create'),
    path('templates/<int:pk>/design/', views.template_design, name='template_design'),
    path('', views.dashboard, name='dashboard'),
    path('children/', views.portal, name='portal'),
    path('join/', views.enroll_morning, name='join'),
    path('join/<int:pk>/', views.enroll_morning, name='join_existing'),
    path('summer/<int:pk>/', views.enroll_summer, name='join_summer'),
    path('curriculum/', views.curriculum, name='curriculum'),
    path('halls/add/', views.hall_create, name='hall_create'),
    path('halls/<int:pk>/', views.hall_day, name='hall_day'),
    path('halls/<int:pk>/followup/', views.followup, name='followup'),
    path('evaluate/<int:pk>/', views.evaluate, name='evaluate'),
    path('clock/', views.teacher_clock, name='teacher_clock'),
    path('history/<int:pk>/', views.history, name='history'),
    path('monthly/', views.monthly, name='monthly'),
    path('monthly/<int:pk>/print/', views.batch_print, name='batch_print'),
    path('certificates/<int:pk>/', views.certificate, name='certificate'),
    path('audio/upload/', upload_audio, name='audio_upload'),
]

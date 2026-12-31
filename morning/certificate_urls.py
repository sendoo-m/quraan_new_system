from django.urls import path
from certificates.views import PublicFindView
from . import certificate_views as v
from . import views
from .certificate_workflow import distribute

app_name = 'certificates'
urlpatterns = [
    path('distribute/', distribute, name='distribute'),
    path('', v.home, name='home'),
    path('new/', v.create, name='create'),
    path('<int:pk>/design/', views.template_design, name='design'),
    path('<int:pk>/duplicate/', v.duplicate, name='duplicate'),
    path('<int:pk>/delete/', v.delete, name='delete'),
    path('<int:pk>/publish/', v.publish, name='publish'),
    path('<int:template_pk>/issue/', views.monthly, name='issue'),
    path('<int:pk>/print/', v.print_all, name='print_all'),
    path('wordings/add/', v.wording_add, name='wording_add'),
    path('wordings/<int:pk>/delete/', v.wording_delete, name='wording_delete'),
    path('mine/', v.mine, name='mine'),
    path('view/<int:pk>/', views.certificate, name='view'),
    path('find/', PublicFindView.as_view(program_code='morning'), name='find'),
]

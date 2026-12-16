from django.urls import path

from . import views as v

app_name = 'certificates'

urlpatterns = [
    path('manage/', v.CertificateHomeView.as_view(), name='home'),
    path('manage/distribute/', v.DistributeView.as_view(), name='distribute'),
    path('manage/new/', v.TemplateCreateView.as_view(), name='create'),
    path('manage/<int:pk>/design/', v.DesignerView.as_view(), name='design'),
    path('manage/<int:pk>/duplicate/', v.TemplateDuplicateView.as_view(), name='duplicate'),
    path('manage/<int:pk>/delete/', v.TemplateDeleteView.as_view(), name='delete'),
    path('manage/<int:pk>/publish/', v.TemplatePublishView.as_view(), name='publish'),
    path('manage/<int:pk>/issue/', v.IssueView.as_view(), name='issue'),
    path('manage/<int:pk>/print/', v.PrintAllView.as_view(), name='print_all'),
    path('manage/wordings/new/', v.WordingSaveView.as_view(), name='wording_add'),
    path('manage/wordings/<int:pk>/delete/', v.WordingDeleteView.as_view(), name='wording_delete'),
    path('view/<int:pk>/', v.CertificateView.as_view(), name='view'),
    path('mine/', v.MyCertificatesView.as_view(), name='mine'),
    path('', v.PublicFindView.as_view(), name='find'),
    path('c/<str:code>/', v.PublicCertificateView.as_view(), name='public_view'),
]

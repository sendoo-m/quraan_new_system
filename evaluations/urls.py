from django.urls import path
from . import views
from . import audio

app_name = 'evaluations'

urlpatterns = [
    path('audio/upload/', audio.upload_audio, name='audio_upload'),
    path('audio/<uuid:pk>/', audio.audio_file, name='audio'),
    path('followup/add/',                     views.AddFollowUpView.as_view(),              name='add_followup'),
    path('followup/<int:hall_id>/',           views.HallFollowUpListView.as_view(),         name='hall_followups'),
    path('evaluate/<int:student_id>/',        views.EvaluateStudentView.as_view(),          name='evaluate'),
    path('evaluate/hall/<int:hall_id>/',      views.EvaluateHallView.as_view(),             name='evaluate_hall'),
    path('evaluate/hall/',                    views.SelectHallForEvaluationView.as_view(),  name='evaluate_hall_select'),
    path('followup/all/',                     views.AllFollowUpsView.as_view(),             name='all_followups'),
    path('followups/<int:pk>/edit/',          views.EditFollowUpView.as_view(),             name='edit_followup'),
]

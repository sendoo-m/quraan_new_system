from django.urls import path
from . import views, views_manage as vm

app_name = 'students'

urlpatterns = [
    path('bulk-action/', views.BulkStudentActionView.as_view(), name='bulk_action'),
    path('bulk-assign/', views.BulkAssignHallView.as_view(), name='bulk_assign'),
    path('',                      views.StudentListView.as_view(),    name='list'),
    path('register/',             views.StudentRegisterView.as_view(),name='register'),
    path('<int:pk>/',             views.StudentDetailView.as_view(),  name='detail'),
    path('<int:pk>/update/',        views.StudentUpdateView.as_view(),   name='update'),   # ← جديد
    path('<int:pk>/assign-hall/', views.AssignHallView.as_view(),     name='assign_hall'),
    path('<int:pk>/transfer/',    views.TransferStudentView.as_view(),name='transfer'),
    path('<int:pk>/manual-assign/', views.ManualAssignHallView.as_view(), name='manual_assign'),
    path('<int:pk>/remove/',      vm.StudentRemoveView.as_view(),     name='remove'),
    path('<int:pk>/restore/',     vm.StudentRestoreView.as_view(),    name='restore'),
    path('<int:pk>/delete/',      vm.StudentDeleteView.as_view(),     name='delete'),
    path('duplicates/',           vm.DuplicatesView.as_view(),        name='duplicates'),
    path('duplicates/merge-parents/', vm.MergeParentsView.as_view(),  name='merge_parents'),
    path('duplicates/bulk-students/', vm.BulkStudentDuplicatesView.as_view(), name='duplicates_bulk_students'),
    path('duplicates/bulk-parents/',  vm.BulkMergeParentsView.as_view(),      name='duplicates_bulk_parents'),
    path('quick-search/',         vm.QuickSearchView.as_view(),       name='quick_search'),
]

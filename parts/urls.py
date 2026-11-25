from django.urls import path
from . import views

app_name = 'parts'
urlpatterns = [
    path('', views.part_list, name='list'),
    path('projects/', views.part_projects, name='projects'),
    path('model-projects/', views.model_projects, name='model_projects'),
    path('common/latest/', views.part_common_latest, name='common_latest'),
    path('common/save/', views.common_save, name='common_save'),
    path('common/<int:pk>/delete/', views.common_delete, name='common_delete'),
    path('categories/', views.category_list, name='category_list'),
    path('category/<int:pk>/', views.category_detail, name='category_detail'),
    path('category/save/', views.category_save, name='category_save'),
    path('category/<int:pk>/delete/', views.category_delete, name='category_delete'),
    path('batch/create/', views.parts_batch_create, name='batch_create'),
    path('<slug:project_slug>/batch/create/', views.parts_batch_create, name='batch_create_project'),
    path('<int:pk>/row/edit/', views.part_row_edit, name='row_edit'),
    path('<int:pk>/row/cancel/', views.part_row_cancel, name='row_cancel'),
    path('<slug:project_slug>/section/<str:kind>/', views.project_parts_section, name='project_section'),
    path('<slug:project_slug>/page/', views.part_page, name='page'),
    path('<slug:project_slug>/models/', views.model_page, name='model_page'),
    path('<slug:project_slug>/dxf/', views.dxf_page, name='dxf_page'),
    path('<slug:project_slug>/create/', views.part_create, name='create'),
    path('<int:pk>/edit/', views.part_edit, name='edit'),
    path('<int:pk>/delete/', views.part_delete, name='delete'),
]

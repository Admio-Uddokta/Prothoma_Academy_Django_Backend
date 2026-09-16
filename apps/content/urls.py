from django.urls import path
from . import views

app_name = 'content'

urlpatterns = [
    path('api/content/<int:content_id>/', views.get_course_content, name='get_course_content'),
    path('api/resource/<int:content_id>/', views.get_lesson_resource, name='get_lesson_resource'),
    path('api/module/<int:module_id>/save/', views.api_subject_save, name='api_subject_save'),
    path('api/lesson/<int:lesson_id>/save/', views.api_lesson_save, name='api_lesson_save'),
    path('api/module/<int:module_id>/ic/create/', views.api_ic_create, name='api_ic_create'),
    path('api/lesson/<int:lesson_id>/ic/create/', views.api_lesson_ic_create, name='api_lesson_ic_create'),
    path('api/ic/<int:ic_id>/update/', views.api_ic_update, name='api_ic_update'),
    path('api/ic/<int:ic_id>/delete/', views.api_ic_delete, name='api_ic_delete'),
]

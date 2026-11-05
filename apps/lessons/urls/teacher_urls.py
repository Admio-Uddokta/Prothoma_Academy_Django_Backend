from django.urls import path
from apps.lessons.views import api_ic_create
from apps.lessons.views import (
    LessonListView, ModuleListView, ModuleVideoLectureView, NextResourceIdView,
)

urlpatterns = [
    path("module/<int:module_id>/ic/create/", api_ic_create, name="api_ic_create"),
    path("modules/", ModuleListView.as_view(), name="teacher_module_list"),
    path("modules/create/", ModuleListView.as_view(), name="teacher_create_module"),
    path("modules/update/", ModuleListView.as_view(), name="teacher_update_module"),
    path("modules/delete/", ModuleListView.as_view(), name="teacher_delete_module"),
    path("lessons/", LessonListView.as_view(), name="teacher_lesson_list"),
    path("lessons/create/", LessonListView.as_view(), name="teacher_create_lesson"),
    path("lessons/update/", LessonListView.as_view(), name="teacher_update_lesson"),
    path("lessons/delete/", LessonListView.as_view(), name="teacher_delete_lesson"),
    path("next-resource-id/", NextResourceIdView.as_view(), name="teacher_next_resource_id"),
    path("module-video-lectures/", ModuleVideoLectureView.as_view(), name="teacher_module_video_lectures"),
]

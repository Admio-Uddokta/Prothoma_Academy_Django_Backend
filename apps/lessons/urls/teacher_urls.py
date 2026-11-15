from django.urls import path
from apps.lessons.views import (
    LessonListView,
    ModuleListView,
    ModuleVideoLectureView,
    NextResourceIdView,
)

urlpatterns = [
    path("modules/", ModuleListView.as_view(), name="teacher_module_list"),
    path("", LessonListView.as_view(), name="teacher_create_lesson"),
    path("next-resource-id/", NextResourceIdView.as_view(), name="teacher_next_resource_id"),
    path("module-video-lectures/", ModuleVideoLectureView.as_view(), name="teacher_module_video_lectures"),
]

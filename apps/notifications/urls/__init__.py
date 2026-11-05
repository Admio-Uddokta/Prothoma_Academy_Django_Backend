from .student_urls import urlpatterns as student_urlpatterns
from .teacher_urls import urlpatterns as teacher_urlpatterns

app_name = "notifications"

urlpatterns = student_urlpatterns + teacher_urlpatterns

__all__ = [
    "app_name",
    "urlpatterns",
    "student_urlpatterns",
    "teacher_urlpatterns",
]

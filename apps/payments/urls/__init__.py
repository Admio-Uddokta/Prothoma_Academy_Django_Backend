from .student_urls import urlpatterns as student_urlpatterns
from .teacher_urls import urlpatterns as teacher_urlpatterns

urlpatterns = student_urlpatterns + teacher_urlpatterns

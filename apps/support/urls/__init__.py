from django.urls import path
from apps.support.views import SupportTicketView
from .student_urls import urlpatterns as student_urlpatterns
from .teacher_urls import urlpatterns as teacher_urlpatterns

app_name = "support"

urlpatterns = [
    path("support-tickets/", SupportTicketView.as_view(), name="support_tickets"),
]

__all__ = [
    "app_name",
    "urlpatterns",
    "student_urlpatterns",
    "teacher_urlpatterns",
]

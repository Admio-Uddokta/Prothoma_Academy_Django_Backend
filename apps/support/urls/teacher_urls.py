from django.urls import path
from apps.support.views import SupportTicketView

urlpatterns = [
    path("", SupportTicketView.as_view(), name="teacher_support_tickets"),
]

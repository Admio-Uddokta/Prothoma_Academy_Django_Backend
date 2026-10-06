from django.urls import path
from .views import SupportTicketView


urlpatterns = [
    #=========================================#
    #          For Student Dashboard          #
    #=========================================#
    path("support-tickets/", SupportTicketView.as_view(), name="support_tickets"),



    #=========================================#
    #          For Teacher Dashboard          #
    #=========================================#
]
from django.urls import path
from apps.reviews.views import ReviewView


urlpatterns = [
    #=========================================#
    #          For Student Dashboard          #
    #=========================================#
    path("reviews/", ReviewView.as_view(), name="reviews_list"),
    
    #=========================================#
    #          For Teacher Dashboard          #
    #=========================================#
]
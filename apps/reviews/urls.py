from django.urls import path
from apps.reviews.views import ReviewView


urlpatterns = [
    path("reviews/", ReviewView.as_view(), name="reviews_list"),
    
]
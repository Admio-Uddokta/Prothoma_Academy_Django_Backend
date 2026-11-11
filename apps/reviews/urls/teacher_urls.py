from django.urls import path
from apps.reviews.views import ReviewView

urlpatterns = [
    path("", ReviewView.as_view(), name="teacher_review_list"),
    path("<int:pk>/", ReviewView.as_view(), name="teacher_review_update"),
]

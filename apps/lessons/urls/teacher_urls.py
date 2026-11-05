from django.urls import path
from apps.lessons.views import api_ic_create

urlpatterns = [
    path("module/<int:module_id>/ic/create/", api_ic_create, name="api_ic_create"),
]

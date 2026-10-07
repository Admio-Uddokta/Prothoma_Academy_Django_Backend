from django.urls import path
from . import views

app_name = 'content'

urlpatterns = [
    path('api/module/<int:module_id>/ic/create/', views.api_ic_create, name='api_ic_create'),
]

from django.urls import path
from apps.lessons.views import ModuleDetailView

urlpatterns = [
    path('module-details/<int:module_id>/', ModuleDetailView.as_view(), name='module_details'),
    
]
from django.urls import path
from apps.lessons.views import ModuleContentDetailView, ModuleDetailView

urlpatterns = [
    path('student/module-details/<int:module_id>/', ModuleDetailView.as_view(), name='module_details'),
    path(
        'student/module-content/<str:content_type>/<int:content_id>/details/',
        ModuleContentDetailView.as_view(),
        name='module_content_details',
    ),
    
]

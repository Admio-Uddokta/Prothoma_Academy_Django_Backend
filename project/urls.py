from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.views.static import serve
from apps.content.dashboard import admin_dashboard, admin_root_redirect

urlpatterns = [
    path('admin/', admin.site.admin_view(admin_root_redirect), name='admin_root'),
    path('admin/dashboard/', admin.site.admin_view(admin_dashboard), name='admin_dashboard'),
    path('admin/', admin.site.urls),
    path('', include(('apps.content.urls', 'content'), namespace='content')),
    path('api/', include(('apps.authentication.urls', 'authentication'), namespace='authentication')),
    path('api/', include(('apps.courses.urls', 'courses'), namespace='courses')),
    path('api/', include(('apps.lessons.urls', 'lessons'), namespace='lessons')),
    path('api/', include(('apps.reviews.urls', 'reviews'), namespace='reviews')),
    path('api/', include(('apps.notifications.urls', 'notifications'), namespace='notifications')),
    path('api/', include(('apps.mcqs.urls', 'mcqs'), namespace='mcqs')),
    path('api/', include(('apps.payments.urls', 'payments'), namespace='payments')),
    path('api/', include(('apps.support.urls', 'support'), namespace='support')),
    path('api/', include(('apps.teacher_dashboard.urls', 'apps.teacher_dashboard'), namespace='teacher_dashboard')),
    path('api/', include(('apps.student_dashboard.urls', 'apps.student_dashboard'), namespace='student_dashboard')),
    path('api/', include(('apps.access_management.urls', 'access_management'), namespace='access_management')),
    # path('api/access_management/', include(('apps.access_management.urls', 'access_management_alt'), namespace='access_management_alt')),
    path('api/administrator/', include(('apps.access_management.urls', 'administrator'), namespace='administrator')),
    path('api/monitor/', include(('apps.monitor.urls', 'monitor'), namespace='monitor')),
    path('api/operations/', include(('apps.operations.urls', 'operations'), namespace='operations')),
    path('api/learning-management/', include(('apps.learning_management.urls', 'learning_management'), namespace='learning_management')),
    path('api/content-management/', include(('apps.content_management.urls', 'content_management'), namespace='content_management')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# In production, static() does not serve media when DEBUG=False.
# This keeps uploaded files accessible behind Gunicorn (suitable for small/demo deployments).
if not settings.DEBUG:
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]

from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.views.static import serve
from apps.operations.dashboard import admin_dashboard, admin_root_redirect

urlpatterns = [
    path('admin/', admin.site.admin_view(admin_root_redirect), name='admin_root'),
    path('admin/dashboard/', admin.site.admin_view(admin_dashboard), name='admin_dashboard'),
    path('admin/', admin.site.urls),

    # 1. Student Endpoints
    path('api/student/', include([
        path('authentication/', include('apps.authentication.urls.student_urls')),
        path('courses/', include('apps.courses.urls.student_urls')),
        path('lessons/', include('apps.lessons.urls.student_urls')),
        path('mcqs/', include('apps.mcqs.urls.student_urls')),
        path('payments/', include('apps.payments.urls.student_urls')),
        path('notifications/', include('apps.notifications.urls.student_urls')),
        path('support/', include('apps.support.urls.student_urls')),
        path('reviews/', include('apps.reviews.urls.student_urls')),
        path('dashboard/', include(('apps.student_dashboard.urls', 'apps.student_dashboard'), namespace='student_dashboard')),
    ])),

    # 2. Teacher & Management Endpoints
    path('api/teacher/', include([
        path('authentication/', include('apps.authentication.urls.teacher_urls')),
        path('courses/', include('apps.courses.urls.teacher_urls')),
        path('lessons/', include('apps.lessons.urls.teacher_urls')),
        path('mcqs/', include('apps.mcqs.urls.teacher_urls')),
        path('payments/', include('apps.payments.urls.teacher_urls')),
        path('notifications/', include('apps.notifications.urls.teacher_urls')),
        path('support/', include('apps.support.urls.teacher_urls')),
        path('reviews/', include('apps.reviews.urls.teacher_urls')),
        path('dashboard/', include(('apps.teacher_dashboard.urls', 'apps.teacher_dashboard'), namespace='teacher_dashboard')),
        path('access-management/', include(('apps.access_management.urls', 'access_management'), namespace='access_management')),
        path('monitor/', include(('apps.monitor.urls', 'monitor'), namespace='monitor')),
        path('operations/', include(('apps.operations.urls', 'operations'), namespace='operations')),
    ])),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

if not settings.DEBUG:
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]

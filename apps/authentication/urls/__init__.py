from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .student_urls import urlpatterns as student_urlpatterns
from .teacher_urls import urlpatterns as teacher_urlpatterns

urlpatterns = [
    # =========================================#
    #          JWT Token Refresh              #
    # =========================================#
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh_alias"),
] + teacher_urlpatterns + student_urlpatterns

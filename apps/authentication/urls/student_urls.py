from django.urls import path

from apps.authentication.views.student import (
    StudentActiveSessionView,
    StudentChangePasswordView,
    StudentContactOTPView,
    StudentForgotPasswordView,
    StudentGoogleOAuthLoginView,
    StudentLoginView,
    StudentLogoutView,
    StudentProfileView,
    StudentRegisterView,
    StudentResendOTPView,
    StudentResetPasswordView,
    StudentVerifyOTPView,
)
from apps.authentication.views.teacher import TeacherDirectoryView
from rest_framework_simplejwt.views import TokenRefreshView

urlpatterns = [
    path("register/", StudentRegisterView.as_view(), name="student_register"),
    path("verify-otp/", StudentVerifyOTPView.as_view(), name="student_verify_otp"),
    path("resend-otp/", StudentResendOTPView.as_view(), name="student_resend_otp"),
    path("login/", StudentLoginView.as_view(), name="student_login"),
    path("google-oauth/", StudentGoogleOAuthLoginView.as_view(), name="student_google_oauth"),
    path("forgot-password/", StudentForgotPasswordView.as_view(), name="student_forgot_password"),
    path("reset-password/", StudentResetPasswordView.as_view(), name="student_reset_password"),
    path("change-password/", StudentChangePasswordView.as_view(), name="student_change_password"),
    path("logout/", StudentLogoutView.as_view(), name="student_logout"),
    path("active-session/", StudentActiveSessionView.as_view(), name="student_active_session"),
    path("profile/", StudentProfileView.as_view(), name="student_profile"),
    path("contact-otp/", StudentContactOTPView.as_view(), name="student_contact_otp"),
    path("teacher-list/", TeacherDirectoryView.as_view(), name="teacher_list"),
    path("teacher-profile/<int:pk>/", TeacherDirectoryView.as_view(), name="teacher_profile_detail"),

    # =========================================#
    #          JWT Token Refresh              #
    # =========================================#
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
]


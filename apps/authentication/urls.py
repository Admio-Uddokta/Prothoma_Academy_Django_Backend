from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from apps.authentication.views import (
    TeacherGoogleOAuthLoginView,
    ForgotPasswordView,
    LoginView,
    LogoutView,
    StudentActiveSessionView,
    StudentChangePasswordView,
    StudentContactOTPView,
    StudentGoogleOAuthLoginView,
    StudentForgotPasswordView,
    StudentLoginView,
    StudentLogoutView,
    StudentProfileView,
    StudentRegisterView,
    StudentResetPasswordView,
    StudentResendOTPView,
    StudentVerifyOTPView,
    RegisterView,
    ResetPasswordView,
    ResendOTPView,
    VerifyOTPView,
    ChangePasswordView,
    TeacherDirectoryView,
    SettingsProfileView,
    SettingsContactOTPView,
)

app_name = "authentication"

urlpatterns = [

    #=========================================#
    #          Settings (Figma Unified)       #
    #=========================================#
    path("settings/profile/", SettingsProfileView.as_view(), name="settings_profile"),
    path("settings/change-password/", ChangePasswordView.as_view(), name="settings_change_password"),
    path("settings/contact-otp/", SettingsContactOTPView.as_view(), name="settings_contact_otp"),
    path("auth/settings/profile/", SettingsProfileView.as_view(), name="settings_profile_alias"),
    path("auth/settings/change-password/", ChangePasswordView.as_view(), name="settings_change_password_alias"),
    path("auth/settings/contact-otp/", SettingsContactOTPView.as_view(), name="settings_contact_otp_alias"),

    #=========================================#
    #          JWT Token Refresh              #
    #=========================================#
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh_alias"),

    #=========================================#
    #          For Teacher Dashboard          #
    #=========================================#
    path("teacher/auth/register/", RegisterView.as_view(), name="teacher_register"),
    path("teacher/auth/verify-otp/", VerifyOTPView.as_view(), name="teacher_verify_otp"),
    path("teacher/auth/resend-otp/", ResendOTPView.as_view(), name="teacher_resend_otp"),
    path("teacher/auth/login/", LoginView.as_view(), name="teacher_login"),
    path("teacher/auth/google-oauth/", TeacherGoogleOAuthLoginView.as_view(), name="teacher_google_oauth"),
    path("teacher/auth/forgot-password/", ForgotPasswordView.as_view(), name="teacher_forgot_password"),
    path("teacher/auth/reset-password/", ResetPasswordView.as_view(), name="teacher_reset_password"),
    path("teacher/auth/logout/", LogoutView.as_view(), name="teacher_logout"),


    #=========================================#
    #          For Student Dashboard          #
    #=========================================#
    path("student/auth/register/", StudentRegisterView.as_view(), name="student_register"),
    path("student/auth/verify-otp/", StudentVerifyOTPView.as_view(), name="student_verify_otp"),
    path("student/auth/resend-otp/", StudentResendOTPView.as_view(), name="student_resend_otp"),
    path("student/auth/login/", StudentLoginView.as_view(), name="student_login"),
    path("student/auth/google-oauth/", StudentGoogleOAuthLoginView.as_view(), name="student_google_oauth"),
    path("student/auth/forgot-password/", StudentForgotPasswordView.as_view(), name="student_forgot_password"),
    path("student/auth/reset-password/", StudentResetPasswordView.as_view(), name="student_reset_password"),
    path("student/auth/change-password/", StudentChangePasswordView.as_view(), name="student_change_password"),
    path("student/auth/logout/", StudentLogoutView.as_view(), name="student_logout"),
    path("student/active-session/", StudentActiveSessionView.as_view(), name="student_active_session"),
    path("student/profile/", StudentProfileView.as_view(), name="student_profile"),
    path("student/contact-otp/", StudentContactOTPView.as_view(), name="student_contact_otp"),

    path("student/teacher-list/", TeacherDirectoryView.as_view(), name="teacher_list"),
    path("student/teacher-profile/<int:pk>/", TeacherDirectoryView.as_view(), name="teacher_profile_detail"),

]

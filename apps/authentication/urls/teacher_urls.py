from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from apps.authentication.views.teacher import (
    ChangePasswordView,
    ForgotPasswordView,
    LoginView,
    LogoutView,
    RegisterView,
    ResendOTPView,
    ResetPasswordView,
    SettingsContactOTPView,
    SettingsProfileView,
    TeacherGoogleOAuthLoginView,
    VerifyOTPView,
)

urlpatterns = [
    # Settings (Figma Unified)
    path("settings/profile/", SettingsProfileView.as_view(), name="settings_profile"),
    path("settings/change-password/", ChangePasswordView.as_view(), name="settings_change_password"),
    path("settings/contact-otp/", SettingsContactOTPView.as_view(), name="settings_contact_otp"),

    # Teacher Auth
    path("register/", RegisterView.as_view(), name="teacher_register"),
    path("verify-otp/", VerifyOTPView.as_view(), name="teacher_verify_otp"),
    path("resend-otp/", ResendOTPView.as_view(), name="teacher_resend_otp"),
    path("login/", LoginView.as_view(), name="teacher_login"),
    path("google-oauth/", TeacherGoogleOAuthLoginView.as_view(), name="teacher_google_oauth"),
    path("forgot-password/", ForgotPasswordView.as_view(), name="teacher_forgot_password"),
    path("reset-password/", ResetPasswordView.as_view(), name="teacher_reset_password"),
    path("logout/", LogoutView.as_view(), name="teacher_logout"),

    # =========================================#
    #          JWT Token Refresh              #
    # =========================================#
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh_alias"),
]

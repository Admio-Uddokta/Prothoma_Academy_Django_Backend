from django.urls import path

from apps.authentication.views import (
    FirebaseGoogleLoginView,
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
    TeacherProfileView,
    ChangePasswordView,
    TeacherDirectoryView,
)

app_name = "authentication"

urlpatterns = [
    path("teacher-profile-list/", TeacherDirectoryView.as_view(), name="teacher_profile_list"),

    # Teacher Urls
    path("auth/register/", RegisterView.as_view(), name="teacher_register"),
    path("auth/verify-otp/", VerifyOTPView.as_view(), name="teacher_verify_otp"),
    path("auth/resend-otp/", ResendOTPView.as_view(), name="teacher_resend_otp"),
    path("auth/login/", LoginView.as_view(), name="teacher_login"),
    path("auth/firebase-google-auth/", FirebaseGoogleLoginView.as_view(), name="teacher_firebase_google_auth"),
    path("auth/forgot-password/", ForgotPasswordView.as_view(), name="teacher_forgot_password"),
    path("auth/reset-password/", ResetPasswordView.as_view(), name="teacher_reset_password"),
    path("logout/", LogoutView.as_view(), name="teacher_logout"),
    path("profile/", TeacherProfileView.as_view(), name="teacher_profile"),
    path("change-password/", ChangePasswordView.as_view(), name="teacher_change_password"),
    path("update-profile/", TeacherProfileView.as_view(), name="teacher_update_profile"),


    # Student Urls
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

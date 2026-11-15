import logging
from django.conf import settings
from django.core.mail import send_mail

from apps.authentication.utils.common import OTP_VALIDITY_MINUTES

logger = logging.getLogger(__name__)


def send_verification_email(user, otp_code, recipient=None):
    subject = "Verify your Account"
    html_message = f"""
            Hello {user.get_full_name() or user.email},

            Welcome!

            Your email verification OTP is:

            {otp_code}

            This OTP is valid for {OTP_VALIDITY_MINUTES} minutes.

            If you did not create this account, please ignore this email.

            Thanks,
            {settings.SITE_NAME}
            """
    return send_mail(
        subject=subject,
        message=html_message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[recipient or user.email],
        fail_silently=False,
    )


def forgot_password_email(user, otp_code):
    subject = "Reset Your Password"
    html_message = f"""
            Hello {user.get_full_name() or user.email},

            Your password reset OTP is:

            {otp_code}

            This OTP is valid for {OTP_VALIDITY_MINUTES} minutes.

            If you did not request this, please ignore this email.

            Thanks,
            {settings.SITE_NAME}
            """
    return send_mail(
        subject=subject,
        message=html_message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        html_message=html_message,
        fail_silently=False,
    )


def send_security_otp_email(user, otp_code, recipient=None):
    subject = f"Security Verification Code - {settings.SITE_NAME}"
    html_message = f"""
            Hello {user.get_full_name() or user.email},

            Your security verification OTP to update your contact information is:

            {otp_code}

            This OTP is valid for {OTP_VALIDITY_MINUTES} minutes.

            If you did not request this change, please ignore this email or secure your account.

            Thanks,
            {settings.SITE_NAME}
            """
    return send_mail(
        subject=subject,
        message=html_message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[recipient or user.email],
        html_message=html_message,
        fail_silently=False,
    )

"""
Teacher authentication utility shims (backward compatibility).
"""
from apps.authentication.services.otp_service import send_user_otp
from apps.authentication.utils.emails import (
    forgot_password_email,
    send_security_otp_email,
    send_verification_email,
)

__all__ = [
    "send_verification_email",
    "forgot_password_email",
    "send_security_otp_email",
    "send_user_otp",
]

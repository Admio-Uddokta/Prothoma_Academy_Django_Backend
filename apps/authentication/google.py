import logging
import mimetypes
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import urlopen

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import IntegrityError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from rest_framework import status

from apps.authentication.models import AuthProvider, User, UserRole

logger = logging.getLogger(__name__)


class GoogleOAuthConfigurationError(RuntimeError):
    """Raised when the Google web client ID has not been configured."""


def verify_google_id_token(token):
    """Verify a Google Identity Services/OpenID Connect ID token."""
    client_id = getattr(settings, "GOOGLE_OAUTH_CLIENT_ID", "")
    if not client_id:
        raise GoogleOAuthConfigurationError(
            "GOOGLE_OAUTH_CLIENT_ID is not configured."
        )

    return google_id_token.verify_oauth2_token(
        token,
        google_requests.Request(),
        client_id,
    )


def save_remote_image_to_field(field_file, image_url, filename_prefix):
    """Download an image from a URL and save it to a FileField/ImageField."""
    if not image_url:
        return False

    try:
        with urlopen(image_url, timeout=10) as response:
            content = response.read()
            content_type = (response.headers.get("Content-Type") or "").split(";")[0].strip()
    except (URLError, ValueError, TimeoutError, OSError) as exc:
        logger.warning("Unable to fetch remote profile image from %s: %s", image_url, exc)
        return False

    extension = mimetypes.guess_extension(content_type) or ".jpg"
    parsed = urlparse(image_url)
    filename = f"{filename_prefix}{extension}"
    if parsed.path:
        basename = parsed.path.rsplit("/", 1)[-1]
        if "." in basename:
            filename = basename

    try:
        field_file.save(filename, ContentFile(content), save=False)
        return True
    except Exception as exc:
        logger.warning("Unable to attach remote profile image %s: %s", image_url, exc)
        return False


def apply_google_profile(user, profile, *, full_name="", address=None, profile_picture_url=""):
    """Update User and Profile instances with Google OAuth metadata."""
    updated_user_fields = []
    if full_name and user.full_name != full_name:
        user.full_name = full_name
        updated_user_fields.append("full_name")
    if not user.is_active:
        user.is_active = True
        updated_user_fields.append("is_active")
    if not user.is_verified:
        user.is_verified = True
        updated_user_fields.append("is_verified")
    if updated_user_fields:
        user.save(update_fields=updated_user_fields)

    profile_changed = False
    if full_name and getattr(profile, "full_name", "") != full_name:
        profile.full_name = full_name
        profile_changed = True
    if address is not None and hasattr(profile, "address") and getattr(profile, "address", "") != address:
        profile.address = address
        profile_changed = True

    if profile_picture_url and hasattr(profile, "profile_picture") and not profile.profile_picture:
        profile_changed = save_remote_image_to_field(
            profile.profile_picture,
            profile_picture_url,
            f"profile_{user.pk}",
        ) or profile_changed

    if profile_changed:
        profile.save()

    return profile


def authenticate_google_user(data, expected_role):
    """
    Unified Google OAuth authentication & registration handler for both Student and Teacher.

    Returns:
        (user, created, error_message, http_status_code)
    """
    id_token = data.get("credential") or data.get("id_token")
    if not id_token:
        return None, False, "Google credential is required.", status.HTTP_400_BAD_REQUEST

    try:
        decoded_token = verify_google_id_token(id_token)
    except GoogleOAuthConfigurationError:
        return None, False, "Google sign-in is not configured.", status.HTTP_503_SERVICE_UNAVAILABLE
    except Exception:
        return None, False, "Invalid Google credential.", status.HTTP_400_BAD_REQUEST

    email = (decoded_token.get("email") or "").strip()
    google_id = (decoded_token.get("sub") or "").strip()
    if not email or not google_id:
        return None, False, "Google account email or subject is missing.", status.HTTP_400_BAD_REQUEST
    if decoded_token.get("email_verified") is not True:
        return None, False, "The Google account email is not verified.", status.HTTP_400_BAD_REQUEST

    full_name = (data.get("full_name") or decoded_token.get("name") or "").strip()
    address = (data.get("address") or decoded_token.get("address") or "").strip()
    profile_picture_url = (data.get("profile_picture_url") or decoded_token.get("picture") or "").strip()
    normalized_email = email.lower()

    user = User.objects.filter(google_id=google_id).first() or User.objects.filter(email__iexact=normalized_email).first()
    created = False
    role_label = "student" if expected_role == UserRole.STUDENT else "teacher"

    if user is None:
        user = User.objects.create_user(
            email=normalized_email,
            phone_number="",
            full_name=full_name,
            role=expected_role,
            is_active=True,
            is_verified=True,
            auth_provider=AuthProvider.GOOGLE,
            google_id=google_id,
        )
        user.set_unusable_password()
        user.save()
        created = True
    else:
        if user.role != expected_role:
            return None, False, f"This account is not registered as a {role_label}.", status.HTTP_400_BAD_REQUEST
        if user.google_id and user.google_id != google_id:
            return None, False, "This email is already linked to another Google account.", status.HTTP_400_BAD_REQUEST

        update_fields = []
        if not user.is_active:
            user.is_active = True
            update_fields.append("is_active")
        if not user.is_verified:
            user.is_verified = True
            update_fields.append("is_verified")
        if user.google_id != google_id:
            user.google_id = google_id
            update_fields.append("google_id")
        if user.auth_provider != AuthProvider.GOOGLE:
            user.auth_provider = AuthProvider.GOOGLE
            update_fields.append("auth_provider")
        if update_fields:
            user.save(update_fields=update_fields)

    # Attach / update role profile
    try:
        if expected_role == UserRole.STUDENT:
            from apps.student_dashboard.models import StudentProfile
            profile, _ = StudentProfile.objects.update_or_create(
                user=user,
                defaults={"full_name": full_name or user.full_name, "phone_number": user.phone_number},
            )
            apply_google_profile(user, profile, full_name=full_name or user.full_name, profile_picture_url=profile_picture_url)
        else:
            from apps.teacher_dashboard.models import TeacherProfile
            profile, _ = TeacherProfile.objects.update_or_create(
                user=user,
                defaults={
                    "full_name": full_name or user.full_name,
                    "phone_number": user.phone_number,
                    "address": address,
                },
            )
            apply_google_profile(
                user,
                profile,
                full_name=full_name or user.full_name,
                address=address,
                profile_picture_url=profile_picture_url,
            )
    except IntegrityError:
        pass

    return user, created, None, None

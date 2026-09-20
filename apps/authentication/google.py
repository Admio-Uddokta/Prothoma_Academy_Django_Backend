from django.conf import settings
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token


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

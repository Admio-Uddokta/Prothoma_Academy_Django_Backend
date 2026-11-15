from django.http import QueryDict
from rest_framework import status
from rest_framework.response import Response


def get_teacher_profile_or_404(request, *, use_api_response=False):
    """
    Guard helper for teacher views.
    Returns:
        (profile, None) if user has teacher_profile or is staff/superuser.
        (None, error_response) with 404 if user has no teacher_profile and is not staff.
    """
    user = request.user
    profile = getattr(user, "teacher_profile", None)
    if not profile and not (user.is_staff or user.is_superuser):
        if use_api_response:
            from apps.authentication.utils.common import api_response
            return None, api_response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return None, Response(
            {"message": "Teacher profile not found."},
            status=status.HTTP_404_NOT_FOUND,
        )
    return profile, None


def _copy_request_data(data):
    """Make request data mutable without deep-copying uploaded file handles."""
    if isinstance(data, QueryDict):
        copied = QueryDict("", mutable=True, encoding=data.encoding)
        for key, values in data.lists():
            copied.setlist(key, values)
        return copied
    return dict(data)


def calculate_trend(current_value, previous_value, *, decimal_places=2, zero_prefix=""):
    """
    Calculate percentage trend between current and previous values with +/- prefix.
    Supports 1-decimal and 2-decimal formatting.
    """
    curr = float(current_value or 0)
    prev = float(previous_value or 0)
    if prev > 0:
        percent = ((curr - prev) / prev) * 100
        sign = "+" if percent >= 0 else ""
        return f"{sign}{percent:.{decimal_places}f}%"
    elif curr > 0:
        return f"+100.{'0' * decimal_places}%"
    return f"{zero_prefix}0.{'0' * decimal_places}%"

"""
apps/access_management/common.py

Common helper utilities and functions for the Access Management module:
- Pagination helper with dynamic page link generation (_paginate, _build_page_link)
- User Management statistics cards calculation (get_user_management_stats, ROLES_STATS_CONFIG)
"""

from datetime import timedelta
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.utils.urls import replace_query_param

from apps.authentication.models import User, UserRole


def _parse_date_or_400(raw, param_name):
    """Parse a 'YYYY-MM-DD' date string.

    Raises a DRF ValidationError (handled as HTTP 400) on invalid input
    instead of letting a raw string reach the ORM and crash with a 500.
    """
    try:
        parsed = parse_date(str(raw).strip())
    except ValueError:
        # e.g. month/day out of range ('2026-13-99') — treat as invalid input
        parsed = None
    if parsed is None:
        raise DRFValidationError({param_name: f"Invalid date '{raw}'. Use YYYY-MM-DD format."})
    return parsed


def filter_by_date_range(
    queryset,
    params,
    field_name="created_at",
    *,
    date_param_names=("date", "select_date", "selected_date"),
    start_param_names=("date_from", "start_date"),
    end_param_names=("date_to", "end_date"),
):
    """
    Applies single-date or date-range filtering to a queryset.
    Supports ISO datetimes, 'YYYY-MM-DD', or date strings.
    """
    date_val = None
    for name in date_param_names:
        val = params.get(name)
        if val:
            date_val = str(val).strip().split("T")[0]
            break

    start_val = None
    for name in start_param_names:
        val = params.get(name)
        if val:
            start_val = str(val).strip().split("T")[0]
            break

    end_val = None
    for name in end_param_names:
        val = params.get(name)
        if val:
            end_val = str(val).strip().split("T")[0]
            break

    if start_val or end_val:
        if start_val:
            p_start = _parse_date_or_400(start_val, "start_date")
            queryset = queryset.filter(**{f"{field_name}__date__gte": p_start})
        if end_val:
            p_end = _parse_date_or_400(end_val, "end_date")
            queryset = queryset.filter(**{f"{field_name}__date__lte": p_end})
    elif date_val:
        p_date = _parse_date_or_400(date_val, "date")
        queryset = queryset.filter(**{f"{field_name}__date": p_date})

    return queryset


def filter_by_int_id(queryset, params, param_names, field_name):
    """
    Applies integer/ID filter if any of param_names is provided and numeric.
    param_names can be a string or a tuple of alias names.
    """
    if isinstance(param_names, str):
        param_names = (param_names,)
    for name in param_names:
        val = params.get(name)
        if val is not None and str(val).isdigit():
            return queryset.filter(**{field_name: int(val)})
    return queryset


def filter_by_exact(queryset, params, param_names, field_name, *, exclude_values=("all", "")):
    """
    Applies case-insensitive exact string match if parameter is provided.
    """
    if isinstance(param_names, str):
        param_names = (param_names,)
    for name in param_names:
        val = params.get(name)
        if val is not None:
            clean_val = str(val).strip()
            if clean_val and clean_val.lower() not in exclude_values:
                return queryset.filter(**{f"{field_name}__iexact": clean_val})
    return queryset


def get_object_or_404_response(
    queryset,
    not_found_message="Item not found.",
    *,
    use_api_response=False,
    **kwargs,
):
    """
    Look up an object from queryset by kwargs.
    Returns:
        (object, None) if found.
        (None, error_response) with 404 and {"message": not_found_message} if not found.
    """
    if hasattr(queryset, "filter"):
        obj = queryset.filter(**kwargs).first() if kwargs else queryset.first()
    else:
        obj = queryset

    if not obj:
        if use_api_response:
            from apps.authentication.utils.common import api_response
            return None, api_response(
                {"message": not_found_message},
                status=status.HTTP_404_NOT_FOUND,
            )
        return None, Response(
            {"message": not_found_message},
            status=status.HTTP_404_NOT_FOUND,
        )

    return obj, None


def save_serializer_or_400(
    serializer,
    success_message="Saved successfully",
    *,
    read_serializer_cls=None,
    status_code=status.HTTP_200_OK,
    save_kwargs=None,
    context=None,
    use_api_response=False,
):
    """
    Validates a serializer, saves it, and returns a formatted Response.
    If valid:
        returns Response({"message": success_message, "data": serialized_data}, status=status_code)
    If invalid:
        returns Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    """
    if serializer.is_valid():
        save_kwargs = save_kwargs or {}
        instance = serializer.save(**save_kwargs)
        if read_serializer_cls:
            data = read_serializer_cls(instance, context=context).data
        else:
            data = serializer.data

        if use_api_response:
            from apps.authentication.utils.common import api_response
            return api_response(
                {"message": success_message, "data": data},
                status=status_code,
            )

        return Response(
            {"message": success_message, "data": data},
            status=status_code,
        )

    if use_api_response:
        from apps.authentication.utils.common import api_response
        return api_response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class HybridImageField(serializers.Field):
    """
    Serializer field that accepts:
    - An uploaded binary image file (validated via serializers.ImageField)
    - A local storage path string (e.g. 'course_covers/cover_image_123_pic.png')
    - A remote image URL string (e.g. 'https://example.com/cover.jpg')
    """
    def to_internal_value(self, data):
        if not data:
            return None
        from django.core.files.uploadedfile import UploadedFile
        if hasattr(data, "read") or isinstance(data, UploadedFile):
            return serializers.ImageField().to_internal_value(data)
        if isinstance(data, str):
            clean_str = data.strip()
            return clean_str if clean_str else None
        self.fail("invalid")

    def to_representation(self, value):
        if not value:
            return None
        if hasattr(value, "url"):
            request = self.context.get("request")
            return request.build_absolute_uri(value.url) if request else value.url
        return str(value)


def _build_page_link(request, page_num):
    """Generate absolute URL with updated page query parameter, preserving existing filters."""
    if not request or page_num is None:
        return None
    try:
        url = request.build_absolute_uri()
        return replace_query_param(url, "page", page_num)
    except Exception:
        return f"?page={page_num}"


def _paginate(request, queryset, default_limit=15):
    """
    Standard pagination for admin list views.
    Returns: (items, pagination_dict)
    """
    try:
        page = max(1, int(request.query_params.get("page", 1)))
    except (TypeError, ValueError):
        page = 1

    try:
        limit = max(1, min(100, int(request.query_params.get("limit", default_limit))))
    except (TypeError, ValueError):
        limit = default_limit

    try:
        total = queryset.count()
    except (TypeError, AttributeError):
        total = len(queryset)

    pages = (total + limit - 1) // limit if limit else 1
    if pages == 0:
        pages = 1

    start = (page - 1) * limit
    end = start + limit
    items = queryset[start:end]

    previous_page_num = page - 1 if page > 1 else None
    next_page_num = page + 1 if page < pages else None

    previous_link = _build_page_link(request, previous_page_num)
    next_link = _build_page_link(request, next_page_num)

    pagination = {
        "total": total,
        "page": page,
        "limit": limit,
        "pages": pages,
        "previous_page": previous_link,
        "next_page": next_link,
    }

    return items, pagination


ROLES_STATS_CONFIG = [
    {
        "key": "total_user",
        "title": "Total User",
        "role": None,
    },
    {
        "key": "student",
        "title": "Student",
        "role": UserRole.STUDENT,
    },
    {
        "key": "teacher",
        "title": "Teacher",
        "role": UserRole.TEACHER,
    },
    {
        "key": "manager",
        "title": "Manager",
        "role": UserRole.MANAGER,
    },
    {
        "key": "admin",
        "title": "Admin",
        "role": UserRole.ADMIN,
    },
    {
        "key": "super_admin",
        "title": "Super Admin",
        "role": UserRole.SUPER_ADMIN,
    },
]


def get_user_management_stats(status_filter=None):
    """
    Computes statistics cards matching Figma User Management top metrics:
    Total User, Student, Teacher, Manager, Admin, Super Admin.
    Includes count and growth rate relative to previous month (30 days ago).
    """
    now = timezone.now()
    thirty_days_ago = now - timedelta(days=30)

    base_qs = User.objects.all()
    if status_filter is not None:
        if str(status_filter).lower() in ("active", "true", "1"):
            base_qs = base_qs.filter(is_active=True)
        elif str(status_filter).lower() in ("inactive", "false", "0"):
            base_qs = base_qs.filter(is_active=False)

    cards = []

    for cfg in ROLES_STATS_CONFIG:
        role = cfg["role"]
        if role is None:
            curr_qs = base_qs
            prev_qs = base_qs.filter(date_joined__lt=thirty_days_ago)
        else:
            curr_qs = base_qs.filter(role=role)
            prev_qs = base_qs.filter(role=role, date_joined__lt=thirty_days_ago)

        current_count = curr_qs.count()
        prev_count = prev_qs.count()

        if prev_count == 0:
            if current_count > 0:
                change = "+100%"
                change_type = "increase"
            else:
                change = "0.0%"
                change_type = "neutral"
        else:
            diff = current_count - prev_count
            pct = (diff / prev_count) * 100.0
            if pct > 0:
                change = f"+{pct:.1f}%"
                change_type = "increase"
            elif pct < 0:
                change = f"{pct:.1f}%"
                change_type = "decrease"
            else:
                change = "0.0%"
                change_type = "neutral"

        cards.append({
            "key": cfg["key"],
            "title": cfg["title"],
            "role": role,
            "count": current_count,
            "change": change,
            "change_type": change_type,
        })

    return {
        "cards": cards,
        "stats": {c["key"]: c["count"] for c in cards},
    }

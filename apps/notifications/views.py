from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_management.common import (
    _paginate,
    filter_by_date_range,
    filter_by_exact,
    filter_by_int_id,
    get_object_or_404_response,
)
from apps.authentication.models import UserRole
from apps.authentication.utils.common import api_error, api_response
from apps.notifications.models import (
    Announcement,
    Notification,
    NotificationCategory,
    TargetAudience,
)
from apps.notifications.serializers import (
    AnnouncementCreateSerializer,
    AnnouncementSerializer,
    NotificationSerializer,
)
from apps.notifications.services import create_announcement_and_broadcast


# ============================================================================
# Student Notification Views
# ============================================================================


class StudentNotificationListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        notifications = Notification.objects.filter(user=request.user)
        return Response({
            "data": NotificationSerializer(notifications, many=True).data,
            "unread_count": notifications.filter(is_read=False).count(),
        })


class StudentNotificationReadView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, notification_id):
        notification, err = get_object_or_404_response(
            Notification.objects.filter(user=request.user),
            "Notification not found.",
            id=notification_id,
        )
        if err:
            return err
        if not notification.is_read:
            notification.is_read = True
            notification.save(update_fields=["is_read"])
        return Response({"message": "Notification marked as read."})


class StudentNotificationReadAllView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request):
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return Response({"message": "All notifications marked as read."})


# ============================================================================
# Admin / Teacher / Manager Notification Views (Figma #1259:2505)
# ============================================================================


class AdminNotificationListView(APIView):
    """
    List and filter notifications for Admin, Manager, and Teacher portals.
    Matches Figma Frame: 'Notifications' (#1259:2505).

    Supports Query Parameters:
      - show: 'notifications' (default) | 'announcements' | 'my_announcements'
      - is_read: 'true' | 'false' (for notifications and delivered announcements)
      - category: notification category
      - date: YYYY-MM-DD (matches 'Select Date' or 'Date Range' filter in Figma)
      - search: string search across title and message
      - page: int (default 1)
      - limit: int (default 15)
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        p = request.query_params
        tab = (p.get("show") or p.get("tab") or "notifications").strip().lower()

        notification_counts = Notification.objects.filter(user=user)
        if user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
            announcement_counts = Announcement.objects.all()
        else:
            announcement_counts = Announcement.objects.filter(notifications__user=user)
        counts = {
            "notifications": {
                "total": notification_counts.count(),
                "unread": notification_counts.filter(is_read=False).count(),
            },
            "announcements": {
                "total": announcement_counts.distinct().count(),
                "unread": Announcement.objects.filter(
                    notifications__user=user,
                    notifications__is_read=False,
                ).distinct().count(),
            },
            "my_announcements": {
                "total": Announcement.objects.filter(created_by=user).count(),
            },
        }

        if tab == "notifications":
            qs = Notification.objects.filter(user=user).select_related("announcement")
            qs = filter_by_exact(qs, p, "category", "category")
            qs = filter_by_date_range(qs, p, "created_at")
            qs = filter_by_int_id(qs, p, ("id", "notification_id"), "id")

            is_read = (p.get("is_read") or "").strip().lower()
            if is_read in ("true", "false"):
                qs = qs.filter(is_read=(is_read == "true"))

            search = (p.get("search") or "").strip()
            if search:
                search_q = Q(title__icontains=search) | Q(message__icontains=search)
                if search.isdigit():
                    search_q |= Q(id=int(search))
                qs = qs.filter(search_q)

            items, pagination = _paginate(request, qs, default_limit=15)
            data = NotificationSerializer(items, many=True, context={"request": request}).data
        elif tab in ("announcements", "my_announcements"):
            if tab == "announcements":
                if user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
                    qs = Announcement.objects.all()
                else:
                    # Broadcasts create a notification for every recipient, which also
                    # provides the recipient-specific read state for each announcement.
                    qs = Announcement.objects.filter(notifications__user=user)
            else:
                qs = Announcement.objects.filter(created_by=user)

                # Match the audience rules used by broadcast_announcement.
                role = user.role
                if role == UserRole.STUDENT:
                    audience_values = [TargetAudience.ALL, TargetAudience.STUDENTS]
                elif role == UserRole.TEACHER:
                    audience_values = [TargetAudience.ALL, TargetAudience.TEACHERS]
                elif role == UserRole.MANAGER:
                    audience_values = [TargetAudience.ALL, TargetAudience.MANAGERS]
                elif role in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
                    audience_values = [TargetAudience.ALL, TargetAudience.ADMINS]
                else:
                    audience_values = [TargetAudience.ALL]
                qs = qs.filter(send_to__in=audience_values)

            qs = qs.distinct().select_related("created_by")
            qs = filter_by_exact(qs, p, "category", "category")
            qs = filter_by_date_range(qs, p, "created_at")
            qs = filter_by_int_id(qs, p, ("id", "announcement_id"), "id")

            # `is_read` is recipient-specific and only applies to delivered items.
            is_read = (p.get("is_read") or "").strip().lower()
            if is_read in ("true", "false"):
                if tab == "announcements":
                    qs = qs.filter(notifications__user=user, notifications__is_read=(is_read == "true"))
                else:
                    qs = qs.none()

            search = (p.get("search") or "").strip()
            if search:
                search_q = Q(title__icontains=search) | Q(description__icontains=search)
                if search.isdigit():
                    search_q |= Q(id=int(search))
                qs = qs.filter(search_q)

            items, pagination = _paginate(request, qs, default_limit=15)
            data = AnnouncementSerializer(items, many=True, context={"request": request}).data
        else:
            return api_error(
                "Invalid show value. Use notifications, announcements, or my_announcements.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        return Response({"counts": counts, "data": data, "pagination": pagination}, status=status.HTTP_200_OK)


class AdminNotificationReadView(APIView):
    """
    Mark a single notification as read for the authenticated admin/manager/teacher.
    """
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        notification = Notification.objects.filter(id=pk, user=request.user).first()
        if not notification:
            return api_error("Notification not found.", status_code=status.HTTP_404_NOT_FOUND)

        if not notification.is_read:
            notification.is_read = True
            notification.save(update_fields=["is_read"])

        return api_response(message="Notification marked as read.", data={"id": notification.id, "is_read": True})


class AdminNotificationReadAllView(APIView):
    """
    Mark all unread notifications as read for the authenticated admin/manager/teacher.
    """
    permission_classes = [IsAuthenticated]

    def patch(self, request):
        tab = (request.query_params.get("tab") or "notifications").strip().lower()
        qs = Notification.objects.filter(user=request.user, is_read=False)

        if tab == "announcements":
            qs = qs.filter(announcement__isnull=False)
            label = "announcements"
        elif tab == "notifications":
            label = "notifications"
        else:
            return api_error(
                "Invalid tab value. Use notifications or announcements.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        updated_count = qs.update(is_read=True)
        return api_response(message=f"All {updated_count} {label} marked as read.")


# ============================================================================
# Announcement Views (Figma #1213:2313 - Create Announcement Modal)
# ============================================================================


class AnnouncementListCreateView(APIView):
    """
    List announcements or create a new announcement with automatic fan-out/broadcast.
    Corresponds to Figma Frame: 'Create Announcement' (#1213:2313).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Announcement.objects.all().select_related("created_by")

        # Optional filters
        send_to = request.query_params.get("send_to")
        if send_to:
            qs = qs.filter(send_to=send_to)

        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category=category)

        announcement_id = request.query_params.get("id") or request.query_params.get("announcement_id")
        if announcement_id and str(announcement_id).isdigit():
            qs = qs.filter(id=int(announcement_id))

        search = request.query_params.get("search")
        if search:
            search = search.strip()
            search_q = Q(title__icontains=search) | Q(description__icontains=search)
            if search.isdigit():
                search_q |= Q(id=int(search))
            qs = qs.filter(search_q)

        items, pagination = _paginate(request, qs, default_limit=15)
        return Response({
            "success": True,
            "message": "Announcements retrieved successfully",
            "data": AnnouncementSerializer(items, many=True).data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)

    def post(self, request):
        # Optional check: Only teachers, managers, admins can broadcast
        if request.user.role not in [
            UserRole.SUPER_ADMIN,
            UserRole.ADMIN,
            UserRole.MANAGER,
            UserRole.TEACHER,
        ]:
            return api_error(
                "You do not have permission to create announcements.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        serializer = AnnouncementCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error("Invalid announcement data.", errors=serializer.errors)

        announcement, notified_count = create_announcement_and_broadcast(
            created_by=request.user,
            send_to=serializer.validated_data["send_to"],
            category=serializer.validated_data["category"],
            title=serializer.validated_data["title"],
            description=serializer.validated_data["description"],
        )

        return api_response(
            message=f"Announcement created successfully and broadcasted to {notified_count} user(s).",
            status_code=status.HTTP_201_CREATED,
            data=AnnouncementSerializer(announcement).data,
            notified_count=notified_count,
        )


class AnnouncementDetailView(APIView):
    """
    Retrieve or delete an announcement.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        announcement = Announcement.objects.filter(pk=pk).select_related("created_by").first()
        if not announcement:
            return api_error("Announcement not found.", status_code=status.HTTP_404_NOT_FOUND)
        return api_response(data=AnnouncementSerializer(announcement).data)

    def delete(self, request, pk):
        if request.user.role not in [UserRole.SUPER_ADMIN, UserRole.ADMIN, UserRole.MANAGER]:
            return api_error("Permission denied.", status_code=status.HTTP_403_FORBIDDEN)

        announcement = Announcement.objects.filter(pk=pk).first()
        if not announcement:
            return api_error("Announcement not found.", status_code=status.HTTP_404_NOT_FOUND)

        announcement.delete()
        return api_response(message="Announcement deleted successfully.")

    def patch(self, request, pk):
        if request.user.role not in [UserRole.SUPER_ADMIN, UserRole.ADMIN, UserRole.MANAGER]:
            return api_error("Permission denied.", status_code=status.HTTP_403_FORBIDDEN)

        announcement = get_object_or_404(Announcement, pk=pk)

        serializer = AnnouncementCreateSerializer(announcement, data=request.data, partial=True)
        if not serializer.is_valid():
            return api_error(
                "Invalid data for updating announcement.",
                status_code=status.HTTP_400_BAD_REQUEST,
                errors=serializer.errors,
            )

        serializer.save()
        return api_response(message="Announcement updated successfully.", data=AnnouncementSerializer(announcement).data)


class AnnouncementMetaView(APIView):
    """
    Metadata endpoint to populate the dropdowns in the 'Create Announcement' modal.
    Returns send_to options ('All Users', 'Students', etc.) and category options.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        send_to_options = [
            {"value": choice[0], "label": choice[1]}
            for choice in TargetAudience.choices
        ]
        category_options = [
            {"value": choice[0], "label": choice[1]}
            for choice in NotificationCategory.choices
        ]
        return api_response(
            message="Metadata retrieved successfully",
            data={
                "send_to_options": send_to_options,
                "category_options": category_options,
            },
        )

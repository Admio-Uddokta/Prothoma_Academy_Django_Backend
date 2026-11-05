from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_management.common import _paginate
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
        notification = Notification.objects.filter(id=notification_id, user=request.user).first()
        if not notification:
            return Response({"message": "Notification not found."}, status=status.HTTP_404_NOT_FOUND)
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
      - tab: 'all' (default) | 'announcement' | 'unread' | 'my-assignments'
      - category: 'payment' | 'system' | 'academic' | 'assessment' | 'certificate' | 'announcement'
      - date: YYYY-MM-DD (matches 'Select Date' or 'Date Range' filter in Figma)
      - search: string search across title and message
      - page: int (default 1)
      - limit: int (default 15)
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        base_qs = Notification.objects.filter(user=user)

        # Calculate tab badge counts matching Figma: "All (1)", "announcement (1)", "Unread (1)"
        all_count = base_qs.count()
        announcement_count = base_qs.filter(
            Q(announcement__isnull=False) | Q(category=NotificationCategory.ANNOUNCEMENT)
        ).count()
        unread_count = base_qs.filter(is_read=False).count()
        my_assignments_count = base_qs.filter(category=NotificationCategory.ASSESSMENT).count()

        qs = base_qs

        # Filter by Category dropdown
        category = (request.query_params.get("category") or "").strip().lower()
        if category:
            qs = qs.filter(category=category)

        # Filter by Select Date or Date Range dropdown
        date_str = (request.query_params.get("date") or "").strip()
        start_date_str = (request.query_params.get("start_date") or request.query_params.get("date_from") or "").strip()
        end_date_str = (request.query_params.get("end_date") or request.query_params.get("date_to") or "").strip()

        if start_date_str or end_date_str:
            if start_date_str:
                start_date = parse_date(start_date_str)
                if start_date:
                    qs = qs.filter(created_at__date__gte=start_date)
            if end_date_str:
                end_date = parse_date(end_date_str)
                if end_date:
                    qs = qs.filter(created_at__date__lte=end_date)
        elif date_str:
            parsed = parse_date(date_str)
            if parsed:
                qs = qs.filter(created_at__date=parsed)

        notif_id = request.query_params.get("id") or request.query_params.get("notification_id")
        if notif_id and str(notif_id).isdigit():
            qs = qs.filter(id=int(notif_id))

        # Filter by Search term
        search = (request.query_params.get("search") or "").strip()
        if search:
            search_q = Q(title__icontains=search) | Q(message__icontains=search)
            if search.isdigit():
                search_q |= Q(id=int(search))
            qs = qs.filter(search_q)

        # Filter by Tab
        tab = (request.query_params.get("tab") or "all").strip().lower()
        if tab == "announcement":
            qs = qs.filter(Q(announcement__isnull=False) | Q(category=NotificationCategory.ANNOUNCEMENT))
        elif tab == "unread":
            qs = qs.filter(is_read=False)
        elif tab == "my-assignments":
            # Assignment-related notifications are categorized as assessments.
            qs = qs.filter(category=NotificationCategory.ASSESSMENT)
        # 'all' shows all without extra filter

        items, pagination = _paginate(request, qs, default_limit=15)

        return api_response(
            message="Notifications retrieved successfully",
            status_code=status.HTTP_200_OK,
            counts={
                "all": all_count,
                "announcement": announcement_count,
                "unread": unread_count,
                "my_assignments": my_assignments_count,
            },
            data=NotificationSerializer(items, many=True).data,
            pagination=pagination,
        )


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
        updated_count = Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return api_response(message=f"All {updated_count} notifications marked as read.")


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
        return api_response(
            message="Announcements retrieved successfully",
            data=AnnouncementSerializer(items, many=True).data,
            pagination=pagination,
        )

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

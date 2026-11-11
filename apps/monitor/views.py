from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_management.common import _paginate
from apps.access_management.permissions import HasCustomPermission
from apps.authentication.models import User
from apps.authentication.utils.common import api_response
from apps.monitor.models import ActivityLog
from apps.monitor.serializers import ActivityLogSerializer
from apps.student_dashboard.models import DailyLearningActivity


class ActivityLogListView(APIView):
    """
    List platform activity and audit logs with comprehensive filters.
    Matches Figma: MONITOR -> Activity Log (#1213:2676 / #849:6558).
    Supports filtering by role, category, date, date range, resource, action, actor, and global search.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("activity_log.view")]

    def get(self, request):
        logs = ActivityLog.objects.select_related("actor").order_by("-created_at")

        # 1. Role filter (Figma: 'Role' dropdown: Student, Teacher, Manager, Admin, Super Admin)
        role = request.query_params.get("role")
        if role:
            role_clean = role.strip().lower()
            logs = logs.filter(
                Q(actor_role__iexact=role_clean)
                | Q(actor__role__iexact=role_clean)
            )

        # 2. Category filter
        category = request.query_params.get("category")
        if category:
            logs = logs.filter(category__iexact=category.strip())

        # 3. Date / Date Range filter (Figma: 'Select Date' picker)
        date = request.query_params.get("date")
        if date:
            logs = logs.filter(created_at__date=date)

        date_from = request.query_params.get("date_from")
        if date_from:
            logs = logs.filter(created_at__date__gte=date_from)

        date_to = request.query_params.get("date_to")
        if date_to:
            logs = logs.filter(created_at__date__lte=date_to)

        # 4. Resource & Action filters
        resource = request.query_params.get("resource")
        if resource:
            logs = logs.filter(resource__icontains=resource)

        action = request.query_params.get("action")
        if action:
            logs = logs.filter(action__icontains=action)

        actor_id = request.query_params.get("actor_id") or request.query_params.get("user_id")
        if actor_id and str(actor_id).isdigit():
            logs = logs.filter(actor_id=int(actor_id))

        log_id = request.query_params.get("id") or request.query_params.get("log_id")
        if log_id and str(log_id).isdigit():
            logs = logs.filter(id=int(log_id))

        # 5. Global Search (Figma: 'Search by name, email or phone' + ID support)
        search = request.query_params.get("search")
        if search:
            search = search.strip()
            search_query = (
                Q(title__icontains=search)
                | Q(subtitle__icontains=search)
                | Q(description__icontains=search)
                | Q(action__icontains=search)
                | Q(resource__icontains=search)
                | Q(actor__email__icontains=search)
                | Q(actor__phone_number__icontains=search)
                | Q(actor_role__icontains=search)
                | Q(actor__student_profile__full_name__icontains=search)
                | Q(actor__teacher_profile__full_name__icontains=search)
                | Q(actor__manager_profile__full_name__icontains=search)
            )
            if search.isdigit():
                search_id = int(search)
                search_query |= Q(id=search_id) | Q(actor_id=search_id)

            logs = logs.filter(search_query)

        items, pagination = _paginate(request, logs, default_limit=15)
        serializer = ActivityLogSerializer(items, many=True, context={"request": request})

        return Response({
            "success": True,
            "message": "Activity logs retrieved successfully",
            "data": serializer.data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)


class ActivityStatsView(APIView):
    """
    Summary stats for Activity Log page (Figma: MONITOR -> Activity Log #1213:2676 / #849:6558).
    Returns 4 KPI cards:
      1. Today's Activities
      2. Active Users (Users active today)
      3. Lessons Watched (Lessons viewed today)
      4. Monthly New Sign-ups (New registrations this month)
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("activity_log.view")]

    def get(self, request):
        today = timezone.localdate()
        start_of_month = today.replace(day=1)

        # 1. Today's Activities
        today_activities = ActivityLog.objects.filter(created_at__date=today).count()

        # 2. Active Users (Users who logged in or generated activity today)
        active_actors_today = ActivityLog.objects.filter(
            created_at__date=today,
            actor__isnull=False,
        ).values_list("actor_id", flat=True).distinct().count()

        active_logins_today = User.objects.filter(last_login__date=today).count()
        active_users_count = max(active_actors_today, active_logins_today)

        # 3. Lessons Watched (Lessons completed/viewed today from DailyLearningActivity)
        lessons_watched_count = 0
        try:
            res = DailyLearningActivity.objects.filter(activity_date=today).aggregate(
                total=Sum("lessons_completed")
            )
            lessons_watched_count = res.get("total") or 0
        except Exception:
            # Fallback to lesson logs if DailyLearningActivity is unavailable
            lessons_watched_count = ActivityLog.objects.filter(
                created_at__date=today,
                action__icontains="lesson",
            ).count()

        # 4. Monthly New Sign-ups (New registrations this month)
        monthly_signups_count = User.objects.filter(date_joined__date__gte=start_of_month).count()

        data = {
            "today_activities": {
                "value": today_activities,
                "label": "Today's Activities",
                "subtext": "Activities recorded today",
            },
            "active_users": {
                "value": active_users_count,
                "label": "Active Users",
                "subtext": "Users active today",
            },
            "lessons_watched": {
                "value": lessons_watched_count,
                "label": "Lessons Watched",
                "subtext": "Lessons viewed today",
            },
            "monthly_signups": {
                "value": monthly_signups_count,
                "label": "Monthly New Sign-ups",
                "subtext": "New registrations this month",
            },
        }

        return api_response(
            message="Activity stats retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=data,
        )


class ActivityLogDetailView(APIView):
    """
    Detailed single activity audit view for deep inspection
    (Figma: Table row Action -> 'View' button #1066:15470).
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("activity_log.view")]

    def get(self, request, pk):
        log = get_object_or_404(ActivityLog.objects.select_related("actor"), pk=pk)
        serializer = ActivityLogSerializer(log, context={"request": request})

        return api_response(
            message="Activity log details retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=serializer.data,
        )

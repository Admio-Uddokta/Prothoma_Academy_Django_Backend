from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.access_management.models import AdminActivityLog
from apps.access_management.permissions import HasCustomPermission
from apps.access_management.serializers import AdminActivityLogSerializer
from apps.access_management.common import _paginate
from apps.authentication.utils.common import api_response


class AdminActivityLogListView(APIView):
    """
    List administrative audit logs with filters.
    Matches Figma: MONITOR -> Activity Log.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("activity_log.view")]

    def get(self, request):
        logs = AdminActivityLog.objects.select_related("actor").order_by("-created_at")

        resource = request.query_params.get("resource")
        if resource:
            logs = logs.filter(resource__icontains=resource)

        action = request.query_params.get("action")
        if action:
            logs = logs.filter(action__icontains=action)

        actor_id = request.query_params.get("actor_id")
        if actor_id:
            logs = logs.filter(actor_id=actor_id)

        search = request.query_params.get("search")
        if search:
            logs = logs.filter(
                Q(description__icontains=search)
                | Q(action__icontains=search)
                | Q(resource__icontains=search)
                | Q(actor__email__icontains=search)
                | Q(actor__full_name__icontains=search)
            )

        items, pagination = _paginate(request, logs, default_limit=15)
        serializer = AdminActivityLogSerializer(items, many=True)

        return api_response(
            message="Activity logs retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=serializer.data,
            pagination=pagination,
        )

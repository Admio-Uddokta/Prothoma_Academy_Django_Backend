from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_management.navigation import build_user_navigation


class AdminNavigationMenuView(APIView):
    """
    Returns the user's filtered sidebar navigation menu matching NAV_GROUPS structure.
    Query params:
        - envelope=true: returns {"nav_groups": [...], "allowed_paths": [...]}
        - default: returns [...] directly for easy frontend iteration
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        nav_groups = build_user_navigation(request.user)
        if request.query_params.get("envelope") == "true":
            allowed_paths = [
                item["path"]
                for group in nav_groups
                for item in group.get("items", [])
            ]
            return Response(
                {
                    "nav_groups": nav_groups,
                    "allowed_paths": allowed_paths,
                },
                status=status.HTTP_200_OK,
            )
        return Response(nav_groups, status=status.HTTP_200_OK)


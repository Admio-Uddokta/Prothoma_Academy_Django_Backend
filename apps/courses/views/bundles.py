from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.models import UserRole
from apps.courses.models import Bundle, Course
from apps.courses.serializers import BundleAdminSerializer
from apps.access_management.approval_views import create_approval, approval_payload


def _can_manage_bundles(user):
    return bool(
        user and user.is_authenticated and user.is_active
        and (
            user.is_staff
            or user.is_superuser
            or getattr(user, "role", "") in (UserRole.SUPER_ADMIN, UserRole.ADMIN, UserRole.TEACHER)
            or hasattr(user, "teacher_profile")
        )
    )


def _bundle_queryset():
    ordered_courses = Course.objects.select_related("subcategory__category").order_by("bundle_courses__order", "id")
    return Bundle.objects.select_related("category", "subcategory").prefetch_related(
        Prefetch("courses", queryset=ordered_courses)
    )

#====================================================#
#           Teacher Bundle Management Views          #
#====================================================#
class BundleListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not _can_manage_bundles(request.user):
            self.permission_denied(request, message="Only teachers and administrators can manage bundles.")

    def get(self, request):
        bundles = _bundle_queryset()
        search = request.query_params.get("search", "").strip()
        if search:
            bundles = bundles.filter(Q(name__icontains=search) | Q(slug__icontains=search) | Q(description__icontains=search)).distinct()
        category_id = request.query_params.get("category_id")
        if category_id:
            bundles = bundles.filter(category_id=category_id)
        subcategory_id = request.query_params.get("subcategory_id")
        if subcategory_id:
            bundles = bundles.filter(subcategory_id=subcategory_id)

        metrics = {
            "total": bundles.count(),
            "active": bundles.filter(is_published=True).count(),
            "draft": bundles.filter(is_published=False).count(),
        }
        status_filter = request.query_params.get("is_published", "").strip().lower()
        if status_filter in ("true", "published"):
            bundles = bundles.filter(is_published=True)
        elif status_filter in ("false", "unpublished"):
            bundles = bundles.filter(is_published=False)

        serializer = BundleAdminSerializer(bundles, many=True, context={"request": request})
        return Response({"message": "Bundles retrieved successfully", "metrics": metrics, "data": serializer.data})

    def post(self, request):
        serializer = BundleAdminSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        if getattr(request.user, "role", "") == UserRole.TEACHER:
            try:
                payload = approval_payload(request.data)
            except ValueError as exc:
                return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            approval = create_approval(request, "bundle", "create", payload)
            return Response({"message": "Bundle submitted for Prothoma super admin approval.", "approval_id": approval.pk, "status": approval.status}, status=status.HTTP_202_ACCEPTED)
        bundle = serializer.save()
        return Response(
            {"message": "Bundle created successfully", "data": BundleAdminSerializer(bundle, context={"request": request}).data},
            status=status.HTTP_201_CREATED,
        )


class BundleDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not _can_manage_bundles(request.user):
            self.permission_denied(request, message="Only teachers and administrators can manage bundles.")

    def get(self, request, pk):
        bundle = get_object_or_404(_bundle_queryset(), pk=pk)
        return Response({
            "message": "Bundle details retrieved successfully",
            "data": BundleAdminSerializer(bundle, context={"request": request}).data,
        })

    def patch(self, request, pk):
        bundle = get_object_or_404(Bundle, pk=pk)
        serializer = BundleAdminSerializer(bundle, data=request.data, partial=True, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        if getattr(request.user, "role", "") == UserRole.TEACHER:
            try:
                payload = approval_payload(request.data)
            except ValueError as exc:
                return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            approval = create_approval(request, "bundle", "update", payload, bundle.pk)
            return Response({"message": "Bundle update submitted for Prothoma super admin approval.", "approval_id": approval.pk, "status": approval.status}, status=status.HTTP_202_ACCEPTED)
        bundle = serializer.save()
        bundle = _bundle_queryset().get(pk=bundle.pk)
        return Response({
            "message": "Bundle updated successfully",
            "data": BundleAdminSerializer(bundle, context={"request": request}).data,
        })

    def put(self, request, pk):
        return self.patch(request, pk)

    def delete(self, request, pk):
        bundle = get_object_or_404(Bundle, pk=pk)
        if getattr(request.user, "role", "") == UserRole.TEACHER:
            approval = create_approval(request, "bundle", "delete", {"name": bundle.name}, bundle.pk)
            return Response({"message": "Bundle deletion submitted for Prothoma super admin approval.", "approval_id": approval.pk, "status": approval.status}, status=status.HTTP_202_ACCEPTED)
        name = bundle.name
        bundle.delete()
        return Response({"message": f'Bundle "{name}" deleted successfully.'})

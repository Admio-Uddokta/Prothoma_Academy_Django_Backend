from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser, JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.shortcuts import get_object_or_404

from apps.access_management.permissions import HasCustomPermission
from apps.authentication.models import UserRole
from apps.reviews.models import Review
from apps.reviews.serializers import ReviewListSerializer

# Create your views here.
class ReviewView(APIView):
    parser_classes = (JSONParser, MultiPartParser, FormParser)

    def get_permissions(self):
        permission_by_method = {
            "GET": "review.view",
            "DELETE": "review.delete",
        }
        permission = permission_by_method.get(self.request.method, "review.edit")
        return [IsAuthenticated(), HasCustomPermission(permission)]

    def get(self, request):
        reviews = Review.objects.all().order_by("-created_at")
        role = request.query_params.get("role")
        if role:
            reviews = reviews.filter(role=role)

        publish_status = (
            request.query_params.get("is_published")
        )
        if publish_status is not None:
            publish_status = publish_status.strip().lower()
            if publish_status == "true":
                reviews = reviews.filter(is_published=True)
            elif publish_status == "false":
                reviews = reviews.filter(is_published=False)

        serializer = ReviewListSerializer(
            reviews,
            context={"request": request},
            many=True,
        )
        return Response({
            "message": "Reviews retrieved successfully",
            "data": serializer.data,
            "count": reviews.count(),
        }, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = ReviewListSerializer(data=request.data, context={"request": request})
        if serializer.is_valid():
            user_role = getattr(request.user, "role", None)
            role = user_role if user_role in {UserRole.STUDENT, UserRole.TEACHER} else serializer.validated_data.get("role", "student")
            serializer.save(role=role)
            return Response({
                "message": "Review created successfully",
                "data": serializer.data,
            }, status=status.HTTP_201_CREATED)
        return Response(
            {"message": "Invalid data", "data": serializer.errors},
            status=status.HTTP_400_BAD_REQUEST,
        )

    def patch(self, request, pk):
        review = get_object_or_404(Review, pk=pk)
        serializer = ReviewListSerializer(
            review,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        if not serializer.is_valid():
            return Response(
                {"message": "Invalid data", "data": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer.save()
        return Response({
            "message": "Review updated successfully",
            "data": serializer.data,
        }, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        review = get_object_or_404(Review, pk=pk)
        review.delete()
        return Response(
            {"message": "Review deleted successfully"},
            status=status.HTTP_200_OK,
        )

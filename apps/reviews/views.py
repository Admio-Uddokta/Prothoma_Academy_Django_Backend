from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser, JSONParser
from rest_framework.permissions import AllowAny, IsAuthenticated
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
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [AllowAny()]

        permission_by_method = {
            "DELETE": "review.delete",
        }
        permission = permission_by_method.get(self.request.method, "review.edit")
        return [IsAuthenticated(), HasCustomPermission(permission)]

    def get(self, request, pk=None):
        if pk is not None:
            review = get_object_or_404(Review, pk=pk)
            serializer = ReviewListSerializer(review, context={"request": request})
            return Response({
                "message": "Review retrieved successfully",
                "data": serializer.data,
            }, status=status.HTTP_200_OK)

        reviews = Review.objects.all()

        role = request.query_params.get("role")
        if role:
            role = role.strip().lower()
            valid_roles = {value for value, _ in Review.CHOICES}
            if role not in valid_roles:
                return Response(
                    {
                        "message": "Invalid role. Choose student or teacher.",
                        "data": None,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            reviews = reviews.filter(role=role)

        publish_status = request.query_params.get("is_published")
        if publish_status is not None:
            publish_status = publish_status.strip().lower()
            if publish_status not in {"true", "false"}:
                return Response(
                    {
                        "message": "Invalid is_published value. Use true or false.",
                        "data": None,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            reviews = reviews.filter(is_published=(publish_status == "true"))

        reviews = reviews.order_by("-created_at")
        count = reviews.count()

        serializer = ReviewListSerializer(
            reviews,
            context={"request": request},
            many=True,
        )
        return Response({
            "message": "Reviews retrieved successfully",
            "data": serializer.data,
            "count": count,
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

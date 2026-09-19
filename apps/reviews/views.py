from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser, JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.reviews.models import Review
from apps.reviews.serializers import ReviewListSerializer

# Create your views here.
class ReviewView(APIView):
    parser_classes = (JSONParser, MultiPartParser, FormParser)

    def get(self, request):
        reviews = Review.objects.all().order_by("-created_at")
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
        serializer = ReviewListSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response({
                "message": "Review created successfully",
                "data": serializer.data,
            }, status=status.HTTP_201_CREATED)
        return Response(
            {"message": "Invalid data", "data": serializer.errors},
            status=status.HTTP_400_BAD_REQUEST,
        )

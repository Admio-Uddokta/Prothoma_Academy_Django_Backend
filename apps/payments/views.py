from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.payments.models import PaymentSubmission, PaymentSubmissionStatus
from apps.payments.serializers import (
    StudentPaymentSubmissionSerializer,
    StudentPaymentSubmissionUpdateSerializer,
)


class StudentPaymentSubmissionListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        submissions = (
            PaymentSubmission.objects.filter(user=request.user)
            .select_related("course")
            .order_by("-submitted_at")
        )
        serializer = StudentPaymentSubmissionSerializer(submissions, many=True)
        return Response(
            {
                "message": "Payment submissions retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )


class StudentPaymentSubmissionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_submission(self, request, submission_id):
        return PaymentSubmission.objects.filter(
            id=submission_id, user=request.user
        ).first()

    def put(self, request, submission_id):
        submission = self._get_submission(request, submission_id)
        if not submission:
            return Response(
                {"message": "Submission not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if submission.status != PaymentSubmissionStatus.PENDING:
            return Response(
                {"message": "Only pending submissions can be edited."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = StudentPaymentSubmissionUpdateSerializer(
            submission, data=request.data
        )
        if not serializer.is_valid():
            errors = serializer.errors
            for field in ("transaction_id", "bkash_phone_number"):
                if field in errors:
                    return Response(
                        {"message": errors[field][0]},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)

        serializer.save()
        return Response(
            {
                "message": "Submission updated successfully.",
                "data": {"id": submission.id, "status": submission.status},
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request, submission_id):
        submission = self._get_submission(request, submission_id)
        if not submission:
            return Response(
                {"message": "Submission not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if submission.status != PaymentSubmissionStatus.PENDING:
            return Response(
                {"message": "Only pending submissions can be deleted."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        submission.delete()
        return Response(
            {"message": "Submission deleted successfully."},
            status=status.HTTP_200_OK,
        )

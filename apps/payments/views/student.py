import re
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.courses.models import Course


from apps.payments.models import PaymentSubmission, PaymentSubmissionStatus
from apps.payments.payments import create_or_update_payment_submission, ensure_enrollment
from apps.payments.serializers import (
    StudentPaymentSubmissionSerializer,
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
                "message": "Payment history retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )


class StudentSubmitPaymentFormView(APIView):
    permission_classes = [IsAuthenticated]

    # get previous history of the course for this user
    def get(self, request, course_id):
        course = Course.objects.filter(id=course_id, is_published=True).first()
        if not course:
            return Response(
                {"message": "Course not found."}, status=status.HTTP_404_NOT_FOUND
            )

        submissions = PaymentSubmission.objects.filter(
            user=request.user, course=course
        ).order_by("-submitted_at")
        serializer = StudentPaymentSubmissionSerializer(submissions, many=True)
        return Response(
            {
                "message": "Payment history retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request, course_id):

        # Check that is already submitted or not
        payment_submissions = PaymentSubmission.objects.filter(user=request.user, course_id=course_id, status=PaymentSubmissionStatus.PENDING)
        if payment_submissions.exists():
            return Response(
                {"message": "Payment already submitted."}, status=status.HTTP_400_BAD_REQUEST
            )

        course = Course.objects.filter(id=course_id, is_published=True).first()
        if not course:
            return Response(
                {"message": "Course not found."}, status=status.HTTP_404_NOT_FOUND
            )

        if course.is_free:
            ensure_enrollment(request.user, course)
            return Response(
                {"message": f'"{course.name}" is free and has been added to your account.'},
                status=status.HTTP_200_OK,
            )

        amount = course.price
        transaction_id = (request.data.get("transaction_id") or "").strip()
        bkash_phone_number = (request.data.get("bkash_phone_number") or "").strip()
        note = (request.data.get("note") or "").strip()
        payment_method = (request.data.get("payment_method") or "").strip()

        if not transaction_id:
            return Response(
                {"message": "Please provide a transaction ID."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Validate transaction ID format (alphanumeric, 8-30 characters)
        if not re.match(r'^[A-Za-z0-9]{8,30}$', transaction_id):
            return Response(
                {"message": "Invalid transaction ID format. Must be 8-30 alphanumeric characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Check for duplicate transaction ID (already approved)
        if PaymentSubmission.objects.filter(
            transaction_id=transaction_id,
            status=PaymentSubmissionStatus.APPROVED
        ).exists():
            return Response(
                {"message": "This transaction ID has already been used for an approved payment."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Check for duplicate transaction ID (pending review)
        if PaymentSubmission.objects.filter(
            transaction_id=transaction_id,
            status=PaymentSubmissionStatus.PENDING
        ).exclude(user=request.user).exists():
            return Response(
                {"message": "This transaction ID is already under review."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not bkash_phone_number:
            return Response(
                {"message": "Please provide your Bkash number."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Validate Bangladesh phone number format (11 digits starting with 01)
        if not re.match(r'^01[3-9]\d{8}$', bkash_phone_number):
            return Response(
                {"message": "Invalid phone number. Must be a valid Bangladesh mobile number (01XXXXXXXXX)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        submission = create_or_update_payment_submission(
            user=request.user,
            course=course,
            payment_method=payment_method or "other",
            transaction_id=transaction_id,
            bkash_phone_number=bkash_phone_number,
            amount=amount,
            note=note,
        )
        return Response(
            {
                "message": "Payment details submitted. Access will be granted after admin approval.",
                "data": {"submission_id": submission.id, "status": submission.status},
            },
            status=status.HTTP_200_OK,
        )

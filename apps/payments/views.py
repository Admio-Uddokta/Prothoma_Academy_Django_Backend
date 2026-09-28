from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.courses.models import Course


from apps.payments.models import PaymentSubmission, PaymentSubmissionStatus
from apps.payments.payments import create_or_update_payment_submission, ensure_enrollment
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
                "message": "Payment history retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )


# class StudentPaymentSubmissionDetailView(APIView):
#     permission_classes = [IsAuthenticated]

#     def _get_submission(self, request, submission_id):
#         return PaymentSubmission.objects.filter(
#             id=submission_id, user=request.user
#         ).first()

#     def put(self, request, submission_id):
#         submission = self._get_submission(request, submission_id)
#         if not submission:
#             return Response(
#                 {"message": "Submission not found."},
#                 status=status.HTTP_404_NOT_FOUND,
#             )
#         if submission.status != PaymentSubmissionStatus.PENDING:
#             return Response(
#                 {"message": "Only pending submissions can be edited."},
#                 status=status.HTTP_400_BAD_REQUEST,
#             )

#         serializer = StudentPaymentSubmissionUpdateSerializer(
#             submission, data=request.data
#         )
#         if not serializer.is_valid():
#             errors = serializer.errors
#             for field in ("transaction_id", "bkash_phone_number"):
#                 if field in errors:
#                     return Response(
#                         {"message": errors[field][0]},
#                         status=status.HTTP_400_BAD_REQUEST,
#                     )
#             return Response(errors, status=status.HTTP_400_BAD_REQUEST)

#         serializer.save()
#         return Response(
#             {
#                 "message": "Submission updated successfully.",
#                 "data": {"id": submission.id, "status": submission.status},
#             },
#             status=status.HTTP_200_OK,
#         )

#     def delete(self, request, submission_id):
#         submission = self._get_submission(request, submission_id)
#         if not submission:
#             return Response(
#                 {"message": "Submission not found."},
#                 status=status.HTTP_404_NOT_FOUND,
#             )
#         if submission.status != PaymentSubmissionStatus.PENDING:
#             return Response(
#                 {"message": "Only pending submissions can be deleted."},
#                 status=status.HTTP_400_BAD_REQUEST,
#             )

#         submission.delete()
#         return Response(
#             {"message": "Submission deleted successfully."},
#             status=status.HTTP_200_OK,
#         )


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
        if not bkash_phone_number:
            return Response(
                {"message": "Please provide your Bkash number."},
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

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_management.common import get_object_or_404_response
from apps.courses.models import Bundle, Course


from apps.payments.models import PaymentSubmission, PaymentSubmissionStatus
from apps.payments.payments import (
    create_bundle_payment_submission,
    create_or_update_payment_submission,
    ensure_enrollment,
)
from apps.payments.serializers import (
    StudentPaymentSubmissionCreateSerializer,
    StudentPaymentSubmissionSerializer,
)
from apps.notifications.models import NotificationCategory
from apps.notifications.services import notify_admins


class StudentPaymentSubmissionListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        submissions = (
            PaymentSubmission.objects.filter(user=request.user)
            .select_related("course", "bundle")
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

    def get(self, request, course_id):
        target_type = request.query_params.get("type", "course")
        target_model = Bundle if target_type == "bundle" else Course if target_type == "course" else None
        if target_model is None:
            return Response({"message": "type must be either 'course' or 'bundle'."}, status=status.HTTP_400_BAD_REQUEST)
        target_name = "Bundle" if target_type == "bundle" else "Course"
        target, err = get_object_or_404_response(
            target_model.objects.filter(is_published=True), f"{target_name} not found.", id=course_id
        )
        if err:
            return err
        submissions = PaymentSubmission.objects.filter(
            user=request.user, **{"bundle" if target_type == "bundle" else "course": target}
        ).select_related("course", "bundle").order_by("-submitted_at")
        serializer = StudentPaymentSubmissionSerializer(submissions, many=True)
        return Response({"message": "Payment history retrieved successfully", "data": serializer.data}, status=status.HTTP_200_OK)

    def post(self, request, course_id):
        target_type = request.data.get("type") or request.query_params.get("type", "course")
        target_model = Bundle if target_type == "bundle" else Course if target_type == "course" else None
        if target_model is None:
            return Response({"message": "type must be either 'course' or 'bundle'."}, status=status.HTTP_400_BAD_REQUEST)
        target_name = "Bundle" if target_type == "bundle" else "Course"
        target, err = get_object_or_404_response(
            target_model.objects.filter(is_published=True), f"{target_name} not found.", id=course_id
        )
        if err:
            return err
        if target_type == "bundle" and not target.courses.exists():
            return Response({"message": "This bundle has no courses."}, status=status.HTTP_400_BAD_REQUEST)

        # Free target check: immediately enroll without requiring payment transaction fields
        if target.is_free:
            if target_type == "bundle":
                for course in target.courses.all():
                    ensure_enrollment(request.user, course)
                return Response(
                    {"message": f'"{target.name}" is free and all its courses have been added to your account.'},
                    status=status.HTTP_200_OK,
                )
            else:
                ensure_enrollment(request.user, target)
                return Response(
                    {"message": f'"{target.name}" is free and has been added to your account.'},
                    status=status.HTTP_200_OK,
                )

        payload = StudentPaymentSubmissionCreateSerializer(data=request.data)
        if not payload.is_valid():
            return Response({"message": "Invalid payment details.", "errors": payload.errors}, status=status.HTTP_400_BAD_REQUEST)
        data = payload.validated_data
        target_filter = {"bundle" if target_type == "bundle" else "course": target}
        if PaymentSubmission.objects.filter(user=request.user, status=PaymentSubmissionStatus.PENDING, **target_filter).exists():
            return Response({"message": "Payment already submitted."}, status=status.HTTP_400_BAD_REQUEST)

        if PaymentSubmission.objects.filter(
            transaction_id=data["transaction_id"],
            status=PaymentSubmissionStatus.APPROVED
        ).exists():
            return Response({"message": "This transaction ID has already been used for an approved payment."}, status=status.HTTP_400_BAD_REQUEST)
        if PaymentSubmission.objects.filter(
            transaction_id=data["transaction_id"],
            status=PaymentSubmissionStatus.PENDING
        ).exclude(user=request.user).exists():
            return Response({"message": "This transaction ID is already under review."}, status=status.HTTP_400_BAD_REQUEST)

        amount = target.effective_price if hasattr(target, "effective_price") else (
            (target.discounted_price if target.discounted_price is not None else target.regular_price) if target_type == "bundle" else target.price
        )
        create_submission = create_bundle_payment_submission if target_type == "bundle" else create_or_update_payment_submission
        kwargs = {"bundle": target} if target_type == "bundle" else {"course": target}
        submission = create_submission(
            user=request.user, payment_method=data["payment_method"] or "other",
            transaction_id=data["transaction_id"], bkash_phone_number=data["bkash_phone_number"],
            amount=amount, note=data["note"], **kwargs,
        )
        notify_admins(
            title=f"Payment submitted: {target.name}",
            message=f"{request.user.get_full_name() or request.user.email} submitted payment for review (submission #{submission.pk}, amount {submission.amount}).",
            category=NotificationCategory.PAYMENT,
            notification_type="payment_submission",
            related_object=submission,
            include_managers=False,
        )
        return Response(
            {
                "message": "Payment details submitted. Access will be granted after admin approval.",
                "data": {"submission_id": submission.id, "status": submission.status, "type": target_type},
            },
            status=status.HTTP_200_OK,
        )

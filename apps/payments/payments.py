from decimal import Decimal
from django.utils import timezone
from django.db import transaction

from apps.payments.models import CourseEnrollment, EnrollmentStatus, PaymentSubmission, PaymentSubmissionStatus


FREE_PAYMENT_LABEL = "ফ্রী"


def ensure_enrollment(user, course, granted_by=None):
    enrollment, _ = CourseEnrollment.objects.update_or_create(
        user=user,
        course=course,
        defaults={
            "status": EnrollmentStatus.ACTIVE,
            "granted_by": granted_by,
        },
    )
    return enrollment


@transaction.atomic
def enroll_free_target(user, target, target_type="course"):
    """Grant active enrollment(s) for a free course or bundle and record an approved payment entry."""
    if target_type == "bundle":
        for course in target.courses.all():
            ensure_enrollment(user, course)
        target_filter = {"bundle": target}
    else:
        ensure_enrollment(user, target)
        target_filter = {"course": target}

    submission = PaymentSubmission.objects.filter(
        user=user,
        status=PaymentSubmissionStatus.APPROVED,
        **target_filter,
    ).first()
    if submission is None:
        submission = PaymentSubmission.objects.create(
            user=user,
            payment_method=FREE_PAYMENT_LABEL,
            transaction_id=FREE_PAYMENT_LABEL,
            bkash_phone_number="",
            amount=Decimal("0"),
            status=PaymentSubmissionStatus.APPROVED,
            reviewed_at=timezone.now(),
            **target_filter,
        )
    return submission


def create_or_update_payment_submission(user, course, payment_method, transaction_id, amount=0, bkash_phone_number="", note=""):
    submission = PaymentSubmission.objects.create(
        user=user,
        course=course,
        payment_method=payment_method or "other",
        transaction_id=transaction_id,
        amount=amount,
        bkash_phone_number=bkash_phone_number or "",
        note=note or "",
        status=PaymentSubmissionStatus.PENDING,
    )

    # Payment submit হওয়ার সাথে সাথে enrollment তৈরি করো (status=pending)
    # যদি আগে থেকে active enrollment থাকে, সেটা পরিবর্তন করা হবে না। 
    enrollment, created = CourseEnrollment.objects.get_or_create(
        user=user,
        course=course,
        defaults={"status": EnrollmentStatus.PENDING},
    )
    if not created and enrollment.status == EnrollmentStatus.REVOKED:
        # revoked হলে pending-এ ফিরিয়ে আনো
        enrollment.status = EnrollmentStatus.PENDING
        enrollment.save(update_fields=["status", "updated_at"])

    return submission


@transaction.atomic
def create_bundle_payment_submission(user, bundle, payment_method, transaction_id, amount=0, bkash_phone_number="", note=""):
    submission = PaymentSubmission.objects.create(
        user=user,
        bundle=bundle,
        payment_method=payment_method or "other",
        transaction_id=transaction_id,
        amount=amount,
        bkash_phone_number=bkash_phone_number or "",
        note=note or "",
        status=PaymentSubmissionStatus.PENDING,
    )
    for course in bundle.courses.all():
        enrollment, created = CourseEnrollment.objects.get_or_create(
            user=user,
            course=course,
            defaults={"status": EnrollmentStatus.PENDING},
        )
        if not created and enrollment.status == EnrollmentStatus.REVOKED:
            enrollment.status = EnrollmentStatus.PENDING
            enrollment.save(update_fields=["status", "updated_at"])
    return submission


@transaction.atomic
def approve_payment_submission(submission, reviewed_by=None):
    submission.status = PaymentSubmissionStatus.APPROVED
    submission.reviewed_by = reviewed_by
    submission.reviewed_at = timezone.now()
    submission.rejection_reason = ""
    submission.save(update_fields=["status", "reviewed_by", "reviewed_at", "rejection_reason", "updated_at"])
    if submission.bundle_id:
        enrollments = [
            ensure_enrollment(submission.user, course, granted_by=reviewed_by)
            for course in submission.bundle.courses.all()
        ]
        return enrollments[0] if enrollments else None
    return ensure_enrollment(submission.user, submission.course, granted_by=reviewed_by)


@transaction.atomic
def reject_payment_submission(submission, reviewed_by=None, rejection_reason=""):
    submission.status = PaymentSubmissionStatus.REJECTED
    submission.reviewed_by = reviewed_by
    submission.reviewed_at = timezone.now()
    submission.rejection_reason = rejection_reason
    submission.save(update_fields=["status", "reviewed_by", "reviewed_at", "rejection_reason", "updated_at"])

    enrollments = CourseEnrollment.objects.filter(
        user=submission.user,
        status=EnrollmentStatus.PENDING,
    )
    if submission.bundle_id:
        enrollments.filter(course__bundles=submission.bundle).update(status=EnrollmentStatus.REVOKED)
    elif submission.course_id:
        enrollments.filter(course=submission.course).update(status=EnrollmentStatus.REVOKED)
    return submission

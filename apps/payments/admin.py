from django import forms
from django.contrib import admin, messages
from unfold.admin import ModelAdmin

from apps.payments.models import (
    CourseEnrollment,
    PaymentSubmission,
    PaymentSubmissionStatus,
)
from apps.payments.payments import (
    approve_payment_submission,
    reject_payment_submission,
)


@admin.register(CourseEnrollment)
class CourseEnrollmentAdmin(ModelAdmin):
    list_display = ("user", "course", "status_badge", "granted_by", "granted_at")
    list_filter = ("status", "granted_at")
    search_fields = ("user__email", "course__name")
    autocomplete_fields = ("user", "course", "granted_by")

    @admin.display(description="Status", ordering="status")
    def status_badge(self, obj):
        return obj.get_status_display()


@admin.action(description="Approve selected payment submissions")
def approve_submissions(modeladmin, request, queryset):
    approved = 0
    for submission in queryset.filter(status=PaymentSubmissionStatus.PENDING):
        approve_payment_submission(submission, reviewed_by=request.user)
        approved += 1
    modeladmin.message_user(request, f"{approved} payment submission(s) approved.", level=messages.SUCCESS)


@admin.action(description="Mark selected payment submissions as rejected")
def reject_submissions(modeladmin, request, queryset):
    rejected = 0
    for submission in queryset:
        reject_payment_submission(submission, reviewed_by=request.user, rejection_reason="Rejected from bulk admin action.")
        rejected += 1
    modeladmin.message_user(request, f"{rejected} payment submission(s) rejected.", level=messages.WARNING)


@admin.register(PaymentSubmission)
class PaymentSubmissionAdmin(ModelAdmin):
    list_display = ("user", "course", "bundle", "payment_method", "bkash_phone_number", "transaction_id", "status_badge", "submitted_at", "reviewed_at")
    list_filter = ("status", "payment_method", "submitted_at")
    search_fields = ("user__email", "course__name", "bundle__name", "transaction_id", "bkash_phone_number", "note")
    autocomplete_fields = ("user", "course", "bundle", "reviewed_by")
    readonly_fields = ("submitted_at", "updated_at", "reviewed_at")
    actions = (approve_submissions, reject_submissions)

    fieldsets = (
        ("Payment", {"fields": ("user", "course", "bundle", "payment_method", "bkash_phone_number", "transaction_id", "amount", "note")}),
        ("Review", {"fields": ("status", "reviewed_by", "reviewed_at", "rejection_reason")}),
        ("Audit", {"fields": ("submitted_at", "updated_at")}),
    )

    @admin.display(description="Status", ordering="status")
    def status_badge(self, obj):
        tone = {
            PaymentSubmissionStatus.PENDING: "amber",
            PaymentSubmissionStatus.APPROVED: "emerald",
            PaymentSubmissionStatus.REJECTED: "rose",
        }.get(obj.status, "slate")
        return obj.get_status_display()

    def save_model(self, request, obj, form, change):
        """Admin panel এ status approved করলে enrollment ও automatically active হয়ে যাবে।"""
        old_status = None
        if change and obj.pk:
            try:
                old_status = PaymentSubmission.objects.values_list("status", flat=True).get(pk=obj.pk)
            except PaymentSubmission.DoesNotExist:
                pass

        super().save_model(request, obj, form, change)

        if obj.status == PaymentSubmissionStatus.APPROVED and old_status != PaymentSubmissionStatus.APPROVED:
            approve_payment_submission(obj, reviewed_by=request.user)
        elif obj.status == PaymentSubmissionStatus.REJECTED and old_status != PaymentSubmissionStatus.REJECTED:
            reject_payment_submission(obj, reviewed_by=request.user, rejection_reason=obj.rejection_reason)





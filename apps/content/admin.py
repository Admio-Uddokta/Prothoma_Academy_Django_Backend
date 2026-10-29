"""Admin site configuration for Content app.

Domain-specific model admins have been migrated to their respective apps:
- apps.courses.admin: Category, Subcategory, Course, CourseCertificate, Bundle
- apps.lessons.admin: Module, Lesson, LessonResource, ModuleVideoLecture
- apps.mcqs.admin: CourseMCQ, MCQAttempt, CourseCQ, CQAttempt
- apps.payments.admin: CourseEnrollment, PaymentSubmission, PaymentInstruction
- apps.student_dashboard.admin: StudentProfile, StudentDeviceSession
"""

from django.contrib import admin

# Re-export shared UI badge/link utilities for backward compatibility
from apps.content.admin_utils import (
    CourseCategoryFilter,
    RelatedCourseCategoryFilter,
    object_link,
    tone_badge,
)

# Configure admin dashboard branding
admin.site.site_header = "Teaching Platform"
admin.site.site_title = "Teaching Platform Admin"
admin.site.index_title = "Operations Dashboard"

__all__ = [
    "tone_badge",
    "object_link",
    "CourseCategoryFilter",
    "RelatedCourseCategoryFilter",
]

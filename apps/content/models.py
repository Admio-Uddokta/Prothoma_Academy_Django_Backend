"""Backward-compatible model exports.

The implementations now live in domain apps. These imports preserve existing
internal imports while API modules are migrated.
"""

from apps.authentication.models import UserRole
from apps.courses.models import Category, Course, Subcategory, Bundle, BundleCourse
from apps.lessons.models import (
    Lesson,
    LessonResource,
    LessonResourceType,
    Module,
    ModuleVideoLecture,
)
from apps.payments.models import (
    CourseEnrollment,
    EnrollmentStatus,
    PaymentInstruction,
    PaymentMethod,
    PaymentSubmission,
    PaymentSubmissionStatus,
)
from apps.quizzes.models import (
    CQAttempt,
    CQAttemptAttachment,
    CQQuestionAnswer,
    CourseCQ,
    CourseCQQuestion,
    CourseMCQ,
    CourseMCQQuestion,
    MCQAttempt,
)
from apps.courses.models import CourseCertificate


"""MCQ API views, split by audience."""

from .student import SubmitCQAttemptView, SubmitMCQView
from .teacher import (
    CourseCQAPIView,
    CourseCQQuestionViewSet,
    GradeCQAttemptView,
    MCQListView,
    TeacherCQAttemptViewSet,
)

__all__ = [
    "SubmitCQAttemptView",
    "SubmitMCQView",
    "MCQListView",
    "CourseCQAPIView",
    "CourseCQQuestionViewSet",
    "TeacherCQAttemptViewSet",
    "GradeCQAttemptView",
]

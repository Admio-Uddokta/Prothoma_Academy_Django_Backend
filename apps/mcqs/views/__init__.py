"""MCQ API views, split by audience."""

from .student import SubmitCQAttemptView, SubmitMCQView
from .teacher import (
    CourseCQQuestionViewSet,
    CourseCQViewSet,
    GradeCQAttemptView,
    MCQListView,
    TeacherCQAttemptViewSet,
)

__all__ = [
    "SubmitCQAttemptView",
    "SubmitMCQView",
    "MCQListView",
    "CourseCQViewSet",
    "CourseCQQuestionViewSet",
    "TeacherCQAttemptViewSet",
    "GradeCQAttemptView",
]

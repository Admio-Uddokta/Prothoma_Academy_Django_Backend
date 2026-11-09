"""Compatibility exports for existing ``apps.mcqs.views`` imports."""
from .views.student import SubmitCQAttemptView, SubmitMCQView
from .views.teacher import (
    MCQListView, CourseCQViewSet, CourseCQQuestionViewSet,
    TeacherCQAttemptViewSet, GradeCQAttemptView,
)

__all__ = [
    "SubmitCQAttemptView", "SubmitMCQView", "MCQListView",
    "CourseCQViewSet", "CourseCQQuestionViewSet",
    "TeacherCQAttemptViewSet", "GradeCQAttemptView",
]

from datetime import timedelta

from django.db.models import F, Q
from django.utils import timezone

from apps.authentication.models import UserStreak
from apps.lessons.models import Lesson, ModuleVideoLecture
from apps.quizzes.models import CQAttempt, CourseCQ, CourseMCQ, MCQAttempt
from apps.student_dashboard.models import (
    CourseProgress,
    DailyLearningActivity,
    LessonProgress,
    ModuleVideoProgress,
    PointTransaction,
    ProgressStatus,
)


POINTS = {
    PointTransaction.ActivityType.LESSON_COMPLETED: 10,
    PointTransaction.ActivityType.VIDEO_COMPLETED: 10,
    PointTransaction.ActivityType.MCQ_ATTEMPTED: 5,
    PointTransaction.ActivityType.CQ_SUBMITTED: 10,
    PointTransaction.ActivityType.COURSE_COMPLETED: 50,
}


def _touch_streak(user, activity_date):
    streak, _ = UserStreak.objects.get_or_create(user=user)
    if streak.last_active_date == activity_date:
        return streak
    if streak.last_active_date == activity_date - timedelta(days=1):
        streak.current_streak_days += 1
    else:
        streak.current_streak_days = 1
    streak.longest_streak_days = max(streak.longest_streak_days, streak.current_streak_days)
    streak.last_active_date = activity_date
    streak.save(update_fields=["current_streak_days", "longest_streak_days", "last_active_date"])
    return streak


def record_learning_activity(user, *, study_seconds=0, lessons_completed=0, videos_completed=0, quizzes_attempted=0, cqs_submitted=0, activity_type=None, source_key=None):
    """Record one learning event and award its points only once per source."""
    today = timezone.localdate()
    defaults = {
        "study_seconds": max(0, study_seconds),
        "lessons_completed": lessons_completed,
        "videos_completed": videos_completed,
        "quizzes_attempted": quizzes_attempted,
        "cqs_submitted": cqs_submitted,
    }
    activity, created = DailyLearningActivity.objects.get_or_create(user=user, activity_date=today, defaults=defaults)
    if not created:
        DailyLearningActivity.objects.filter(pk=activity.pk).update(
            study_seconds=F("study_seconds") + max(0, study_seconds),
            lessons_completed=F("lessons_completed") + lessons_completed,
            videos_completed=F("videos_completed") + videos_completed,
            quizzes_attempted=F("quizzes_attempted") + quizzes_attempted,
            cqs_submitted=F("cqs_submitted") + cqs_submitted,
        )
        activity.refresh_from_db()

    if activity_type and source_key:
        transaction, awarded = PointTransaction.objects.get_or_create(
            user=user,
            source_key=source_key,
            defaults={"activity_type": activity_type, "points": POINTS[activity_type]},
        )
        if awarded:
            DailyLearningActivity.objects.filter(pk=activity.pk).update(points_earned=F("points_earned") + transaction.points)
    _touch_streak(user, today)
    return activity


def recompute_course_progress(user, course, *, last_lesson=None, last_video_lecture=None):
    lesson_ids = Lesson.objects.filter(module__course=course, is_published=True).values_list("id", flat=True)
    video_ids = ModuleVideoLecture.objects.filter(module__course=course, is_published=True).values_list("id", flat=True)
    mcq_ids = CourseMCQ.objects.filter(is_active=True).filter(
        Q(module__course=course) | Q(lesson__module__course=course)
    ).values_list("id", flat=True)
    cq_ids = CourseCQ.objects.filter(is_active=True).filter(
        Q(module__course=course) | Q(lesson__module__course=course)
    ).values_list("id", flat=True)
    total = len(lesson_ids) + len(video_ids) + len(mcq_ids) + len(cq_ids)
    completed = (
        LessonProgress.objects.filter(user=user, lesson_id__in=lesson_ids, status=ProgressStatus.COMPLETED).count()
        + ModuleVideoProgress.objects.filter(user=user, video_lecture_id__in=video_ids, status=ProgressStatus.COMPLETED).count()
        + MCQAttempt.objects.filter(user=user, mcq_id__in=mcq_ids).values("mcq_id").distinct().count()
        + CQAttempt.objects.filter(user=user, cq_id__in=cq_ids).values("cq_id").distinct().count()
    )
    percent = round(completed * 100 / total) if total else 0
    now = timezone.now()
    progress, _ = CourseProgress.objects.get_or_create(user=user, course=course)
    progress.progress_percent = percent
    progress.status = ProgressStatus.COMPLETED if total and completed >= total else ProgressStatus.IN_PROGRESS
    progress.last_accessed_at = now
    if last_lesson:
        progress.last_lesson = last_lesson
    if last_video_lecture:
        progress.last_video_lecture = last_video_lecture
    if progress.status == ProgressStatus.COMPLETED and not progress.completed_at:
        progress.completed_at = now
        record_learning_activity(user, activity_type=PointTransaction.ActivityType.COURSE_COMPLETED, source_key=f"course:{course.id}:completed")
    progress.save()
    return progress

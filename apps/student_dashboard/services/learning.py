from datetime import timedelta

from django.db import transaction
from django.db.models import F, IntegerField, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.authentication.models import UserStreak
from apps.lessons.models import Lesson, ModuleVideoLecture
from apps.mcqs.models import CQAttempt, CourseCQ, CourseMCQ, MCQAttempt
from apps.student_dashboard.models import (
    CourseProgress,
    DailyLearningActivity,
    LessonProgress,
    ModuleVideoProgress,
    PointTransaction,
    ProgressStatus,
)


POINTS = {
    PointTransaction.ActivityType.LESSON_COMPLETED: 5,
    PointTransaction.ActivityType.VIDEO_COMPLETED: 5,
    PointTransaction.ActivityType.MCQ_ATTEMPTED: 10,
    PointTransaction.ActivityType.CQ_SUBMITTED: 10,
    PointTransaction.ActivityType.RETAKE_ATTEMPTED: 5,
    PointTransaction.ActivityType.DAILY_LOGIN: 2,
    PointTransaction.ActivityType.LOGIN_STREAK_BONUS: 5,
    PointTransaction.ActivityType.LOGIN_STREAK_PENALTY: -5,
}

POINT_MESSAGES = {
    PointTransaction.ActivityType.LESSON_COMPLETED: "লেসন সম্পন্ন করার জন্য ৫ পয়েন্ট পেয়েছেন।",
    PointTransaction.ActivityType.VIDEO_COMPLETED: "ভিডিও লেসন সম্পন্ন করার জন্য ৫ পয়েন্ট পেয়েছেন।",
    PointTransaction.ActivityType.MCQ_ATTEMPTED: "কুইজ জমা দেওয়ার জন্য ১০ পয়েন্ট পেয়েছেন।",
    PointTransaction.ActivityType.CQ_SUBMITTED: "CQ জমা দেওয়ার জন্য ১০ পয়েন্ট পেয়েছেন।",
    PointTransaction.ActivityType.RETAKE_ATTEMPTED: "রিটেক জমা দেওয়ার জন্য ৫ পয়েন্ট পেয়েছেন।",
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


def record_learning_activity(user, *, study_seconds=0, lessons_completed=0, videos_completed=0, mcqs_attempted=0, cqs_submitted=0, activity_type=None, source_key=None):
    """Record one learning event and award its points only once per source."""
    today = timezone.localdate()
    defaults = {
        "study_seconds": max(0, study_seconds),
        "lessons_completed": lessons_completed,
        "videos_completed": videos_completed,
        "mcqs_attempted": mcqs_attempted,
        "cqs_submitted": cqs_submitted,
    }
    activity, created = DailyLearningActivity.objects.get_or_create(user=user, activity_date=today, defaults=defaults)
    if not created:
        DailyLearningActivity.objects.filter(pk=activity.pk).update(
            study_seconds=F("study_seconds") + max(0, study_seconds),
            lessons_completed=F("lessons_completed") + lessons_completed,
            videos_completed=F("videos_completed") + videos_completed,
            mcqs_attempted=F("mcqs_attempted") + mcqs_attempted,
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
            _create_point_notification(
                user,
                message=POINT_MESSAGES[activity_type],
            )
    _touch_streak(user, today)
    return activity


def _create_point_notification(user, *, message):
    """Create an in-app message only when its point transaction was awarded."""
    from apps.notifications.models import Notification

    Notification.objects.create(
        user=user,
        title="Points update",
        notification_type="points",
        message=message,
        object_id=None,
    )


def _award_points(user, *, activity_type, source_key, message):
    transaction, created = PointTransaction.objects.get_or_create(
        user=user,
        source_key=source_key,
        defaults={"activity_type": activity_type, "points": POINTS[activity_type]},
    )
    if created:
        _create_point_notification(
            user,
            message=message,
        )
    return transaction, created


def award_daily_login_points(user):
    """Award daily login rewards, milestones, and a missed-login penalty once."""
    today = timezone.localdate()
    with transaction.atomic():
        streak, _ = UserStreak.objects.select_for_update().get_or_create(user=user)
        if streak.last_login_date == today:
            return {"daily_points": 0, "bonus_points": 0, "penalty_points": 0, "login_streak_days": streak.current_login_streak_days}

        missed_days = (today - streak.last_login_date).days - 1 if streak.last_login_date else 0
        penalty_points = 0
        available_points = PointTransaction.objects.filter(user=user).aggregate(
            total=Coalesce(Sum("points"), 0, output_field=IntegerField())
        )["total"]
        # A fixed five-point penalty is only applied when it can be deducted
        # without putting the student's balance below zero.
        if missed_days >= 7 and available_points >= abs(POINTS[PointTransaction.ActivityType.LOGIN_STREAK_PENALTY]):
            penalty, deducted = _award_points(
                user,
                activity_type=PointTransaction.ActivityType.LOGIN_STREAK_PENALTY,
                source_key=f"login-penalty:{streak.last_login_date}:{today}",
                message="টানা ৭ দিন লগইন না করায় ৫ পয়েন্ট কেটে নেওয়া হয়েছে।",
            )
            penalty_points = penalty.points if deducted else 0

        if streak.last_login_date == today - timedelta(days=1):
            streak.current_login_streak_days += 1
        else:
            streak.current_login_streak_days = 1
        streak.longest_login_streak_days = max(
            streak.longest_login_streak_days,
            streak.current_login_streak_days,
        )
        streak.last_login_date = today
        streak.save(update_fields=[
            "current_login_streak_days",
            "longest_login_streak_days",
            "last_login_date",
        ])

        daily, daily_awarded = _award_points(
            user,
            activity_type=PointTransaction.ActivityType.DAILY_LOGIN,
            source_key=f"daily-login:{today}",
            message="আজ লগইন করার জন্য ২ পয়েন্ট পেয়েছেন।",
        )
        bonus_points = 0
        if streak.current_login_streak_days % 7 == 0:
            bonus, bonus_awarded = _award_points(
                user,
                activity_type=PointTransaction.ActivityType.LOGIN_STREAK_BONUS,
                source_key=f"login-streak:{streak.current_login_streak_days}:{today}",
                message=f"টানা {streak.current_login_streak_days} দিন লগইন করার জন্য অতিরিক্ত ৫ পয়েন্ট পেয়েছেন।",
            )
            bonus_points = bonus.points if bonus_awarded else 0

    return {
        "daily_points": daily.points if daily_awarded else 0,
        "bonus_points": bonus_points,
        "penalty_points": penalty_points,
        "login_streak_days": streak.current_login_streak_days,
    }


def recompute_course_progress(user, course, *, last_lesson=None, last_video_lecture=None):
    lesson_ids = Lesson.objects.filter(module__course=course, is_published=True).values_list("id", flat=True)
    video_ids = ModuleVideoLecture.objects.filter(module__course=course, is_published=True).values_list("id", flat=True)
    mcq_ids = CourseMCQ.objects.filter(is_published=True).filter(
        Q(module__course=course) | Q(lesson__module__course=course)
    ).values_list("id", flat=True)
    cq_ids = CourseCQ.objects.filter(is_published=True).filter(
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
    progress.save()
    return progress

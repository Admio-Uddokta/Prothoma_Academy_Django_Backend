from datetime import timedelta

from django.db.models import IntegerField, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.models import User, UserRole, UserStreak
from apps.payments.models import (
    CourseEnrollment,
    EnrollmentStatus,
    PaymentSubmission,
    PaymentSubmissionStatus,
)
from apps.mcqs.models import CQAttempt, MCQAttempt
from apps.student_dashboard.models import (
    CourseProgress,
    PointTransaction,
    ProgressStatus,
)


BENGALI_WEEKDAYS = (
    "সোমবার",
    "মঙ্গলবার",
    "বুধবার",
    "বৃহস্পতিবার",
    "শুক্রবার",
    "শনিবার",
    "রবিবার",
)


class StudentDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        profile = getattr(user, "student_profile", None)
        profile_picture_url = None
        if profile and profile.profile_picture:
            profile_picture_url = request.build_absolute_uri(profile.profile_picture.url)

        # This endpoint powers the dashboard's first paint. Keep it deliberately
        # small: catalog, certificates, payments, rankings, and activity history
        # have their own endpoints and should not be duplicated here.
        enrollments = list(
            CourseEnrollment.objects.filter(
                user=user,
                status=EnrollmentStatus.ACTIVE,
            ).select_related("course")
        )
        course_ids = [enrollment.course_id for enrollment in enrollments]
        progress_by_course = {
            progress.course_id: progress
            for progress in CourseProgress.objects.filter(
                user=user,
                course_id__in=course_ids,
            ).select_related(
                "last_lesson__module",
                "last_video_lecture__module",
            )
        }

        def course_card(course, progress=None):
            cover_image_url = None
            if course.cover_image:
                cover_image_url = request.build_absolute_uri(course.cover_image.url)
            return {
                "id": course.id,
                "name": course.name,
                "slug": course.slug,
                "cover_image_url": cover_image_url,
                "progress_percent": progress.progress_percent if progress else 0,
                "status": progress.status if progress else ProgressStatus.NOT_STARTED,
                "last_accessed_at": progress.last_accessed_at if progress else None,
            }

        courses = [
            course_card(enrollment.course, progress_by_course.get(enrollment.course_id))
            for enrollment in enrollments
        ]
        courses.sort(
            key=lambda course: course["last_accessed_at"] is not None,
            reverse=True,
        )

        # Dashboard score is based on the first attempt only, never a retake.
        scores = list(
            MCQAttempt.objects.filter(user=user, is_retake=False).values_list(
                "score", flat=True
            )
        )
        scores.extend(
            CQAttempt.objects.filter(
                user=user, is_retake=False, status=CQAttempt.StatusChoices.GRADED
            ).values_list("total_marks", flat=True)
        )
        average_score = round(sum(scores) / len(scores), 2) if scores else 0
        total_points = PointTransaction.objects.filter(user=user).aggregate(
            total=Coalesce(Sum("points"), 0, output_field=IntegerField())
        )["total"]
        rank = None
        if user.role == UserRole.STUDENT:
            rank = (
                User.objects.filter(role=UserRole.STUDENT)
                .annotate(
                    total_points=Coalesce(
                        Sum("point_transactions__points"),
                        0,
                        output_field=IntegerField(),
                    )
                )
                .filter(
                    Q(total_points__gt=total_points)
                    | Q(total_points=total_points, id__lt=user.id)
                )
                .count()
                + 1
            )
        top_students = list(
            User.objects.filter(role=UserRole.STUDENT)
            .annotate(
                total_points=Coalesce(
                    Sum("point_transactions__points"),
                    0,
                    output_field=IntegerField(),
                )
            )
            .order_by("-total_points", "id")[:3]
        )
        leaderboard_entries = [
            {
                "rank": index,
                "name": student.get_short_name(),
                "points": student.total_points,
                "is_current_user": student.id == user.id,
            }
            for index, student in enumerate(top_students, start=1)
        ]
        if rank and user.id not in {student.id for student in top_students}:
            leaderboard_entries.append(
                {
                    "rank": rank,
                    "name": user.get_short_name(),
                    "points": total_points,
                    "is_current_user": True,
                }
            )
        # Auto-sync: if any pending enrollment has its latest submission rejected, revoke it
        for pe in list(CourseEnrollment.objects.filter(user=user, status=EnrollmentStatus.PENDING).select_related("course")):
            latest_sub = PaymentSubmission.objects.filter(user=user, course=pe.course).order_by("-submitted_at").first()
            if latest_sub and latest_sub.status == PaymentSubmissionStatus.REJECTED:
                pe.status = EnrollmentStatus.REVOKED
                pe.save(update_fields=["status", "updated_at"])

        pending_courses_count = CourseEnrollment.objects.filter(
            user=user,
            status=EnrollmentStatus.PENDING,
        ).count()
        streak, _ = UserStreak.objects.get_or_create(user=user)
        today = timezone.localdate()
        days_count = streak.current_login_streak_days
        if days_count > 7:
            days_count = days_count % 7
        login_dates = set(
            PointTransaction.objects.filter(
                user=user,
                created_at__date__gte=today - timedelta(days=6),
            ).values_list("created_at__date", flat=True)
        )
        streak_days = [
            {
                "date": today - timedelta(days=offset),
                "is_active": today - timedelta(days=offset) in login_dates,
            }
            for offset in range(6, -1, -1)
        ]
        login_dates = set(
            PointTransaction.objects.filter(
                user=user,
                created_at__date__gte=today - timedelta(days=6),
            ).values_list("created_at__date", flat=True)
        )
        streak_days = [
            {
                "date": today - timedelta(days=offset),
                "is_active": today - timedelta(days=offset) in login_dates,
            }
            for offset in range(6, -1, -1)
        ]
        # The reporting week runs Saturday through Friday. Start a fresh
        # reporting window every Saturday instead of showing a rolling 7 days.
        week_start = today - timedelta(days=(today.weekday() - 5) % 7)
        report_dates = [week_start + timedelta(days=offset) for offset in range(7)]
        daily_points = {
            item["created_at__date"]: item["points"]
            for item in PointTransaction.objects.filter(
                user=user,
                created_at__date__gte=week_start,
                created_at__date__lte=report_dates[-1],
            )
            .values("created_at__date")
            .annotate(points=Sum("points"))
        }
        weekly_report = {
            "days": [
                {
                    "day_name": BENGALI_WEEKDAYS[
                        report_date.weekday()
                    ],
                    "points_earned": daily_points.get(report_date, 0),
                }
                for report_date in report_dates
            ]
        }

        continue_learning = None
        in_progress = [
            progress
            for progress in progress_by_course.values()
            if progress.status == ProgressStatus.IN_PROGRESS
        ]
        if in_progress:
            progress = max(
                in_progress,
                key=lambda item: item.last_accessed_at or item.updated_at,
            )
            course = next(
                enrollment.course
                for enrollment in enrollments
                if enrollment.course_id == progress.course_id
            )
            resume = progress.last_lesson or progress.last_video_lecture
            module = resume.module if resume else None
            lesson = (
                progress.last_lesson
                if progress.last_lesson and progress.last_lesson.module_id == getattr(module, "id", None)
                else None
            )
            continue_learning = {
                "course_id": course.id,
                "course_name": course.name,
                "module_name": module.title if module else None,
                "module_id": module.id if module else None,
                "lesson_name": lesson.title if lesson else None,
                "lesson_id": lesson.id if lesson else None,
                "progress_percent": progress.progress_percent,
                "course": course_card(course, progress),
                "resume": (
                    {
                        "type": (
                            "lesson"
                            if progress.last_lesson_id
                            else "video_lecture"
                        ),
                        "id": resume.id,
                        "title": resume.title,
                    }
                    if resume
                    else None
                ),
            }

        completed_courses_count = sum(
            progress.status == ProgressStatus.COMPLETED
            for progress in progress_by_course.values()
        )

        return Response(
            {
                "message": "Student dashboard retrieved successfully",
                "data": {
                    "student": {
                        "name": user.get_short_name(),
                        "profile_picture_url": profile_picture_url,
                    },
                    "summary": {
                        "enrolled_courses_count": len(enrollments),
                        "pending_courses_count": pending_courses_count,
                        "completed_courses_count": completed_courses_count,
                        "average_score": average_score,
                        "total_points": total_points,
                        "rank": rank,
                    },
                    "streak": {
                        "current_days": streak.current_login_streak_days,
                        "longest_days": streak.longest_login_streak_days,
                        "days_count": days_count,
                        "days": streak_days,
                    },
                    "weekly_report": weekly_report,
                    "leaderboard": {"entries": leaderboard_entries},
                    "continue_learning": continue_learning,
                    "courses": courses,
                },
            },
            status=status.HTTP_200_OK,
        )

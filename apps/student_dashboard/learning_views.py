from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.content.services import has_course_access
from apps.lessons.models import Lesson, ModuleVideoLecture
from apps.student_dashboard.models import LessonProgress, ModuleVideoProgress, PointTransaction, ProgressStatus
from apps.student_dashboard.services.learning import record_learning_activity, recompute_course_progress


def _whole_number(value, field, *, minimum=0, maximum=None):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a whole number.")
    if number < minimum or (maximum is not None and number > maximum):
        raise ValueError(f"{field} must be between {minimum} and {maximum}.")
    return number


class StudentLessonProgressView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, lesson_id):
        lesson = Lesson.objects.select_related("module__course").filter(pk=lesson_id, is_published=True).first()
        if not lesson:
            return Response({"message": "Lesson not found."}, status=status.HTTP_404_NOT_FOUND)
        if not has_course_access(request.user, lesson.module.course):
            return Response({"message": "You do not have access to this lesson."}, status=status.HTTP_403_FORBIDDEN)
        try:
            percent = _whole_number(request.data.get("progress_percent", 100), "progress_percent", maximum=100)
            position = _whole_number(request.data.get("last_position_seconds", 0), "last_position_seconds")
            study_seconds = _whole_number(request.data.get("study_seconds", 0), "study_seconds")
        except ValueError as error:
            return Response({"message": str(error)}, status=status.HTTP_400_BAD_REQUEST)

        progress, _ = LessonProgress.objects.get_or_create(user=request.user, lesson=lesson)
        newly_completed = progress.status != ProgressStatus.COMPLETED and percent == 100
        progress.progress_percent = max(progress.progress_percent, percent)
        progress.last_position_seconds = max(progress.last_position_seconds, position)
        progress.last_viewed_at = timezone.now()
        progress.status = ProgressStatus.COMPLETED if progress.progress_percent == 100 else ProgressStatus.IN_PROGRESS
        if newly_completed:
            progress.completed_at = progress.last_viewed_at
        progress.save()
        record_learning_activity(
            request.user,
            study_seconds=study_seconds,
            lessons_completed=1 if newly_completed else 0,
            activity_type=PointTransaction.ActivityType.LESSON_COMPLETED if newly_completed else None,
            source_key=f"lesson:{lesson.id}:completed" if newly_completed else None,
        )
        course_progress = recompute_course_progress(request.user, lesson.module.course, last_lesson=lesson)
        return Response({"data": {"lesson_id": lesson.id, "status": progress.status, "progress_percent": progress.progress_percent, "course_progress_percent": course_progress.progress_percent}})


class StudentModuleVideoProgressView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, video_id):
        video = ModuleVideoLecture.objects.select_related("module__course").filter(pk=video_id, is_published=True).first()
        if not video:
            return Response({"message": "Video lecture not found."}, status=status.HTTP_404_NOT_FOUND)
        if not has_course_access(request.user, video.module.course):
            return Response({"message": "You do not have access to this video."}, status=status.HTTP_403_FORBIDDEN)
        try:
            watched_seconds = _whole_number(request.data.get("watched_seconds", 0), "watched_seconds")
            study_seconds = _whole_number(request.data.get("study_seconds", 0), "study_seconds")
            default_percent = round(watched_seconds * 100 / video.duration_seconds) if video.duration_seconds else 0
            percent = _whole_number(request.data.get("progress_percent", default_percent), "progress_percent", maximum=100)
        except ValueError as error:
            return Response({"message": str(error)}, status=status.HTTP_400_BAD_REQUEST)

        progress, _ = ModuleVideoProgress.objects.get_or_create(user=request.user, video_lecture=video)
        newly_completed = progress.status != ProgressStatus.COMPLETED and percent == 100
        progress.watched_seconds = max(progress.watched_seconds, watched_seconds)
        progress.progress_percent = max(progress.progress_percent, percent)
        progress.last_viewed_at = timezone.now()
        progress.status = ProgressStatus.COMPLETED if progress.progress_percent == 100 else ProgressStatus.IN_PROGRESS
        if newly_completed:
            progress.completed_at = progress.last_viewed_at
        progress.save()
        record_learning_activity(
            request.user,
            study_seconds=study_seconds,
            videos_completed=1 if newly_completed else 0,
            activity_type=PointTransaction.ActivityType.VIDEO_COMPLETED if newly_completed else None,
            source_key=f"video:{video.id}:completed" if newly_completed else None,
        )
        course_progress = recompute_course_progress(request.user, video.module.course, last_video_lecture=video)
        return Response({"data": {"video_id": video.id, "status": progress.status, "progress_percent": progress.progress_percent, "course_progress_percent": course_progress.progress_percent}})

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.conf import settings
from django.db.models import Max, Q
from django.utils import timezone
from django.shortcuts import get_object_or_404
from apps.lessons.models import Lesson, Module, ModuleVideoLecture
from apps.lessons.serializers import ModuleVideoLectureSerializer, LessonCreateSerializer, LessonSerializer, ModuleSerializer
from apps.courses.services import get_module_access
from apps.mcqs.models import CourseCQ, CourseMCQ, CQAttempt, MCQAttempt
from apps.mcqs.serializers import (
    MCQPublicSerializer,
    StudentCourseCQSerializer,
    StudentCQAttemptSerializer,
    StudentMCQAttemptSerializer,
)
from apps.student_dashboard.serializers import LessonResourceSerializer
from apps.student_dashboard.models import LessonProgress, ModuleVideoProgress, ProgressStatus
from apps.student_dashboard.services.learning import recompute_course_progress
from apps.access_management.common import get_object_or_404_response
from apps.courses.models import Course
from apps.teacher_dashboard.models import TeacherProfile

class ModuleDetailView(APIView):
    """Return all modules and their items; only the first module is accessible."""

    def get(self, request, module_id):
        module, err = get_object_or_404_response(
            Module.objects.filter(is_published=True).select_related("course"),
            "Module not found.",
            id=module_id,
        )
        if err:
            return err

        course = module.course
        all_modules = (
            Module.objects.filter(course=course, is_published=True)
            .order_by("order", "id")
        )

        user = request.user
        mcq_attempts = set()
        cq_attempts = set()
        completed_lessons = set()
        completed_videos = set()
        if user.is_authenticated:
            mcq_attempts = set(MCQAttempt.objects.filter(user=user).values_list('mcq_id', flat=True))
            cq_attempts = set(CQAttempt.objects.filter(user=user).values_list('cq_id', flat=True))
            completed_lessons = set(LessonProgress.objects.filter(
                user=user, status=ProgressStatus.COMPLETED,
                lesson__module__course=course,
            ).values_list("lesson_id", flat=True))
            completed_videos = set(ModuleVideoProgress.objects.filter(
                user=user, status=ProgressStatus.COMPLETED,
                video_lecture__module__course=course,
            ).values_list("video_lecture_id", flat=True))

        def _build_items(module_obj):
            lessons = list(
                Lesson.objects.filter(module=module_obj, is_published=True)
                .prefetch_related("mcqs")
                .order_by("order", "created_at")
            )
            video_lectures = list(
                ModuleVideoLecture.objects.filter(
                    module=module_obj, is_published=True
                ).order_by("order", "created_at")
            )

            cqs_by_id = {
                cq.id: cq
                for cq in CourseCQ.objects.filter(module=module_obj, is_published=True)
            }
            mcqs_by_id = {
                mcq.id: mcq
                for mcq in CourseMCQ.objects.filter(module=module_obj, is_published=True)
            }
            for lesson in lessons:
                mcqs_by_id.update({mcq.id: mcq for mcq in lesson.mcqs.filter(is_published=True)})

            items = []
            for lesson in lessons:
                items.append(
                    {
                        "type": "lesson",
                        "id": lesson.id,
                        "title": lesson.title,
                        "slug": lesson.slug,
                        "is_preview": lesson.is_preview,
                        "is_complete": lesson.id in completed_lessons,
                    }
                )
            for video in video_lectures:
                items.append(
                    {
                        "type": "video",
                        "id": video.id,
                        "title": video.title,
                        "slug": video.slug,
                        "duration_seconds": video.duration_seconds,
                        "is_preview": video.is_preview,
                        "is_complete": video.id in completed_videos,
                    }
                )
            for cq in sorted(cqs_by_id.values(), key=lambda cq: (cq.order, -cq.id)):
                items.append(
                    {
                        "type": "cq_exam" if cq.is_duration_enabled else "cq_practice",
                        "id": cq.id,
                        "title": cq.title,
                        "duration_minutes": cq.duration_minutes,
                        "is_duration_enabled": cq.is_duration_enabled,
                        "is_retake": cq.id in cq_attempts,
                        "is_complete": cq.id in cq_attempts,
                    }
                )
            for mcq in sorted(mcqs_by_id.values(), key=lambda mcq: (mcq.order, -mcq.id)):
                items.append(
                    {
                        "type": "mcq_exam" if mcq.is_duration_enabled else "mcq_practice",
                        "id": mcq.id,
                        "title": mcq.title,
                        "duration_minutes": mcq.duration_minutes,
                        "is_duration_enabled": mcq.is_duration_enabled,
                        "is_retake": mcq.id in mcq_attempts,
                        "is_complete": mcq.id in mcq_attempts,
                    }
                )
            return items

        modules_data = []
        for mod in all_modules:
            access = get_module_access(request.user, mod)
            modules_data.append(
                {
                    "id": mod.id,
                    "title": mod.title,
                    "order": mod.order,
                    "is_accessible": access["is_accessible"],
                    "items": _build_items(mod),
                }
            )

        sibling_ids = list(all_modules.values_list("id", flat=True))
        position = sibling_ids.index(module_id)

        return Response(
            {
                "message": "Module retrieved successfully",
                "data": {
                    "course": {
                        "id": course.id,
                        "name": course.name,
                        "slug": course.slug,
                    },
                    "modules": modules_data,
                    "navigation": {
                        "previous_module_id": sibling_ids[position - 1] if position else None,
                        "next_module_id": sibling_ids[position + 1]
                        if position + 1 < len(sibling_ids)
                        else None,
                    },
                },
            },
            status=status.HTTP_200_OK,
        )


class ModuleContentDetailView(APIView):
    """Return full content only after a student selects a module list item.

    Business Logic:
    - Module list/details: Free for everyone (browsing)
    - Content access (lesson/video/mcq/cq): Requires login
    - First module content: Free after login
    - Other modules content: Requires enrollment
    """

    def get(self, request, content_type, content_id):
        # Step 1: Check if user is authenticated
        if not request.user.is_authenticated:
            return Response(
                {
                    "message": "Please login to access course content.",
                    "requires_login": True,
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

        original_content_type = content_type.lower()
        content_type = original_content_type

        # Normalize exam/practice types to base types
        is_practice = original_content_type in {"cq_practice", "mcq_practice"}
        if content_type in {"cq_exam", "cq_practice"}:
            content_type = "cq"
        elif content_type in {"mcq_exam", "mcq_practice"}:
            content_type = "mcq"

        content = None
        module = None

        if content_type == "lesson":
            content = (
                Lesson.objects.filter(id=content_id, is_published=True)
                .select_related("module__course")
                .prefetch_related("resources")
                .first()
            )
            module = content.module if content else None
        elif content_type == "video":
            content = (
                ModuleVideoLecture.objects.filter(id=content_id, is_published=True)
                .select_related("module__course")
                .first()
            )
            module = content.module if content else None
        elif content_type in {"cq", "mcq"}:
            if content_type == "cq":
                content = (
                    CourseCQ.objects.filter(id=content_id, is_published=True)
                    .select_related("module__course")
                    .prefetch_related("questions")
                    .first()
                )
            else:
                content = (
                    CourseMCQ.objects.filter(id=content_id, is_published=True)
                    .select_related("module__course", "lesson__module__course")
                    .prefetch_related("questions")
                    .first()
                )
            if content:
                module = content.module if content_type == "cq" else content.module or (
                    content.lesson.module if content.lesson_id else None
                )
        else:
            return Response(
                {"message": "content_type must be lesson, video, cq, or mcq."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not content or not module:
            return Response({"message": "Content not found."}, status=status.HTTP_404_NOT_FOUND)

        # Step 2: Check module access (after login check)
        access = get_module_access(request.user, module)
        if not access["is_accessible"]:
            if access["requires_purchase"]:
                return Response(
                    {
                        "message": "Purchase this course to unlock this content.",
                        "requires_purchase": True,
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )
            else:
                return Response(
                    {"message": "You don't have access to this content."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        # Opening a lesson detail is the student's latest learning activity,
        # and this endpoint treats the opened lesson as completed.
        if content_type == "lesson" and request.user.is_authenticated:
            now = timezone.now()
            lesson_progress, _ = LessonProgress.objects.get_or_create(
                user=request.user,
                lesson=content,
            )
            lesson_progress.progress_percent = 100
            lesson_progress.status = ProgressStatus.COMPLETED
            lesson_progress.last_viewed_at = now
            if not lesson_progress.completed_at:
                lesson_progress.completed_at = now
            lesson_progress.save(update_fields=[
                "progress_percent",
                "status",
                "last_viewed_at",
                "completed_at",
            ])
            recompute_course_progress(
                request.user,
                module.course,
                last_lesson=content,
            )

        # Practice CQ/MCQ: opening (fetching data) counts as completed.
        practice_completed = False
        if is_practice and request.user.is_authenticated:
            practice_completed = True
            # Create a placeholder attempt so module-details also shows is_complete.
            if original_content_type == "mcq_practice":
                MCQAttempt.objects.get_or_create(
                    user=request.user, mcq=content,
                    defaults={"score": 0, "is_retake": False},
                )
            elif original_content_type == "cq_practice":
                CQAttempt.objects.get_or_create(
                    user=request.user, cq=content,
                    defaults={"is_retake": False},
                )
            recompute_course_progress(request.user, module.course)

        if content_type == "lesson":
            detail = {
                "id": content.id,
                "title": content.title,
                "slug": content.slug,
                "description": content.description,
                "body_content": content.body_content,
                "resources": LessonResourceSerializer(
                    content.resources.filter(is_published=True).order_by("order", "created_at"),
                    many=True,
                    context={"request": request},
                ).data,
            }
        elif content_type == "video":
            detail = ModuleVideoLectureSerializer(content, context={"request": request}).data
        elif content_type == "cq":
            detail = StudentCourseCQSerializer(content, context={"request": request}).data
        else:
            detail = MCQPublicSerializer(content, context={"request": request}).data

        response_type = content_type
        if content_type == "cq":
            response_type = "cq_exam" if content.is_duration_enabled else "cq_practice"
        elif content_type == "mcq":
            response_type = "mcq_exam" if content.is_duration_enabled else "mcq_practice"

        submission = None
        if content_type == "cq":
            submission = (
                CQAttempt.objects.filter(user=request.user, cq=content, is_submitted=True)
                .prefetch_related("answers__question")
                .order_by("-submitted_at", "-id")
                .first()
            )
            if submission:
                submission = StudentCQAttemptSerializer(
                    submission, context={"request": request}
                ).data
        elif content_type == "mcq" and (
            content.is_duration_enabled or content.mode == CourseMCQ.Mode.QUIZ
        ):
            submission = (
                MCQAttempt.objects.filter(user=request.user, mcq=content, is_submitted=True)
                .order_by("-submitted_at", "-id")
                .first()
            )
            if submission:
                submission = StudentMCQAttemptSerializer(
                    submission, context={"request": request}
                ).data

        return Response(
            {
                "message": "Content retrieved successfully",
                "data": {
                    "type": response_type,
                    "is_completed": (
                        (content_type == "lesson" and request.user.is_authenticated)
                        or practice_completed
                        or (content_type in {"cq", "mcq"} and submission is not None)
                    ),
                    "submission": submission,
                    "course": {"id": module.course_id, "name": module.course.name, "slug": module.course.slug},
                    "module": {"id": module.id, "title": module.title, "slug": module.slug},
                    "content": detail,
                },
            },
            status=status.HTTP_200_OK,
        )


# --- Migrated from content app ---

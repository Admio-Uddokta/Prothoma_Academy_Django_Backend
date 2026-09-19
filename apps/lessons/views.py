from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.content.services import get_module_access, has_course_access
from apps.quizzes.models import CourseCQ, CourseMCQ
from apps.student_dashboard.serializers import (
    QuizPublicSerializer,
    StudentCourseCQSerializer,
)

from .models import Lesson, Module, ModuleVideoLecture
from .serializers import ModuleVideoLectureSerializer


class ModuleDetailView(APIView):
    """Return the published content and navigation data for one module."""

    def get(self, request, module_id):
        module = (
            Module.objects.filter(id=module_id)
            .select_related("course")
            .first()
        )
        if module is None:
            return Response(
                {"message": "Module not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        has_access = has_course_access(request.user, module.course)
        access = get_module_access(request.user, module)
        if not access["is_accessible"]:
            response_status = (
                status.HTTP_401_UNAUTHORIZED
                if access["requires_login"]
                else status.HTTP_403_FORBIDDEN
            )
            return Response(
                {
                    "message": (
                        "Please log in to access this module."
                        if access["requires_login"]
                        else "Purchase this course to unlock this module."
                    ),
                    "data": {
                        "module_id": module.id,
                        "course_id": module.course_id,
                        "is_accessible": False,
                        **access,
                    },
                },
                status=response_status,
            )
        lessons = list(
            Lesson.objects.filter(module=module, is_published=True)
            .prefetch_related("resources", "mcqs", "cqs")
            .order_by("order", "created_at")
        )
        video_lectures = ModuleVideoLecture.objects.filter(
            module=module, is_published=True
        ).order_by("order", "created_at")

        lesson_data = []
        for lesson in lessons:
            lesson_data.append(
                {
                    "id": lesson.id,
                    "title": lesson.title,
                    "slug": lesson.slug,
                    "description": lesson.description,
                    "body_content": lesson.body_content if has_access or lesson.is_preview else "",
                    "order": lesson.order,
                    "is_preview": lesson.is_preview,
                    "is_accessible": access["is_accessible"],
                    "resource_count": lesson.resources.filter(is_published=True).count(),
                    "quiz_count": lesson.mcqs.filter(is_active=True).count(),
                    "cq_count": lesson.cqs.filter(is_active=True).count(),
                }
            )

        module_quizzes = CourseMCQ.objects.filter(
            module=module,
            lesson__isnull=True,
            is_active=True,
        ).prefetch_related("questions").order_by("order", "created_at")
        module_cqs = CourseCQ.objects.filter(
            module=module,
            lesson__isnull=True,
            is_active=True,
        ).prefetch_related("questions").order_by("order", "created_at")

        return Response(
            {
                "message": "Module retrieved successfully",
                "data": {
                    "module": {
                        "id": module.id,
                        "title": module.title,
                        "slug": module.slug,
                        "description": module.description,
                        "body_content": module.body_content if access["is_accessible"] else "",
                        "order": module.order,
                        "is_published": module.is_published,
                    },
                    "course": {
                        "id": module.course.id,
                        "name": module.course.name,
                        "slug": module.course.slug,
                    },
                    "has_access": has_access,
                    "is_accessible": access["is_accessible"],
                    "access_status": access["status"],
                    "lessons": lesson_data,
                    "video_lectures": ModuleVideoLectureSerializer(
                        video_lectures,
                        many=True,
                        context={"request": request},
                    ).data,
                    "mcqs": (
                        QuizPublicSerializer(
                            module_quizzes,
                            many=True,
                            context={"request": request},
                        ).data
                        if has_access
                        else []
                    ),
                    "cqs": (
                        StudentCourseCQSerializer(
                            module_cqs,
                            many=True,
                            context={"request": request},
                        ).data
                        if has_access
                        else []
                    ),
                },
            },
            status=status.HTTP_200_OK,
        )

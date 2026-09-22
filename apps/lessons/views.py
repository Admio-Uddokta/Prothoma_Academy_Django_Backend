from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.content.services import get_module_access
from apps.mcqs.models import CourseCQ, CourseMCQ
from apps.mcqs.serializers import (
    MCQPublicSerializer,
    StudentCourseCQSerializer,
)
from apps.student_dashboard.serializers import LessonResourceSerializer

from .models import Lesson, Module, ModuleVideoLecture
from .serializers import ModuleVideoLectureSerializer


class ModuleDetailView(APIView):
    """Return the compact, ordered list used by the module learning screen."""

    def get(self, request, module_id):
        module = (
            Module.objects.filter(id=module_id, is_published=True)
            .select_related("course")
            .first()
        )
        if module is None:
            return Response(
                {"message": "Module not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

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
            .prefetch_related("mcqs", "cqs")
            .order_by("order", "created_at")
        )
        video_lectures = list(ModuleVideoLecture.objects.filter(
            module=module, is_published=True
        ).order_by("order", "created_at"))

        cqs_by_id = {
            cq.id: cq
            for cq in CourseCQ.objects.filter(module=module, is_active=True)
        }
        mcqs_by_id = {
            mcq.id: mcq
            for mcq in CourseMCQ.objects.filter(module=module, is_active=True)
        }
        for lesson in lessons:
            cqs_by_id.update({cq.id: cq for cq in lesson.cqs.filter(is_active=True)})
            mcqs_by_id.update({mcq.id: mcq for mcq in lesson.mcqs.filter(is_active=True)})

        items = []
        for lesson in lessons:
            items.append(
                {
                    "type": "lesson",
                    "id": lesson.id,
                    "title": lesson.title,
                    "slug": lesson.slug,
                    "is_preview": lesson.is_preview,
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
                }
            )
        for cq in sorted(cqs_by_id.values(), key=lambda cq: (cq.order, -cq.id)):
            items.append(
                {
                    "type": "cq",
                    "id": cq.id,
                    "title": cq.title,
                    "duration_minutes": cq.duration_minutes,
                    "is_duration_enabled": cq.is_duration_enabled,
                }
            )
        for mcq in sorted(mcqs_by_id.values(), key=lambda mcq: (mcq.order, -mcq.id)):
            items.append(
                {
                    "type": "mcq",
                    "id": mcq.id,
                    "title": mcq.title,
                    "duration_minutes": mcq.duration_minutes,
                    "is_duration_enabled": mcq.is_duration_enabled,
                }
            )

        siblings = Module.objects.filter(
            course=module.course, is_published=True
        ).order_by("order", "title")
        sibling_ids = list(siblings.values_list("id", flat=True))
        position = sibling_ids.index(module.id)

        return Response(
            {
                "message": "Module retrieved successfully",
                "data": {
                    "module": {
                        "id": module.id,
                        "title": module.title,
                        "order": module.order,
                    },
                    "course": {
                        "id": module.course.id,
                        "name": module.course.name,
                        "slug": module.course.slug,
                    },
                    "is_accessible": access["is_accessible"],
                    "items": items,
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
    """Return full content only after a student selects a module list item."""

    permission_classes = [IsAuthenticated]

    def get(self, request, content_type, content_id):
        content_type = content_type.lower()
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
            model = CourseCQ if content_type == "cq" else CourseMCQ
            content = (
                model.objects.filter(id=content_id, is_active=True)
                .select_related("module__course", "lesson__module__course")
                .prefetch_related("questions")
                .first()
            )
            if content:
                module = content.module or (
                    content.lesson.module if content.lesson_id else None
                )
        else:
            return Response(
                {"message": "content_type must be lesson, video, cq, or mcq."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not content or not module:
            return Response({"message": "Content not found."}, status=status.HTTP_404_NOT_FOUND)

        access = get_module_access(request.user, module)
        if not access["is_accessible"]:
            return Response(
                {"message": "Purchase this course to unlock this content."},
                status=status.HTTP_403_FORBIDDEN,
            )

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

        return Response(
            {
                "message": "Content retrieved successfully",
                "data": {
                    "type": content_type,
                    "course": {"id": module.course_id, "name": module.course.name, "slug": module.course.slug},
                    "module": {"id": module.id, "title": module.title, "slug": module.slug},
                    "content": detail,
                },
            },
            status=status.HTTP_200_OK,
        )

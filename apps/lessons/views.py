from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import PermissionDenied, ValidationError
from django.conf import settings
from django.db.models import Max, Q
from django.utils import timezone

from apps.courses.services import get_module_access
from apps.mcqs.models import CourseCQ, CourseMCQ, CQAttempt, MCQAttempt
from apps.mcqs.serializers import (
    MCQPublicSerializer,
    StudentCourseCQSerializer,
)
from apps.student_dashboard.serializers import LessonResourceSerializer
from apps.student_dashboard.models import LessonProgress, ModuleVideoProgress, ProgressStatus
from apps.student_dashboard.services.learning import recompute_course_progress

from .models import Lesson, Module, ModuleVideoLecture
from .serializers import ModuleVideoLectureSerializer
from .serializers import LessonCreateSerializer, LessonSerializer, ModuleSerializer
from apps.courses.models import Course
from apps.teacher_dashboard.models import TeacherProfile


class ModuleDetailView(APIView):
    """Return all modules and their items; only the first module is accessible."""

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
                .prefetch_related("mcqs", "cqs")
                .order_by("order", "created_at")
            )
            video_lectures = list(
                ModuleVideoLecture.objects.filter(
                    module=module_obj, is_published=True
                ).order_by("order", "created_at")
            )

            cqs_by_id = {
                cq.id: cq
                for cq in CourseCQ.objects.filter(module=module_obj, is_active=True)
            }
            mcqs_by_id = {
                mcq.id: mcq
                for mcq in CourseMCQ.objects.filter(module=module_obj, is_active=True)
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
    """Return full content only after a student selects a module list item."""

    # permission_classes = [IsAuthenticated]

    def get(self, request, content_type, content_id):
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

        return Response(
            {
                "message": "Content retrieved successfully",
                "data": {
                    "type": response_type,
                    "is_completed": (
                        (content_type == "lesson" and request.user.is_authenticated)
                        or practice_completed
                    ),
                    "course": {"id": module.course_id, "name": module.course.name, "slug": module.course.slug},
                    "module": {"id": module.id, "title": module.title, "slug": module.slug},
                    "content": detail,
                },
            },
            status=status.HTTP_200_OK,
        )


# --- Migrated from content app ---
import json
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods
from django.utils.text import slugify
from apps.lessons.models import LessonResource, LessonResourceType
from apps.lessons.services import ensure_primary_lesson

def _serialize_resource(resource):
    file_url = resource.file.url if resource.file else ""
    youtube_embed_url = resource.get_youtube_embed_url()
    content_type = resource.content_type
    if content_type == LessonResourceType.VIDEO and youtube_embed_url:
        content_type = "youtube"
    external_url = resource.external_url or ""
    if resource.content_type == LessonResourceType.IMAGE:
        image_url = file_url or external_url
    elif resource.content_type == LessonResourceType.AUDIO:
        image_url = ""
        audio_url = file_url or external_url
    else:
        image_url = ""
        audio_url = ""
    video_url = file_url or external_url if resource.content_type == LessonResourceType.VIDEO else ""
    return {
        "ok": True,
        "id": resource.id,
        "lesson_id": resource.lesson_id,
        "module_id": resource.lesson.module_id,
        "title": resource.title,
        "content_type": content_type,
        "text_content": resource.text_content or "",
        "file_url": file_url,
        "image_url": image_url,
        "audio_url": audio_url,
        "video_url": video_url,
        "youtube_url": external_url if resource.get_youtube_embed_url() else "",
        "youtube_embed_url": youtube_embed_url,
        "external_url": external_url,
        "embed_url": resource.embed_url or "",
        "duration_seconds": resource.duration_seconds,
        "created_at": resource.created_at.isoformat(),
    }

def _parse_api_payload(request):
    data = {}
    files = request.FILES
    if request.content_type and "multipart/form-data" in request.content_type:
        data = request.POST.dict()
    elif request.body:
        try:
            data = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}, {}, JsonResponse({"ok": False, "error": "Invalid JSON"}, status=400)
    return data, files, None

def _build_resource_slug(title, lesson):
    base = slugify(title) or "resource"
    slug = base
    counter = 1
    while lesson.resources.exclude(pk=getattr(lesson, "pk", None)).filter(slug=slug).exists():
        slug = f"{base}-{counter}"
        counter += 1
    return slug

@require_http_methods(["POST"])
def api_ic_create(request, module_id):
    module = get_object_or_404(Module, id=module_id)
    lesson = ensure_primary_lesson(module)
    data, files, error = _parse_api_payload(request)
    if error:
        return error
    resource = LessonResource(
        lesson=lesson,
        title=(data.get("title") or "Untitled").strip() or "Untitled",
        content_type=data.get("content_type", LessonResourceType.TEXT),
        order=lesson.resources.count() + 1,
        is_preview=lesson.is_preview,
        is_published=True,
        text_content=data.get("text_content", ""),
        external_url=data.get("youtube_url") or data.get("external_url") or "",
        embed_url=data.get("embed_url") or "",
    )
    uploaded_file = files.get("image") or files.get("audio") or files.get("video") or files.get("file")
    if uploaded_file:
        resource.file = uploaded_file
    if resource.content_type == LessonResourceType.VIDEO and data.get("video_url"):
        resource.external_url = data.get("video_url")
    resource.slug = _build_resource_slug(resource.title, lesson)
    resource.save()
    return JsonResponse(_serialize_resource(resource), status=201)


class ModuleListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        module_id = request.query_params.get("module_id", None)
        course_id = request.query_params.get("course_id", None)

        if not profile and not user.is_staff:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        if user.is_staff:
            if course_id:
                try:
                    course = Course.objects.get(id=course_id)
                except Course.DoesNotExist:
                    return Response(
                        {"message": "Course not found."},
                        status=status.HTTP_404_NOT_FOUND
                    )
                if module_id:
                    try:
                        module = course.modules.get(id=module_id)
                    except Module.DoesNotExist:
                        return Response(
                            {"message": "Module not found."},
                            status=status.HTTP_404_NOT_FOUND
                        )
                    serializer = ModuleSerializer(module)
                    return Response(
                        {
                            "message": "Module retrieved successfully",
                            "data": serializer.data
                        },
                        status=status.HTTP_200_OK
                    )
                modules = course.modules.all()
            else:
                if module_id:
                    try:
                        module = Module.objects.get(id=module_id)
                    except Module.DoesNotExist:
                        return Response(
                            {"message": "Module not found."},
                            status=status.HTTP_404_NOT_FOUND
                        )
                    serializer = ModuleSerializer(module)
                    return Response(
                        {
                            "message": "Module retrieved successfully",
                            "data": serializer.data
                        },
                        status=status.HTTP_200_OK
                    )
                modules = Module.objects.all()
        else:
            if not course_id:
                modules = Module.objects.filter(Q(course__teacher=profile) | Q(course__teachers=profile)).distinct()
            else:
                try:
                    course = Course.objects.get(Q(teacher=profile) | Q(teachers=profile), id=course_id)
                except Course.DoesNotExist:
                    return Response(
                        {"message": "Course not found."},
                        status=status.HTTP_404_NOT_FOUND
                    )
                if module_id:
                    try:
                        module = course.modules.get(id=module_id)
                    except Module.DoesNotExist:
                        return Response(
                            {"message": "Module not found."},
                            status=status.HTTP_404_NOT_FOUND
                        )
                    serializer = ModuleSerializer(module)
                    return Response(
                        {
                            "message": "Module retrieved successfully",
                            "data": serializer.data
                        },
                        status=status.HTTP_200_OK
                    )
                modules = course.modules.all()

        serializer = ModuleSerializer(modules, many=True)
        return Response(
            {
                "message": "Module list retrieved successfully",
                "data": serializer.data
            },
            status=status.HTTP_200_OK
        )

    def post(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        if not profile and not user.is_staff:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        course_id = request.query_params.get("course_id", None)

        try:
            if user.is_staff:
                course = Course.objects.get(id=course_id)
            else:
                course = Course.objects.get(Q(teacher=profile) | Q(teachers=profile), id=course_id)
        except Course.DoesNotExist:
            return Response(
                {"message": "Course not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ModuleSerializer(data=request.data)

        if serializer.is_valid():
            module = serializer.save(course=course)
            return Response(
                {
                    "message": "Module created successfully",
                    "data": ModuleSerializer(module).data
                },
                status=status.HTTP_201_CREATED
            )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


    def patch(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        course_id = request.query_params.get("course_id", None)
        module_id = request.query_params.get("module_id", None)

        if not profile and not user.is_staff:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        if not module_id:
            return Response(
                {"message": "Module ID is required for updating."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            if user.is_staff:
                if course_id:
                    module = Module.objects.get(id=module_id, course_id=course_id)
                else:
                    module = Module.objects.get(id=module_id)
            else:
                module = Module.objects.get(id=module_id, course__in=Course.objects.filter(Q(teacher=profile) | Q(teachers=profile), id=course_id))
        except Module.DoesNotExist:
            return Response(
                {"message": "Module not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ModuleSerializer(module, data=request.data, partial=True)

        if serializer.is_valid():
            serializer.save()
            return Response(
                {
                    "message": "Module updated successfully",
                    "data": serializer.data
                },
                status=status.HTTP_200_OK
            )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        course_id = request.query_params.get("course_id", None)
        module_id = request.query_params.get("module_id", None)

        if not profile and not user.is_staff:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        if not module_id:
            return Response(
                {"message": "Module ID is required for deletion."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            if user.is_staff:
                if course_id:
                    module = Module.objects.get(id=module_id, course_id=course_id)
                else:
                    module = Module.objects.get(id=module_id)
            else:
                module = Module.objects.get(id=module_id, course__in=Course.objects.filter(Q(teacher=profile) | Q(teachers=profile), id=course_id))
        except Module.DoesNotExist:
            return Response(
                {"message": "Module not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        module.delete()

        return Response(
            {
                "message": "Module deleted successfully"
            },
            status=status.HTTP_200_OK
        )


class LessonListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        if not profile and not user.is_staff:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        module_id = request.query_params.get("module_id") or request.data.get("module_id")
        lesson_id = request.query_params.get("lesson_id")
        course_id = request.query_params.get("course_id")
        category_id = request.query_params.get("category_id")
        subcategory_id = request.query_params.get("subcategory_id")

        if module_id:
            try:
                if user.is_staff:
                    module = Module.objects.select_related("course").get(id=module_id)
                else:
                    module = Module.objects.select_related("course").get(
                        Q(course__teacher=profile) | Q(course__teachers=profile), id=module_id
                    )
            except Module.DoesNotExist:
                return Response(
                    {"message": "Module not found."},
                    status=status.HTTP_404_NOT_FOUND
                )
        # Get single lesson
        if lesson_id:
            try:
                if user.is_staff:
                    lesson = Lesson.objects.prefetch_related("resources").get(id=lesson_id)
                else:
                    lesson = Lesson.objects.prefetch_related("resources").get(
                        Q(module__course__teacher=profile) | Q(module__course__teachers=profile), id=lesson_id
                    )
            except Lesson.DoesNotExist:
                return Response(
                    {"message": "Lesson not found."},
                    status=status.HTTP_404_NOT_FOUND
                )

            serializer = LessonSerializer(
                lesson,
                context={"request": request}
            )

            return Response(
                {
                    "message": "Lesson retrieved successfully",
                    "data": serializer.data
                },
                status=status.HTTP_200_OK
            )

        # Get all lessons, optionally filtered by course or module
        if user.is_staff:
            lessons = Lesson.objects.all()
        else:
            lessons = Lesson.objects.filter(
                Q(module__course__teacher=profile) | Q(module__course__teachers=profile)
            ).distinct()

        if course_id:
            lessons = lessons.filter(module__course__id=course_id)
        if category_id:
            lessons = lessons.filter(
                module__course__subcategory__category_id=category_id
            )
        if subcategory_id:
            lessons = lessons.filter(
                module__course__subcategory_id=subcategory_id
            )
        if module_id:
            lessons = lessons.filter(module__id=module_id)

        lessons = lessons.prefetch_related("resources").order_by("order", "id")

        page_param = request.query_params.get("page")
        limit_param = request.query_params.get("limit")

        if page_param or limit_param:
            try:
                page = int(page_param or 1)
            except (TypeError, ValueError):
                page = 1
            if page < 1:
                page = 1

            try:
                limit = int(limit_param or 20)
            except (TypeError, ValueError):
                limit = 20
            if limit < 1:
                limit = 20

            total = lessons.count()
            start = (page - 1) * limit
            end = start + limit
            lessons_page = lessons[start:end]
            serializer = LessonSerializer(
                lessons_page,
                many=True,
                context={"request": request}
            )

            return Response(
                {
                    "message": "Lesson list retrieved successfully",
                    "data": serializer.data,
                    "pagination": {
                        "total": total,
                        "page": page,
                        "limit": limit,
                        "pages": (total + limit - 1) // limit if limit else 1,
                    },
                },
                status=status.HTTP_200_OK
            )

        serializer = LessonSerializer(
            lessons,
            many=True,
            context={"request": request}
        )

        return Response(
            {
                "message": "Lesson list retrieved successfully",
                "data": serializer.data
            },
            status=status.HTTP_200_OK
        )

    def post(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        if not profile and not user.is_staff:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        module_id = request.query_params.get("module_id") or request.data.get("module_id")

        if not module_id:
            return Response(
                {"module_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if hasattr(request.data, '_mutable'):
            request.data._mutable = True
            request.data["module"] = module_id
            request.data._mutable = False
            payload = request.data
        else:
            payload = dict(request.data)
            payload["module"] = module_id

        serializer = LessonCreateSerializer(
            data=payload,
            context={"request": request},
        )

        if serializer.is_valid():
            lesson = serializer.save()

            return Response(
                {
                    "message": "Lesson created successfully",
                    "data": LessonSerializer(
                        lesson,
                        context={"request": request}
                    ).data,
                },
                status=status.HTTP_201_CREATED,
            )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


    def patch(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        if not profile and not user.is_staff:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        lesson_id = request.query_params.get("lesson_id")

        if not lesson_id:
            return Response(
                {"lesson_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            if user.is_staff:
                lesson = Lesson.objects.select_related("module__course").get(id=lesson_id)
            else:
                lesson = Lesson.objects.select_related("module__course").get(
                    Q(module__course__teacher=profile) | Q(module__course__teachers=profile), id=lesson_id
                )
        except Lesson.DoesNotExist:
            return Response(
                {"message": "Lesson not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = LessonCreateSerializer(
            lesson,
            data=request.data,
            partial=True,
            context={"request": request}
        )

        if serializer.is_valid():
            serializer.save()

            return Response(
                {
                    "message": "Lesson updated successfully",
                    "data": LessonSerializer(
                        lesson,
                        context={"request": request}
                    ).data,
                },
                status=status.HTTP_200_OK,
            )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


    def delete(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        if not profile and not user.is_staff:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        lesson_id = request.query_params.get("lesson_id")

        if not lesson_id:
            return Response(
                {"lesson_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            if user.is_staff:
                lesson = Lesson.objects.select_related("module__course").get(id=lesson_id)
            else:
                lesson = Lesson.objects.select_related("module__course").get(
                    Q(module__course__teacher=profile) | Q(module__course__teachers=profile), id=lesson_id
                )
        except Lesson.DoesNotExist:
            return Response(
                {"message": "Lesson not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        lesson.delete()

        return Response(
            {
                "message": "Lesson deleted successfully"
            },
            status=status.HTTP_200_OK
        )


class NextResourceIdView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = getattr(request.user, "teacher_profile", None)

        category = request.query_params.get("category")
        subcategory = request.query_params.get("subcategory")
        course = request.query_params.get("course")

        if not profile:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        # Build base queryset
        queryset = LessonResource.objects.all()
        # Apply optional filters
        if category:
            queryset = queryset.filter(lesson__module__course__subcategory__category_id=category)
        if subcategory:
            queryset = queryset.filter(lesson__module__course__subcategory_id=subcategory)
        if course:
            queryset = queryset.filter(lesson__module__course_id=course)

        next_resource_id = (queryset.aggregate(max_id=Max("id"))["max_id"] or 0) + 1

        return Response(
            {
                "message": "Next resource ID retrieved successfully",
                "next_resource_id": next_resource_id,
            },
            status=status.HTTP_200_OK,
        )


class ModuleVideoLectureView(APIView):
    permission_classes = [IsAuthenticated]

    def _module(self, request, module_id):
        profile = getattr(request.user, "teacher_profile", None)
        filters = {"id": module_id}
        if not request.user.is_staff:
            filters["course__teacher"] = profile
        return get_object_or_404(Module.objects.select_related("course"), **filters)

    def get(self, request):
        module_id = request.query_params.get("module_id")
        if not module_id:
            return Response({"module_id": "This query parameter is required."}, status=400)
        module = self._module(request, module_id)
        lectures = ModuleVideoLecture.objects.filter(module=module)
        return Response({
            "message": "Module video lectures retrieved successfully",
            "data": ModuleVideoLectureSerializer(
                lectures, many=True, context={"request": request}
            ).data,
        })

    def post(self, request):
        module_id = request.query_params.get("module_id") or request.data.get("module")
        if not module_id:
            return Response({"module_id": "This query parameter is required."}, status=400)
        module = self._module(request, module_id)
        payload = request.data.copy()
        payload["module"] = module.id
        serializer = ModuleVideoLectureSerializer(
            data=payload, context={"request": request}
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)
        lecture = serializer.save()
        return Response(
            {
                "message": "Module video lecture created successfully",
                "data": ModuleVideoLectureSerializer(
                    lecture, context={"request": request}
                ).data,
            },
            status=201,
        )

    def patch(self, request):
        lecture = self._get_lecture(request)
        payload = request.data.copy()
        payload.pop("module", None)
        serializer = ModuleVideoLectureSerializer(
            lecture, data=payload, partial=True, context={"request": request}
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)
        lecture = serializer.save()
        return Response({
            "message": "Module video lecture updated successfully",
            "data": ModuleVideoLectureSerializer(lecture, context={"request": request}).data,
        })

    def delete(self, request):
        lecture = self._get_lecture(request)
        lecture.delete()
        return Response({"message": "Module video lecture deleted successfully"})

    def _get_lecture(self, request):
        lecture_id = request.query_params.get("lecture_id")
        if not lecture_id:
            raise ValidationError({"lecture_id": "This query parameter is required."})
        lecture = get_object_or_404(
            ModuleVideoLecture.objects.select_related("module__course"), id=lecture_id
        )
        teacher_profile = getattr(request.user, "teacher_profile", None)
        if not request.user.is_staff and teacher_profile and not (
            lecture.module.course.teacher_id == teacher_profile.id
            or lecture.module.course.teachers.filter(pk=teacher_profile.pk).exists()
        ):
            raise PermissionDenied("You can only manage your own course content.")
        return lecture

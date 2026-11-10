import json
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import PermissionDenied, ValidationError
from django.db.models import Max, Q
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods
from django.http import JsonResponse, QueryDict
from django.utils.text import slugify
from apps.authentication.utils.common import api_response, api_error
from apps.lessons.models import Lesson, Module, ModuleVideoLecture, LessonResource, LessonResourceType
from apps.lessons.serializers import ModuleVideoLectureSerializer, LessonCreateSerializer, LessonSerializer, ModuleSerializer
from apps.lessons.services import ensure_primary_lesson
from apps.courses.models import Course
from apps.teacher_dashboard.models import TeacherProfile
from apps.access_management.common import _paginate
import json
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods
from django.utils.text import slugify
from apps.lessons.models import LessonResource, LessonResourceType
from apps.lessons.services import ensure_primary_lesson


def _copy_request_data(data):
    """Make request data mutable without deep-copying uploaded file handles."""
    if isinstance(data, QueryDict):
        copied = QueryDict("", mutable=True, encoding=data.encoding)
        for key, values in data.lists():
            copied.setlist(key, values)
        return copied
    return dict(data)

# def _serialize_resource(resource):
#     file_url = resource.file.url if resource.file else ""
#     youtube_embed_url = resource.get_youtube_embed_url()
#     content_type = resource.content_type
#     if content_type == LessonResourceType.VIDEO and youtube_embed_url:
#         content_type = "youtube"
#     external_url = resource.external_url or ""
#     if resource.content_type == LessonResourceType.IMAGE:
#         image_url = file_url or external_url
#     elif resource.content_type == LessonResourceType.AUDIO:
#         image_url = ""
#         audio_url = file_url or external_url
#     else:
#         image_url = ""
#         audio_url = ""
#     video_url = file_url or external_url if resource.content_type == LessonResourceType.VIDEO else ""
#     return {
#         "ok": True,
#         "id": resource.id,
#         "lesson_id": resource.lesson_id,
#         "module_id": resource.lesson.module_id,
#         "title": resource.title,
#         "content_type": content_type,
#         "text_content": resource.text_content or "",
#         "file_url": file_url,
#         "image_url": image_url,
#         "audio_url": audio_url,
#         "video_url": video_url,
#         "youtube_url": external_url if resource.get_youtube_embed_url() else "",
#         "youtube_embed_url": youtube_embed_url,
#         "external_url": external_url,
#         "embed_url": resource.embed_url or "",
#         "duration_seconds": resource.duration_seconds,
#         "created_at": resource.created_at.isoformat(),
#     }

# def _parse_api_payload(request):
#     data = {}
#     files = request.FILES
#     if request.content_type and "multipart/form-data" in request.content_type:
#         data = request.POST.dict()
#     elif request.body:
#         try:
#             data = json.loads(request.body.decode("utf-8"))
#         except (ValueError, UnicodeDecodeError):
#             return {}, {}, JsonResponse({"ok": False, "error": "Invalid JSON"}, status=400)
#     return data, files, None

# def _build_resource_slug(title, lesson):
#     base = slugify(title) or "resource"
#     slug = base
#     counter = 1
#     while lesson.resources.exclude(pk=getattr(lesson, "pk", None)).filter(slug=slug).exists():
#         slug = f"{base}-{counter}"
#         counter += 1
#     return slug

# @require_http_methods(["POST"])
# def api_ic_create(request, module_id):
#     module = get_object_or_404(Module, id=module_id)
#     lesson = ensure_primary_lesson(module)
#     data, files, error = _parse_api_payload(request)
#     if error:
#         return error
#     resource = LessonResource(
#         lesson=lesson,
#         title=(data.get("title") or "Untitled").strip() or "Untitled",
#         content_type=data.get("content_type", LessonResourceType.TEXT),
#         order=lesson.resources.count() + 1,
#         is_preview=lesson.is_preview,
#         is_published=True,
#         text_content=data.get("text_content", ""),
#         external_url=data.get("youtube_url") or data.get("external_url") or "",
#         embed_url=data.get("embed_url") or "",
#     )
#     uploaded_file = files.get("image") or files.get("audio") or files.get("video") or files.get("file")
#     if uploaded_file:
#         resource.file = uploaded_file
#     if resource.content_type == LessonResourceType.VIDEO and data.get("video_url"):
#         resource.external_url = data.get("video_url")
#     resource.slug = _build_resource_slug(resource.title, lesson)
#     resource.save()
#     return JsonResponse(_serialize_resource(resource), status=201)

class ModuleListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, course_id=None):
        user = request.user
        profile = getattr(user, "teacher_profile", None)
        course_id = course_id or request.query_params.get("course_id")
        module_id = request.query_params.get("module_id")

        if not profile and not user.is_staff:
            return api_response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if course_id:
            courses = Course.objects.all()
            if not user.is_staff:
                courses = courses.filter(
                    Q(teacher=profile) | Q(teachers=profile)
                ).distinct()
            course = courses.filter(id=course_id).first()
            if course is None:
                return api_response(
                    {"message": "Course not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            modules = course.modules.all()
        else:
            modules = Module.objects.all()
            if not user.is_staff:
                modules = modules.filter(
                    Q(course__teacher=profile) | Q(course__teachers=profile)
                ).distinct()

        if module_id:
            module = modules.filter(id=module_id).first()
            if module is None:
                return api_response(
                    {"message": "Module not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            return api_response(
                {
                    "message": "Module retrieved successfully",
                    "data": ModuleSerializer(module).data,
                },
                status=status.HTTP_200_OK,
            )

        serializer = ModuleSerializer(modules, many=True)
        return api_response(
            {
                "message": "Module list retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )
    def post(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        course_id = request.query_params.get("course_id")

        if not profile and not user.is_staff:
            return api_response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        try:
            if user.is_staff:
                course = Course.objects.get(id=course_id)
            else:
                course = Course.objects.get(Q(teacher=profile) | Q(teachers=profile), id=course_id)
        except Course.DoesNotExist:
            return api_response(
                {"message": "Course not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ModuleSerializer(data=request.data)

        if serializer.is_valid():
            module = serializer.save(course=course)
            return api_response(
                {
                    "message": "Module created successfully",
                    "data": ModuleSerializer(module).data
                },
                status=status.HTTP_201_CREATED
            )

        return api_response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        course_id = request.query_params.get("course_id")
        module_id = request.query_params.get("module_id")

        if not profile and not user.is_staff:
            return api_response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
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
            return api_response(
                {"message": "Module not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ModuleSerializer(module, data=request.data, partial=True)

        if serializer.is_valid():
            serializer.save()
            return api_response(
                {
                    "message": "Module updated successfully",
                    "data": serializer.data
                },
                status=status.HTTP_200_OK
            )

        return api_response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        if not profile and not user.is_staff:
            return api_response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        course_id = request.query_params.get("course_id")
        module_id = request.query_params.get("module_id")

        try:
            if user.is_staff:
                if course_id:
                    module = Module.objects.get(id=module_id, course_id=course_id)
                else:
                    module = Module.objects.get(id=module_id)
            else:
                module = Module.objects.get(id=module_id, course__in=Course.objects.filter(Q(teacher=profile) | Q(teachers=profile), id=course_id))
        except Module.DoesNotExist:
            return api_response(
                {"message": "Module not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        module.delete()

        return api_response(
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
                status=status.HTTP_404_NOT_FOUND,
            )

        lesson_id = request.query_params.get("lesson_id")
        # module_id = request.query_params.get("module_id")
        # course_id = request.query_params.get("course_id")
        # category_id = request.query_params.get("category_id")
        # subcategory_id = request.query_params.get("subcategory_id")

        lessons = Lesson.objects.select_related(
            "module", "module__course"
        ).prefetch_related("resources")
        if not user.is_staff:
            lessons = lessons.filter(
                Q(module__course__teacher=profile)
                | Q(module__course__teachers=profile)
            ).distinct()

        # if course_id:
        #     lessons = lessons.filter(module__course_id=course_id)
        # if category_id:
        #     lessons = lessons.filter(
        #         module__course__subcategory__category_id=category_id
        #     )
        # if subcategory_id:
        #     lessons = lessons.filter(
        #         module__course__subcategory_id=subcategory_id
        #     )
        # if module_id:
        #     lessons = lessons.filter(module_id=module_id)

        if lesson_id:
            lesson = lessons.filter(id=lesson_id).first()
            if lesson is None:
                return api_response(
                    {"message": "Lesson not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            serializer = LessonSerializer(lesson, context={"request": request})
            return api_response(
                {
                    "message": "Lesson retrieved successfully",
                    "data": serializer.data,
                },
                status=status.HTTP_200_OK,
            )

        lessons = lessons.order_by("order", "id")
        page_items, pagination = _paginate(request, lessons, default_limit=20)
        serializer = LessonSerializer(
            page_items,
            many=True,
            context={"request": request},
        )
        return api_response(
            {
                "message": "Lesson list retrieved successfully",
                "data": serializer.data,
                "pagination": pagination,
            },
            status=status.HTTP_200_OK,
        )
    def post(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        if not profile and not user.is_staff:
            return api_response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        module_id = request.query_params.get("module_id")
        if not module_id:
            return api_response(
                {"module_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            module_id = int(module_id)
        except (TypeError, ValueError):
            return api_response(
                {"module_id": "A valid module ID is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        modules = Module.objects.select_related("course")
        if not user.is_staff:
            modules = modules.filter(
                Q(course__teacher=profile) | Q(course__teachers=profile)
            )
        module = modules.filter(id=module_id).first()
        if module is None:
            return api_response(
                {"message": "Module not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Copy request data before adding the module so the original request stays unchanged.
        payload = _copy_request_data(request.data)
        payload["module"] = module.id

        serializer = LessonCreateSerializer(
            data=payload,
            context={"request": request},
        )

        if serializer.is_valid():
            lesson = serializer.save()

            return api_response(
                {
                    "message": "Lesson created successfully",
                    "data": LessonSerializer(
                        lesson,
                        context={"request": request}
                    ).data,
                },
                status=status.HTTP_201_CREATED,
            )

        return api_response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


    def patch(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        if not profile and not user.is_staff:
            return api_response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        lesson_id = request.query_params.get("lesson_id")
        if not lesson_id:
            return api_response(
                {"lesson_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            lesson_id = int(lesson_id)
        except (TypeError, ValueError):
            return api_response(
                {"lesson_id": "A valid lesson ID is required."},
                status=400,
            )

        lessons = Lesson.objects.select_related("module__course")
        if not user.is_staff:
            lessons = lessons.filter(
                Q(module__course__teacher=profile)
                | Q(module__course__teachers=profile)
            ).distinct()
        lesson = lessons.filter(id=lesson_id).first()
        if lesson is None:
            return api_response(
                {"message": "Lesson not found."},
                status=404,
            )

        serializer = LessonCreateSerializer(
            lesson,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        if not serializer.is_valid():
            return api_response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        lesson = serializer.save()
        return api_response(
            {
                "message": "Lesson updated successfully",
                "data": LessonSerializer(
                    lesson, context={"request": request}
                ).data,
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        if not profile and not user.is_staff:
            return api_response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        lesson_id = request.query_params.get("lesson_id")
        if not lesson_id:
            return api_response(
                {"lesson_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            lesson_id = int(lesson_id)
        except (TypeError, ValueError):
            return api_response(
                {"lesson_id": "A valid lesson ID is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        lessons = Lesson.objects.select_related("module__course")
        if not user.is_staff:
            lessons = lessons.filter(
                Q(module__course__teacher=profile)
                | Q(module__course__teachers=profile)
            ).distinct()
        lesson = lessons.filter(id=lesson_id).first()
        if lesson is None:
            return api_response(
                {"message": "Lesson not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        lesson.delete()
        return api_response(
            {"message": "Lesson deleted successfully"},
            status=status.HTTP_200_OK,
        )

class NextResourceIdView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = getattr(request.user, "teacher_profile", None)

        category = request.query_params.get("category")
        subcategory = request.query_params.get("subcategory")
        course = request.query_params.get("course")

        if not profile:
            return api_response(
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

        return api_response(
                message = "Next resource ID retrieved successfully",
                next_resource_id = next_resource_id,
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
        module_video_id = request.query_params.get("module_video_id")
        if not module_video_id:
            return api_response({"module_video_id": "This query parameter is required."}, status=400)

        lecture = get_object_or_404(
            ModuleVideoLecture.objects.select_related("module__course"),
            id=module_video_id,
        )
        self._module(request, lecture.module_id)
        return api_response({
            "message": "Module video lecture retrieved successfully",
            "data": ModuleVideoLectureSerializer(lecture, context={"request": request}).data,
        })

    def post(self, request):
        module_id = request.query_params.get("module_id")
        if not module_id:
            return api_response({"module_id": "This query parameter is required."}, status=400)
        module = self._module(request, module_id)
        payload = _copy_request_data(request.data)
        payload["module"] = module.id
        serializer = ModuleVideoLectureSerializer(
            data=payload, context={"request": request}
        )
        if not serializer.is_valid():
            return api_response(serializer.errors, status=400)
        lecture = serializer.save()
        return api_response(
            {
                "message": "Module video lecture created successfully",
                "data": ModuleVideoLectureSerializer(
                    lecture, context={"request": request}
                ).data,
            },
            status=201,
        )

    def patch(self, request):
        module_id = request.query_params.get("module_id")
        module_video_id = request.query_params.get("module_video_id")
        if not module_id:
            return api_response(
                {"module_id": "This query parameter is required."},
                status=400,
            )
        if not module_video_id:
            return api_response(
                {"module_video_id": "This query parameter is required."},
                status=400,
            )

        module = self._module(request, module_id)
        lecture = self._get_lecture(request, module, module_video_id)
        payload = _copy_request_data(request.data)
        payload.pop("module", None)
        serializer = ModuleVideoLectureSerializer(
            lecture,
            data=payload,
            partial=True,
            context={"request": request},
        )
        if not serializer.is_valid():
            return api_response(serializer.errors, status=400)

        lecture = serializer.save()
        return api_response(
            {
                "message": "Module video lecture updated successfully",
                "data": ModuleVideoLectureSerializer(
                    lecture, context={"request": request}
                ).data,
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request):
        module_id = request.query_params.get("module_id")
        module_video_id = request.query_params.get("module_video_id")
        if not module_id:
            return api_response(
                {"module_id": "This query parameter is required."},
                status=400,
            )
        if not module_video_id:
            return api_response(
                {"module_video_id": "This query parameter is required."},
                status=400,
            )

        module = self._module(request, module_id)
        lecture = self._get_lecture(request, module, module_video_id)
        lecture.delete()
        return api_response(
            {"message": "Module video lecture deleted successfully"},
            status=200,
        )

    def _get_lecture(self, request, module, module_video_id):
        return get_object_or_404(
            ModuleVideoLecture.objects.select_related("module__course"),
            id=module_video_id,
            module=module,
        )




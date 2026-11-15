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

from apps.access_management.common import (
    _paginate,
    get_object_or_404_response,
    save_serializer_or_400,
)
from apps.authentication.utils.common import api_response, api_error
from apps.courses.models import Course
from apps.lessons.models import Lesson, Module, ModuleVideoLecture, LessonResource, LessonResourceType
from apps.lessons.serializers import ModuleVideoLectureSerializer, LessonCreateSerializer, LessonSerializer, ModuleSerializer
from apps.lessons.services import ensure_primary_lesson
from apps.teacher_dashboard.models import TeacherProfile
from apps.teacher_dashboard.utils import _copy_request_data, get_teacher_profile_or_404


class ModuleListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, course_id=None):
        profile, err = get_teacher_profile_or_404(request, use_api_response=True)
        if err:
            return err
        user = request.user
        course_id = course_id or request.query_params.get("course_id")
        module_id = request.query_params.get("module_id")

        if course_id:
            courses = Course.objects.all()
            if not user.is_staff:
                courses = courses.filter(
                    Q(teacher=profile) | Q(teachers=profile)
                ).distinct()
            course, err = get_object_or_404_response(courses, "Course not found.", use_api_response=True, id=course_id)
            if err:
                return err
            modules = course.modules.all()
        else:
            modules = Module.objects.all()
            if not user.is_staff:
                modules = modules.filter(
                    Q(course__teacher=profile) | Q(course__teachers=profile)
                ).distinct()

        if module_id:
            module, err = get_object_or_404_response(modules, "Module not found.", use_api_response=True, id=module_id)
            if err:
                return err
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
        profile, err = get_teacher_profile_or_404(request, use_api_response=True)
        if err:
            return err
        user = request.user
        course_id = request.query_params.get("course_id")

        target_courses = Course.objects.all() if user.is_staff else Course.objects.filter(Q(teacher=profile) | Q(teachers=profile))
        course, err = get_object_or_404_response(target_courses, "Course not found.", use_api_response=True, id=course_id)
        if err:
            return err

        serializer = ModuleSerializer(data=request.data)
        return save_serializer_or_400(
            serializer,
            "Module created successfully",
            read_serializer_cls=ModuleSerializer,
            status_code=status.HTTP_201_CREATED,
            save_kwargs={"course": course},
            use_api_response=True,
        )

    def patch(self, request):
        profile, err = get_teacher_profile_or_404(request, use_api_response=True)
        if err:
            return err
        user = request.user
        course_id = request.query_params.get("course_id")
        module_id = request.query_params.get("module_id")

        mods = Module.objects.all() if user.is_staff else Module.objects.filter(course__in=Course.objects.filter(Q(teacher=profile) | Q(teachers=profile)))
        if course_id:
            mods = mods.filter(course_id=course_id)
        module, err = get_object_or_404_response(mods, "Module not found.", use_api_response=True, id=module_id)
        if err:
            return err

        serializer = ModuleSerializer(module, data=request.data, partial=True)
        return save_serializer_or_400(
            serializer,
            "Module updated successfully",
            status_code=status.HTTP_200_OK,
            use_api_response=True,
        )

    def delete(self, request):
        profile, err = get_teacher_profile_or_404(request, use_api_response=True)
        if err:
            return err
        user = request.user
        course_id = request.query_params.get("course_id")
        module_id = request.query_params.get("module_id")

        mods = Module.objects.all() if user.is_staff else Module.objects.filter(course__in=Course.objects.filter(Q(teacher=profile) | Q(teachers=profile)))
        if course_id:
            mods = mods.filter(course_id=course_id)
        module, err = get_object_or_404_response(mods, "Module not found.", use_api_response=True, id=module_id)
        if err:
            return err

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
        profile, err = get_teacher_profile_or_404(request)
        if err:
            return err
        user = request.user

        lesson_id = request.query_params.get("lesson_id")

        lessons = Lesson.objects.select_related(
            "module", "module__course"
        ).prefetch_related("resources")
        if not user.is_staff:
            lessons = lessons.filter(
                Q(module__course__teacher=profile)
                | Q(module__course__teachers=profile)
            ).distinct()

        if lesson_id:
            lesson, err = get_object_or_404_response(lessons, "Lesson not found.", use_api_response=True, id=lesson_id)
            if err:
                return err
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
        profile, err = get_teacher_profile_or_404(request, use_api_response=True)
        if err:
            return err
        user = request.user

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
        module, err = get_object_or_404_response(modules, "Module not found.", use_api_response=True, id=module_id)
        if err:
            return err

        # Copy request data before adding the module so the original request stays unchanged.
        payload = _copy_request_data(request.data)
        payload["module"] = module.id

        serializer = LessonCreateSerializer(
            data=payload,
            context={"request": request},
        )
        return save_serializer_or_400(
            serializer,
            "Lesson created successfully",
            read_serializer_cls=LessonSerializer,
            status_code=status.HTTP_201_CREATED,
            context={"request": request},
            use_api_response=True,
        )


    def patch(self, request):
        profile, err = get_teacher_profile_or_404(request, use_api_response=True)
        if err:
            return err
        user = request.user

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
        lesson, err = get_object_or_404_response(lessons, "Lesson not found.", use_api_response=True, id=lesson_id)
        if err:
            return err

        serializer = LessonCreateSerializer(
            lesson,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        return save_serializer_or_400(
            serializer,
            "Lesson updated successfully",
            read_serializer_cls=LessonSerializer,
            status_code=status.HTTP_200_OK,
            context={"request": request},
            use_api_response=True,
        )

    def delete(self, request):
        profile, err = get_teacher_profile_or_404(request, use_api_response=True)
        if err:
            return err
        user = request.user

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
        lesson, err = get_object_or_404_response(lessons, "Lesson not found.", use_api_response=True, id=lesson_id)
        if err:
            return err

        lesson.delete()
        return api_response(
            {"message": "Lesson deleted successfully"},
            status=status.HTTP_200_OK,
        )

class NextResourceIdView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile, err = get_teacher_profile_or_404(request, use_api_response=True)
        if err:
            return err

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




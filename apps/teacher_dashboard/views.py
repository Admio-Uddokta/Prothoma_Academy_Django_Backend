from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from apps.content import models
from apps.courses.models import Course
from apps.lessons.models import Lesson, LessonResource, Module, ModuleVideoLecture
from apps.lessons.serializers import ModuleVideoLectureSerializer
from apps.quizzes.models import CourseMCQ, CourseMCQQuestion
from .models import TeacherProfile
from apps.courses.models import Category, Subcategory
from django.db.models import Q, Prefetch
from apps.authentication.serializers import TeacherProfileSerializer
from rest_framework import viewsets, status
from apps.quizzes.models import CourseCQ, CourseCQQuestion, CQAttempt
from .serializers import CourseCQSerializer, CourseCQQuestionSerializer, CQAttemptSerializer
from .serializers import (
    CategoryCreateSerializer,
    CategorySubcategorySerializer,
    CourseSerializer,
    LessonCreateSerializer,
    LessonSerializer,
    ModuleSerializer,
    SubcategorySerializer,
    CourseMCQListSerializer,
    CourseMCQCreateSerializer,
    CourseMCQQuestionCreateSerializer,
)
from django.shortcuts import get_object_or_404
from django.db.models import Max
# -------------------------------- Category Subcategory Views--------------------------------
class CategorySubcategoryListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        teacher_profile = getattr(
            request.user,
            "teacher_profile",
            None
        )

        if request.user.is_staff:
            categories = Category.objects.prefetch_related('subcategories').all()
        else:
            categories = Category.objects.prefetch_related('subcategories').filter(assigned_teachers=teacher_profile)
        serializer = CategorySubcategorySerializer(categories, many=True)

        return Response(
            {
                "message": "Category and subcategory list retrieved successfully",
                "data": serializer.data
            },
            status=status.HTTP_200_OK
        )

class CategoryCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not request.user.is_staff:
            return Response(
                {"message": "Only admins can create categories."},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = CategoryCreateSerializer(data=request.data)
        if serializer.is_valid():
            category = serializer.save()
            return Response(
                {
                    "message": "Category created successfully",
                    "data": CategorySubcategorySerializer(category, context={"request": request}).data
                },
                status=status.HTTP_201_CREATED
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class CategoryUpdateDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, pk):
        return get_object_or_404(Category, pk=pk)

    def patch(self, request, pk):
        if not request.user.is_staff:
            return Response(
                {"message": "Only admins can update categories."},
                status=status.HTTP_403_FORBIDDEN
            )

        category = self.get_object(pk)
        serializer = CategoryCreateSerializer(
            category,
            data=request.data,
            partial=True,
            context={"request": request}
        )

        if serializer.is_valid():
            updated = serializer.save()
            return Response(
                {
                    "message": "Category updated successfully",
                    "data": CategorySubcategorySerializer(updated, context={"request": request}).data
                },
                status=status.HTTP_200_OK
            )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        if not request.user.is_staff:
            return Response(
                {"message": "Only admins can delete categories."},
                status=status.HTTP_403_FORBIDDEN
            )

        category = self.get_object(pk)
        category.delete()
        return Response(
            {"message": "Category deleted successfully"},
            status=status.HTTP_200_OK
        )

class SubcategoryCreateView(APIView):
    permission_classes = [IsAuthenticated]
 
    def post(self, request):
 
        teacher_profile = getattr(
            request.user,
            "teacher_profile",
            None
        )
 
        if not teacher_profile:
            return Response(
                {
                    "message": "Only teachers can create subcategories."
                },
                status=status.HTTP_403_FORBIDDEN
            )
 
        serializer = SubcategorySerializer(
            data=request.data,
            context={"request": request}
        )
 
        if serializer.is_valid():
            subcategory = serializer.save()
 
            return Response(
                {
                    "message": "Subcategory created successfully",
                    "data": SubcategorySerializer(
                        subcategory,
                        context={"request": request}
                    ).data
                },
                status=status.HTTP_201_CREATED
            )
 
        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )
 
class SubcategoryDetailUpdateDeleteView(APIView):
    """
    GET    -> একটি নির্দিষ্ট subcategory এর ডিটেইলস (Edit ফর্ম প্রিফিল করার জন্য)
    PATCH  -> subcategory আপডেট/এডিট করা
    DELETE -> subcategory ডিলিট করা
    """
    permission_classes = [IsAuthenticated]
 
    def get_object(self, pk, request):
        teacher_profile = getattr(
            request.user,
            "teacher_profile",
            None
        )
 
        subcategory = get_object_or_404(Subcategory, pk=pk)
 
        # শুধু নিজের assigned category এর subcategory এডিট/ডিলিট করতে পারবে
        if teacher_profile and not teacher_profile.assigned_categories.filter(
            pk=subcategory.category_id
        ).exists():
            return None
 
        return subcategory
 
    def get(self, request, pk):
        subcategory = self.get_object(pk, request)
 
        if subcategory is None:
            return Response(
                {"message": "You do not have permission to view this subcategory."},
                status=status.HTTP_403_FORBIDDEN
            )
 
        serializer = SubcategorySerializer(
            subcategory,
            context={"request": request}
        )
 
        return Response(
            {
                "message": "Subcategory retrieved successfully",
                "data": serializer.data
            },
            status=status.HTTP_200_OK
        )
 
    def patch(self, request, pk):
        teacher_profile = getattr(
            request.user,
            "teacher_profile",
            None
        )
 
        if not teacher_profile:
            return Response(
                {"message": "Only teachers can update subcategories."},
                status=status.HTTP_403_FORBIDDEN
            )
 
        subcategory = self.get_object(pk, request)
 
        if subcategory is None:
            return Response(
                {"message": "You do not have permission to edit this subcategory."},
                status=status.HTTP_403_FORBIDDEN
            )
 
        serializer = SubcategorySerializer(
            subcategory,
            data=request.data,
            partial=True,
            context={"request": request}
        )
 
        if serializer.is_valid():
            updated = serializer.save()
 
            return Response(
                {
                    "message": "Subcategory updated successfully",
                    "data": SubcategorySerializer(
                        updated,
                        context={"request": request}
                    ).data
                },
                status=status.HTTP_200_OK
            )
 
        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )
 
    def delete(self, request, pk):
        teacher_profile = getattr(
            request.user,
            "teacher_profile",
            None
        )
 
        if not teacher_profile:
            return Response(
                {"message": "Only teachers can delete subcategories."},
                status=status.HTTP_403_FORBIDDEN
            )
 
        subcategory = self.get_object(pk, request)
 
        if subcategory is None:
            return Response(
                {"message": "You do not have permission to delete this subcategory."},
                status=status.HTTP_403_FORBIDDEN
            )
 
        name = subcategory.name
        subcategory.delete()
 
        return Response(
            {
                "message": f'"{name}" deleted successfully'
            },
            status=status.HTTP_200_OK
        )



# -------------------------------- Course Views--------------------------------
class CourseListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)
        show_all = request.query_params.get("show_all") == "true"

        if show_all and user.is_staff:
            courses = Course.objects.all()
        elif profile:
            course_id = request.query_params.get("course_id", None)
            courses = profile.teacher_courses.filter(id=course_id) if course_id else profile.teacher_courses.all()
        else:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )
            
        serializer = CourseSerializer(courses, context={"request": request}, many=True)

        return Response(
            {
                "message": "Course list retrieved successfully",
                "data": serializer.data
            },
            status=status.HTTP_200_OK
        )
    
    def post(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        if not profile:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        course_id = request.query_params.get("course_id", None)

        if course_id:
            try:
                course = profile.teacher_courses.get(id=course_id)
            except Course.DoesNotExist:
                return Response(
                    {"message": "Course not found."},
                    status=status.HTTP_404_NOT_FOUND
                )

        serializer = CourseSerializer(data=request.data, context={"request": request})

        if serializer.is_valid():
            course = serializer.save()
            data = CourseSerializer(course, context={"request": request}).data
            if course.subcategory_id:
                data["subcategory"] = course.subcategory.slug
                data["category"] = course.subcategory.category.name if course.subcategory.category_id else None
            return Response(
                {
                    "message": "Course created successfully",
                    "data": data
                },
                status=status.HTTP_201_CREATED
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

        course_id = request.query_params.get("course_id", None)

        if not course_id:
            return Response(
                {"message": "Course ID is required for updating."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if user.is_staff:
            course = Course.objects.filter(id=course_id).first()
        else:
            course = profile.teacher_courses.filter(id=course_id).first()

        if course is None:
            return Response(
                {"message": "Course not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = CourseSerializer(course, data=request.data, partial=True, context={"request": request})

        if serializer.is_valid():
            serializer.save()
            return Response(
                {
                    "message": "Course updated successfully",
                    "data": serializer.data
                },
                status=status.HTTP_200_OK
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

        course_id = request.query_params.get("course_id")
        if not course_id:
            return Response(
                {"message": "Course ID is required for deleting."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if user.is_staff:
            course = Course.objects.filter(id=course_id).first()
        else:
            course = profile.teacher_courses.filter(id=course_id).first()

        if course is None:
            return Response(
                {"message": "Course not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        course_name = course.name
        course.delete()

        return Response(
            {"message": f'"{course_name}" deleted successfully'},
            status=status.HTTP_200_OK
        )



# -------------------------------- Module Views--------------------------------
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
                modules = Module.objects.filter(course__in=profile.teacher_courses.all())
            else:
                try:
                    course = profile.teacher_courses.get(id=course_id)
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
                course = profile.teacher_courses.get(id=course_id)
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
                module = Module.objects.get(id=module_id, course__in=profile.teacher_courses.filter(id=course_id))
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
                module = Module.objects.get(id=module_id, course__in=profile.teacher_courses.filter(id=course_id))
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
    

# ------------------------------- Lesson Views -------------------------------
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
                        id=module_id,
                        course__teacher=profile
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
                        id=lesson_id,
                        module__course__teacher=profile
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
            lessons = Lesson.objects.filter(module__course__teacher=profile)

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
                    id=lesson_id,
                    module__course__teacher=profile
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
                    id=lesson_id,
                    module__course__teacher=profile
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
    

# ------------------------------- Next Resource ID View -------------------------------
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
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"lecture_id": "This query parameter is required."})
        lecture = get_object_or_404(
            ModuleVideoLecture.objects.select_related("module__course"), id=lecture_id
        )
        if not request.user.is_staff and lecture.module.course.teacher_id != getattr(
            getattr(request.user, "teacher_profile", None), "id", None
        ):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You can only manage your own course content.")
        return lecture


# ------------------------------- MCQ Views -------------------------------
class QuizListView(APIView):
    """
    Single view backing mcq-list / mcq-detail / create-mcq / update-mcq / delete-mcq.

    GET    -> list (optionally filtered by course_id/module_id/lesson_id), or a single
              mcq when quiz_id is given
    POST   -> create a mcq (module_id/lesson_id may come from query params or the body)
    PATCH  -> quiz_id query param required, partial update
    DELETE -> quiz_id query param required
    """

    permission_classes = [IsAuthenticated]

    def _base_queryset(self, profile, user=None):
        if user and user.is_staff:
            return (
                CourseMCQ.objects.all()
                .select_related(
                    "lesson", "lesson__module", "lesson__module__course",
                    "module", "module__course",
                )
                .prefetch_related(
                    Prefetch("questions", queryset=CourseMCQQuestion.objects.order_by("order", "id"))
                )
                .distinct()
            )
        return (
            CourseMCQ.objects.filter(
                Q(lesson__module__course__teacher=profile)
                | Q(module__course__teacher=profile)
            )
            .select_related(
                "lesson", "lesson__module", "lesson__module__course",
                "module", "module__course",
            )
            .prefetch_related(
                Prefetch("questions", queryset=CourseMCQQuestion.objects.order_by("order", "id"))
            )
            .distinct()
        )

    def get(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)
        if not profile and not user.is_staff:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        course_id = request.query_params.get("course_id")
        module_id = request.query_params.get("module_id")
        lesson_id = request.query_params.get("lesson_id")
        quiz_id = request.query_params.get("quiz_id")

        queryset = self._base_queryset(profile, user=user)

        if quiz_id:
            try:
                mcq = queryset.get(id=quiz_id)
            except CourseMCQ.DoesNotExist:
                return Response(
                    {"message": "MCQ not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            serializer = CourseMCQListSerializer(mcq, context={"request": request})
            return Response(
                {"message": "MCQ retrieved successfully", "data": serializer.data},
                status=status.HTTP_200_OK,
            )

        if course_id:
            queryset = queryset.filter(
                Q(lesson__module__course_id=course_id) | Q(module__course_id=course_id)
            )
        if module_id:
            queryset = queryset.filter(
                Q(lesson__module_id=module_id) | Q(module_id=module_id)
            )
        if lesson_id:
            queryset = queryset.filter(lesson_id=lesson_id)

        serializer = CourseMCQListSerializer(
            queryset.order_by("order", "-created_at"), many=True, context={"request": request}
        )

        return Response(
            {"message": "MCQ list retrieved successfully", "data": serializer.data},
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)
        if not profile and not user.is_staff:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        payload = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)

        # Allow module_id/lesson_id to be supplied as query params too,
        # mirroring the lesson-creation flow (?module_id=...).
        module_id = request.query_params.get("module_id")
        lesson_id = request.query_params.get("lesson_id")
        if module_id and not payload.get("module"):
            payload["module"] = module_id
        if lesson_id and not payload.get("lesson"):
            payload["lesson"] = lesson_id

        serializer = CourseMCQCreateSerializer(data=payload, context={"request": request})

        if serializer.is_valid():
            mcq = serializer.save()
            return Response(
                {
                    "message": "MCQ created successfully",
                    "data": CourseMCQListSerializer(mcq, context={"request": request}).data,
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
                status=status.HTTP_404_NOT_FOUND,
            )

        quiz_id = request.query_params.get("quiz_id")
        if not quiz_id:
            return Response(
                {"quiz_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            mcq = self._base_queryset(profile, user=user).get(id=quiz_id)
        except CourseMCQ.DoesNotExist:
            return Response(
                {"message": "MCQ not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = CourseMCQCreateSerializer(
            mcq, data=request.data, partial=True, context={"request": request}
        )

        if serializer.is_valid():
            updated = serializer.save()
            return Response(
                {
                    "message": "MCQ updated successfully",
                    "data": CourseMCQListSerializer(updated, context={"request": request}).data,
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
                status=status.HTTP_404_NOT_FOUND,
            )

        quiz_id = request.query_params.get("quiz_id")
        if not quiz_id:
            return Response(
                {"quiz_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            mcq = self._base_queryset(profile, user=user).get(id=quiz_id)
        except CourseMCQ.DoesNotExist:
            return Response(
                {"message": "MCQ not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        title = mcq.title
        mcq.delete()

        return Response(
            {"message": f'"{title}" deleted successfully'},
            status=status.HTTP_200_OK,
        )



class CourseCQViewSet(viewsets.ModelViewSet):
    serializer_class = CourseCQSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_staff:
            queryset = CourseCQ.objects.all().prefetch_related('questions').distinct()
        else:
            queryset = CourseCQ.objects.filter(
                Q(module__course__teacher__user=user) | 
                Q(lesson__module__course__teacher__user=user) |
                (
                    (Q(module__course__enrollments__user=user) | Q(lesson__module__course__enrollments__user=user)) &
                    Q(is_active=True)
                )
            ).prefetch_related('questions').distinct()

        course = self.request.query_params.get('course') or self.request.query_params.get('course_id')
        course_slug = self.request.query_params.get('course_slug')
        module = self.request.query_params.get('module') or self.request.query_params.get('module_id')
        lesson = self.request.query_params.get('lesson') or self.request.query_params.get('lesson_id')

        if course:
            queryset = queryset.filter(
                Q(module__course_id=course) | Q(lesson__module__course_id=course)
            )
        if course_slug:
            queryset = queryset.filter(
                Q(module__course__slug=course_slug) | Q(lesson__module__course__slug=course_slug)
            )
        if module:
            queryset = queryset.filter(
                Q(module_id=module) | Q(lesson__module_id=module)
            )
        if lesson:
            queryset = queryset.filter(lesson_id=lesson)

        return queryset

class CourseCQQuestionViewSet(viewsets.ModelViewSet):
    serializer_class = CourseCQQuestionSerializer
    permission_classes = [IsAuthenticated]
    
    def get_queryset(self):
        user = self.request.user
        if user.is_staff:
            return CourseCQQuestion.objects.all().distinct()
        return CourseCQQuestion.objects.filter(
            Q(cq__module__course__teacher__user=user) | Q(cq__lesson__module__course__teacher__user=user)
        ).distinct()

    def perform_create(self, serializer):
        cq_id = self.request.data.get('cq')
        serializer.save(cq_id=cq_id)

class TeacherCQAttemptViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = CQAttemptSerializer
    permission_classes = [IsAuthenticated]
    
    def get_queryset(self):
        user = self.request.user
        if user.is_staff:
            return CQAttempt.objects.all().prefetch_related('answers', 'attachments').distinct()
        return CQAttempt.objects.filter(
            Q(cq__module__course__teacher__user=user) | Q(cq__lesson__module__course__teacher__user=user)
        ).prefetch_related('answers', 'attachments').distinct()

class GradeCQAttemptView(APIView):
    permission_classes = [IsAuthenticated]
    
    def patch(self, request, pk):
        if request.user.is_staff:
            try:
                attempt = CQAttempt.objects.get(pk=pk)
            except CQAttempt.DoesNotExist:
                return Response({'error': 'Not found'}, status=status.HTTP_404_NOT_FOUND)
        else:
            try:
                attempt = CQAttempt.objects.get(
                    pk=pk,
                    cq__module__course__teacher__user=request.user
                )
            except CQAttempt.DoesNotExist:
                try:
                    attempt = CQAttempt.objects.get(
                        pk=pk,
                        cq__lesson__module__course__teacher__user=request.user
                    )
                except CQAttempt.DoesNotExist:
                    return Response({'error': 'Not found'}, status=status.HTTP_404_NOT_FOUND)
                
        if attempt.is_retake:
            return Response(
                {'error': 'Retake submissions cannot be graded. The first exam score is retained.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        score = request.data.get('score')
        feedback = request.data.get('feedback', '')
        
        if score is not None:
            attempt.score = score
            attempt.feedback = feedback
            attempt.status = CQAttempt.StatusChoices.GRADED
            attempt.save()
            return Response(CQAttemptSerializer(attempt).data)
        return Response({'error': 'Score is required'}, status=status.HTTP_400_BAD_REQUEST)


from django.db.models import Count, Prefetch, Q
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_management.common import filter_by_int_id
from apps.courses.models import Bundle, Category, Course, Subcategory
from apps.courses.serializers import (
    CategorySerializer,
    CourseListSerializer,
    StudentBundleSerializer,
    build_public_modules_data,
    serialize_public_teacher,
)
from apps.courses.services import (
    get_module_access,
    get_owned_course_ids,
    has_course_access,
)
from apps.lessons.models import Lesson, Module, ModuleVideoLecture
from apps.mcqs.models import CourseCQ, CourseMCQ, CQAttempt, MCQAttempt
from apps.payments.models import (
    CourseEnrollment,
    EnrollmentStatus,
    PaymentSubmission,
    PaymentSubmissionStatus,
)
from apps.student_dashboard.models import (
    CourseProgress,
    LessonProgress,
    ModuleVideoProgress,
    ProgressStatus,
)

class StudentCategorySubCategoryListView(APIView):
    def get(self, request):
        categories = (
            Category.objects.all()
            .prefetch_related("subcategories")
            .order_by("name")
        )
        return Response(
            {"message": "Categories retrieved successfully", "data": CategorySerializer(categories, many=True).data},
            status=status.HTTP_200_OK,
        )


class StudentCourseListView(APIView):
    def get(self, request):
        courses = (
            Course.objects.filter(is_published=True)
            .select_related("subcategory__category")
            .prefetch_related("modules", "highlights")
            .order_by("name")
        )
        p = request.query_params
        courses = filter_by_int_id(courses, p, ("id", "course_id"), "id")
        courses = filter_by_int_id(courses, p, "category_id", "subcategory__category_id")
        courses = filter_by_int_id(courses, p, "subcategory_id", "subcategory_id")

        search = (request.query_params.get("search") or request.query_params.get("q") or "").strip()
        if search:
            search_q = Q(name__icontains=search) | Q(description__icontains=search)
            if search.isdigit():
                search_q |= Q(id=int(search))
            courses = courses.filter(search_q)

        enrolled_ids = get_owned_course_ids(request.user)
        courses_data = CourseListSerializer(
            courses,
            many=True,
            context={"request": request, "enrolled_ids": enrolled_ids},
        ).data

        bundles = (
            Bundle.objects.filter(is_published=True)
            .select_related("category", "subcategory")
            .prefetch_related("courses__subcategory__category")
            .annotate(
                total_courses_count=Count("courses", distinct=True),
                total_module_count=Count("courses__modules", distinct=True),
                total_lesson_count=Count("courses__modules__lessons", distinct=True),
                total_cq_count=Count("courses__modules__cqs", distinct=True),
                total_mcq_count=Count("courses__modules__course_mcqs", distinct=True),
            )
            .order_by("-created_at")
        )
        bundles_data = StudentBundleSerializer(
            bundles,
            many=True,
            context={"request": request},
        ).data

        return Response(
            {
                "message": "Courses retrieved successfully",
                "data": {
                    "courses": courses_data,
                    "bundles": bundles_data,
                },
            },
            status=status.HTTP_200_OK,
        )

# unauthorized users course detail view
class UnauthorizedStudentCourseDetailView(APIView):
    """Public landing-page data for a course OR a bundle (slug-based routing with ?type= support)."""

    def _get_module_prefetch(self):
        active_cqs = CourseCQ.objects.filter(is_published=True).order_by("order", "-id")
        active_mcqs = CourseMCQ.objects.filter(is_published=True).order_by("order", "-id")
        published_lessons = Lesson.objects.filter(is_published=True).order_by("order", "created_at")
        published_videos = ModuleVideoLecture.objects.filter(is_published=True).order_by("order", "created_at")

        return Prefetch(
            "modules",
            queryset=Module.objects.filter(is_published=True)
            .order_by("order", "id")
            .prefetch_related(
                Prefetch(
                    "lessons",
                    queryset=published_lessons.prefetch_related(
                        Prefetch("mcqs", queryset=active_mcqs),
                    ),
                ),
                Prefetch("video_lectures", queryset=published_videos),
                Prefetch("cqs", queryset=active_cqs),
                Prefetch("course_mcqs", queryset=active_mcqs),
            ),
        )

    def _query_course(self, course_slug, module_prefetch):
        return (
            Course.objects.filter(slug=course_slug, is_published=True)
            .select_related("subcategory__category", "teacher__user")
            .prefetch_related("highlights", "teachers__user", module_prefetch)
            .first()
        )

    def _query_bundle(self, course_slug, module_prefetch):
        return (
            Bundle.objects.filter(slug=course_slug, is_published=True)
            .select_related("category", "subcategory")
            .prefetch_related(
                Prefetch(
                    "courses",
                    queryset=Course.objects.filter(is_published=True)
                    .select_related("subcategory__category", "teacher__user")
                    .prefetch_related("highlights", module_prefetch)
                    .order_by("bundle_courses__order", "id"),
                )
            )
            .first()
        )

    def _build_course_detail_response(self, request, course):
        teacher_profiles = []
        if course.teacher_id:
            teacher_profiles.append(course.teacher)
        for profile in course.teachers.all():
            if all(existing.pk != profile.pk for existing in teacher_profiles):
                teacher_profiles.append(profile)
        public_teachers = [
            serialize_public_teacher(profile, request)
            for profile in teacher_profiles
            if profile.is_published
        ]

        modules_data = build_public_modules_data(course)
        course_data = CourseListSerializer(
            course,
            context={"request": request, "enrolled_ids": get_owned_course_ids(request.user)},
        ).data
        totals = {
            key: sum(m["stats"][key] for m in modules_data)
            for key in ("lesson_count", "video_count", "cq_count", "mcq_count")
        }
        return Response(
            {
                "message": "Public course detail retrieved successfully",
                "data": {
                    "type": "course",
                    "course": course_data,
                    "teachers": public_teachers,
                    "has_access": has_course_access(request.user, course),
                    "free_module": next(
                        (m for m in modules_data if m["is_free_preview"]), None
                    ),
                    "curriculum": {
                        "module_count": len(modules_data),
                        "stats": totals,
                        "modules": modules_data,
                    },
                },
            },
            status=status.HTTP_200_OK,
        )

    def _build_bundle_detail_response(self, request, bundle):
        enrolled_ids = get_owned_course_ids(request.user)
        bundle_courses = list(bundle.courses.all())

        cover_image_url = (
            request.build_absolute_uri(bundle.cover_image.url) if bundle.cover_image else (bundle.cover_image_url or None)
        )

        courses_data = CourseListSerializer(
            bundle_courses,
            many=True,
            context={"request": request, "enrolled_ids": enrolled_ids},
        ).data

        seen_teacher_ids = set()
        teachers_data = []
        for c in bundle_courses:
            if c.teacher_id and c.teacher_id not in seen_teacher_ids:
                seen_teacher_ids.add(c.teacher_id)
                teachers_data.append(serialize_public_teacher(c.teacher, request))

        curriculum = []
        free_module = None
        for c in bundle_courses:
            mods = build_public_modules_data(c)
            course_totals = {
                key: sum(m["stats"][key] for m in mods)
                for key in ("lesson_count", "video_count", "cq_count", "mcq_count")
            }
            curriculum.append(
                {
                    "course_id": c.id,
                    "course_name": c.name,
                    "course_slug": c.slug,
                    "stats": course_totals,
                    "module_count": len(mods),
                    "modules": mods,
                }
            )
            if free_module is None:
                free_module = next((m for m in mods if m["is_free_preview"]), None)

        return Response(
            {
                "message": "Public bundle detail retrieved successfully",
                "data": {
                    "type": "bundle",
                    "bundle": {
                        "id": bundle.id,
                        "name": bundle.name,
                        "slug": bundle.slug,
                        "description": bundle.description,
                        "cover_image_url": cover_image_url,
                        "price": bundle.discounted_price,
                        "original_price": bundle.regular_price,
                        "regular_price": bundle.regular_price,
                        "discounted_price": bundle.discounted_price,
                        "category": {"id": bundle.category_id, "name": bundle.category.name} if bundle.category_id else None,
                        "subcategory": {"id": bundle.subcategory_id, "name": bundle.subcategory.name} if bundle.subcategory_id else None,
                        "total_courses_count": len(bundle_courses),
                    },
                    "has_access": bool(bundle_courses) and all(
                        has_course_access(request.user, course) for course in bundle_courses
                    ),
                    "free_module": free_module,
                    "courses": courses_data,
                    "teachers": teachers_data,
                    "curriculum": curriculum,
                },
            },
            status=status.HTTP_200_OK,
        )

    def get(self, request, course_slug):
        target_type = request.query_params.get("type", "").strip().lower()
        module_prefetch = self._get_module_prefetch()

        # ── 1. If explicit ?type=course ──────────────────────────────────────
        if target_type == "course":
            course = self._query_course(course_slug, module_prefetch)
            if not course:
                return Response(
                    {"message": "Course not found."}, status=status.HTTP_404_NOT_FOUND
                )
            return self._build_course_detail_response(request, course)

        # ── 2. If explicit ?type=bundle ──────────────────────────────────────
        if target_type == "bundle":
            bundle = self._query_bundle(course_slug, module_prefetch)
            if not bundle:
                return Response(
                    {"message": "Bundle not found."}, status=status.HTTP_404_NOT_FOUND
                )
            return self._build_bundle_detail_response(request, bundle)

        # ── 3. Fallback: try COURSE first, then BUNDLE ────────────────────────
        course = self._query_course(course_slug, module_prefetch)
        if course:
            return self._build_course_detail_response(request, course)

        bundle = self._query_bundle(course_slug, module_prefetch)
        if bundle:
            return self._build_bundle_detail_response(request, bundle)

        return Response(
            {"message": "Course or bundle not found."}, status=status.HTTP_404_NOT_FOUND
        )


class StudentCourseDetailView(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request, course_slug):
        active_cqs = CourseCQ.objects.filter(is_published=True).order_by("order", "-created_at")
        active_mcqs = CourseMCQ.objects.filter(is_published=True).order_by("order", "-created_at")
        published_lessons = Lesson.objects.filter(is_published=True).order_by(
            "order", "created_at"
        )
        published_videos = ModuleVideoLecture.objects.filter(is_published=True).order_by(
            "order", "created_at"
        )

        course = (
            Course.objects.filter(slug=course_slug, is_published=True)
            .prefetch_related(
                Prefetch(
                    "modules",
                    queryset=Module.objects.filter(is_published=True)
                    .order_by("order", "id")
                    .prefetch_related(
                        Prefetch(
                            "lessons",
                            queryset=published_lessons.prefetch_related(
                                Prefetch("mcqs", queryset=active_mcqs),
                            ),
                        ),
                        Prefetch("video_lectures", queryset=published_videos),
                        Prefetch("cqs", queryset=active_cqs),
                        Prefetch("course_mcqs", queryset=active_mcqs),
                    ),
                )
            )
            .first()
        )
        if not course:
            return Response(
                {"message": "Course not found."}, status=status.HTTP_404_NOT_FOUND
            )

        has_access = has_course_access(request.user, course)

        progress = None
        if request.user.is_authenticated:
            progress = CourseProgress.objects.filter(
                user=request.user, course=course
            ).first()

        completed_lessons = set()
        completed_videos = set()
        completed_cqs = set()
        completed_mcqs = set()
        if request.user.is_authenticated:
            completed_lessons = set(LessonProgress.objects.filter(
                user=request.user, lesson__module__course=course,
                status=ProgressStatus.COMPLETED,
            ).values_list("lesson_id", flat=True))
            completed_videos = set(ModuleVideoProgress.objects.filter(
                user=request.user, video_lecture__module__course=course,
                status=ProgressStatus.COMPLETED,
            ).values_list("video_lecture_id", flat=True))
            completed_cqs = set(CQAttempt.objects.filter(
                user=request.user, cq__in=CourseCQ.objects.filter(
                    module__course=course, is_published=True,
                ),
            ).values_list("cq_id", flat=True))
            completed_mcqs = set(MCQAttempt.objects.filter(
                user=request.user, mcq__in=CourseMCQ.objects.filter(
                    is_published=True,
                ).filter(Q(module__course=course) | Q(lesson__module__course=course)),
            ).values_list("mcq_id", flat=True))

        modules_data = []
        only_video_modules = []
        only_cq_modules = []
        only_mcq_modules = []
        course_lesson_count = 0
        course_video_count = 0
        course_cq_count = 0
        course_mcq_count = 0
        for module in course.modules.all():
            module_access = get_module_access(request.user, module)
            lessons = list(module.lessons.all())
            videos = list(module.video_lectures.all())
            cqs_by_id = {cq.id: cq for cq in module.cqs.all()}
            mcqs_by_id = {mcq.id: mcq for mcq in module.course_mcqs.all()}
            for lesson in lessons:
                mcqs_by_id.update({mcq.id: mcq for mcq in lesson.mcqs.all()})
            cqs = sorted(cqs_by_id.values(), key=lambda cq: (cq.order, -cq.id))
            mcqs = sorted(mcqs_by_id.values(), key=lambda mcq: (mcq.order, -mcq.id))

            items = []
            for lesson in lessons:
                items.append(
                    {
                        "type": "lesson",
                        "lesson_id": lesson.id,
                        "title": lesson.title,
                        "slug": lesson.slug,
                        "is_preview": lesson.is_preview,
                        "is_accessible": module_access["is_accessible"],
                        "is_complete": lesson.id in completed_lessons,
                    }
                )

            for video in videos:
                items.append(
                    {
                        "type": "video",
                        "video_id": video.id,
                        "title": video.title,
                        "slug": video.slug,
                        "duration_seconds": video.duration_seconds,
                        "is_preview": video.is_preview,
                        "is_accessible": module_access["is_accessible"],
                        "is_complete": video.id in completed_videos,
                    }
                )

            for cq in cqs:
                items.append(
                    {
                        "type": "cq_exam" if cq.is_duration_enabled else "cq_practice",
                        "cq_id": cq.id,
                        "title": cq.title,
                        "duration_minutes": cq.duration_minutes,
                        "is_duration_enabled": cq.is_duration_enabled,
                        "is_accessible": module_access["is_accessible"],
                        "is_complete": cq.id in completed_cqs,
                    }
                )

            for mcq in mcqs:
                items.append(
                    {
                        "type": "mcq_exam" if mcq.is_duration_enabled else "mcq_practice",
                        "mcq_id": mcq.id,
                        "title": mcq.title,
                        "duration_minutes": mcq.duration_minutes,
                        "is_duration_enabled": mcq.is_duration_enabled,
                        "is_accessible": module_access["is_accessible"],
                        "is_complete": mcq.id in completed_mcqs,
                    }
                )

            lesson_count = len(lessons)
            video_count = len(videos)
            cq_count = len(cqs)
            mcq_count = len(mcqs)

            # Build module base info shared across filtered views
            module_base = {
                "id": module.id,
                "title": module.title,
                "slug": module.slug,
                "order": module.order,
                "is_accessible": module_access["is_accessible"],
            }

            # only_video: module with video items only
            if videos:
                video_items = [
                    {
                        "type": "video",
                        "video_id": video.id,
                        "title": video.title,
                        "slug": video.slug,
                        "duration_seconds": video.duration_seconds,
                        "is_preview": video.is_preview,
                        "is_accessible": module_access["is_accessible"],
                        "is_complete": video.id in completed_videos,
                    }
                    for video in videos
                ]
                only_video_modules.append({
                    **module_base,
                    "lesson_count": 0,
                    "video_count": video_count,
                    "cq_count": 0,
                    "mcq_count": 0,
                    "items": video_items,
                })

            # only_cq: module with cq items only
            if cqs:
                cq_items = [
                    {
                        "type": "cq_exam" if cq.is_duration_enabled else "cq_practice",
                        "cq_id": cq.id,
                        "title": cq.title,
                        "duration_minutes": cq.duration_minutes,
                        "is_duration_enabled": cq.is_duration_enabled,
                        "is_accessible": module_access["is_accessible"],
                        "is_complete": cq.id in completed_cqs,
                    }
                    for cq in cqs
                ]
                only_cq_modules.append({
                    **module_base,
                    "lesson_count": 0,
                    "video_count": 0,
                    "cq_count": cq_count,
                    "mcq_count": 0,
                    "items": cq_items,
                })

            # only_mcq: module with mcq items only
            if mcqs:
                mcq_items = [
                    {
                        "type": "mcq_exam" if mcq.is_duration_enabled else "mcq_practice",
                        "mcq_id": mcq.id,
                        "title": mcq.title,
                        "duration_minutes": mcq.duration_minutes,
                        "is_duration_enabled": mcq.is_duration_enabled,
                        "is_accessible": module_access["is_accessible"],
                        "is_complete": mcq.id in completed_mcqs,
                    }
                    for mcq in mcqs
                ]
                only_mcq_modules.append({
                    **module_base,
                    "lesson_count": 0,
                    "video_count": 0,
                    "cq_count": 0,
                    "mcq_count": mcq_count,
                    "items": mcq_items,
                })
            course_lesson_count += lesson_count
            course_video_count += video_count
            course_cq_count += cq_count
            course_mcq_count += mcq_count

            modules_data.append(
                {
                    "id": module.id,
                    "title": module.title,
                    "slug": module.slug,
                    "order": module.order,
                    "lesson_count": lesson_count,
                    "video_count": video_count,
                    "cq_count": cq_count,
                    "mcq_count": mcq_count,
                    "is_accessible": module_access["is_accessible"],
                    "items": items,
                }
            )

        return Response(
            {
                "message": "Course detail retrieved successfully",
                "data": {
                    "course": {
                        "id": course.id,
                        "name": course.name,
                        "slug": course.slug,
                        "progress_percent": progress.progress_percent if progress else 0,
                        "stats": {
                            "lesson_count": course_lesson_count,
                            "video_count": course_video_count,
                            "cq_count": course_cq_count,
                            "mcq_count": course_mcq_count,
                        },
                    },
                    "has_access": has_access,
                    "modules": modules_data,
                    "only_video": only_video_modules,
                    "only_cq": only_cq_modules,
                    "only_mcq": only_mcq_modules,
                },
            },
            status=status.HTTP_200_OK,
        )


class StudentMyCoursesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        # Auto-sync: if any pending enrollment has its latest payment submission rejected, revoke it
        pending_records = list(
            CourseEnrollment.objects.filter(user=request.user, status=EnrollmentStatus.PENDING).select_related("course")
        )
        for pe in pending_records:
            latest_sub = (
                PaymentSubmission.objects.filter(
                    Q(user=request.user) & (Q(course=pe.course) | Q(bundle__courses=pe.course))
                )
                .order_by("-submitted_at")
                .first()
            )
            if latest_sub:
                if latest_sub.status == PaymentSubmissionStatus.REJECTED:
                    pe.status = EnrollmentStatus.REVOKED
                    pe.save(update_fields=["status", "updated_at"])
                elif latest_sub.status == PaymentSubmissionStatus.APPROVED:
                    pe.status = EnrollmentStatus.ACTIVE
                    pe.save(update_fields=["status", "updated_at"])

        enrollments = CourseEnrollment.objects.filter(
            user=request.user,
            status__in=[EnrollmentStatus.ACTIVE, EnrollmentStatus.PENDING],
        ).select_related("course")

        

        enrollment_status_map = {
            enrollment.course_id: enrollment.status for enrollment in enrollments
        }
        
        progress_map = {
            progress.course_id: progress.progress_percent
            for progress in CourseProgress.objects.filter(user=request.user)
        }

        courses = CourseListSerializer(
            [e.course for e in enrollments],
            many=True,
            context={
                "request": request,
                "enrolled_ids": set(enrollment_status_map),
            },
        ).data

        data = []
        for course in courses:
            data.append(
                {
                    "course": course,
                    "status": enrollment_status_map[course["id"]],
                    "progress_percent": progress_map.get(course["id"], 0),
                }
            )

        return Response(
            {"message": "My courses retrieved successfully", "data": data},
            status=status.HTTP_200_OK,
        )


class StudentPurchaseInfoView(APIView):
    permission_classes = [IsAuthenticated]

    def _course_purchase_info(self, request, course):
        return Response(
            {
                "message": "Purchase info retrieved successfully",
                "data": {
                    "type": "course",
                    "course": CourseListSerializer(
                        course,
                        context={
                            "request": request,
                            "enrolled_ids": get_owned_course_ids(request.user),
                        },
                    ).data,
                    "has_access": has_course_access(request.user, course),
                },
            },
            status=status.HTTP_200_OK,
        )

    def _bundle_purchase_info(self, request, bundle):
        bundle_courses = list(bundle.courses.filter(is_published=True))
        cover_image_url = (
            request.build_absolute_uri(bundle.cover_image.url) if bundle.cover_image else (bundle.cover_image_url or None)
        )
        enrolled_ids = get_owned_course_ids(request.user)
        bundle_data = {
            "id": bundle.id,
            "name": bundle.name,
            "slug": bundle.slug,
            "description": bundle.description,
            "cover_image_url": cover_image_url,
            "price": bundle.discounted_price if bundle.discounted_price is not None else bundle.regular_price,
            "original_price": bundle.regular_price,
            "regular_price": bundle.regular_price,
            "discounted_price": bundle.discounted_price,
            "category": {"id": bundle.category_id, "name": bundle.category.name} if bundle.category_id else None,
            "subcategory": {"id": bundle.subcategory_id, "name": bundle.subcategory.name} if bundle.subcategory_id else None,
            "total_courses_count": len(bundle_courses),
            "courses": CourseListSerializer(
                bundle_courses,
                many=True,
                context={
                    "request": request,
                    "enrolled_ids": enrolled_ids,
                },
            ).data,
        }
        has_access = bool(bundle_courses) and all(
            has_course_access(request.user, c) for c in bundle_courses
        )
        return Response(
            {
                "message": "Purchase info retrieved successfully",
                "data": {
                    "type": "bundle",
                    "bundle": bundle_data,
                    "has_access": has_access,
                },
            },
            status=status.HTTP_200_OK,
        )

    def get(self, request, course_slug):
        target_type = request.query_params.get("type", "").strip().lower()

        if target_type == "course":
            course = Course.objects.filter(slug=course_slug, is_published=True).first()
            if not course:
                return Response(
                    {"message": "Course not found."}, status=status.HTTP_404_NOT_FOUND
                )
            return self._course_purchase_info(request, course)

        if target_type == "bundle":
            bundle = (
                Bundle.objects.filter(slug=course_slug, is_published=True)
                .select_related("category", "subcategory")
                .prefetch_related("courses")
                .first()
            )
            if not bundle:
                return Response(
                    {"message": "Bundle not found."}, status=status.HTTP_404_NOT_FOUND
                )
            return self._bundle_purchase_info(request, bundle)

        # Fallback: target_type not specified
        course = Course.objects.filter(slug=course_slug, is_published=True).first()
        if course:
            return self._course_purchase_info(request, course)

        bundle = (
            Bundle.objects.filter(slug=course_slug, is_published=True)
            .select_related("category", "subcategory")
            .prefetch_related("courses")
            .first()
        )
        if bundle:
            return self._bundle_purchase_info(request, bundle)

        return Response(
            {"message": "Course or bundle not found."}, status=status.HTTP_404_NOT_FOUND
        )




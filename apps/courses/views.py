from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db.models import Prefetch, Count, Q

from apps.courses.models import Course, Bundle, CourseCertificate, Category, Subcategory
from apps.courses.serializers import (
    CourseListSerializer,
    CertificateSerializer,
    StudentBundleSerializer,
    CategorySimpleSerializer,
    CategorySerializer,
)
from apps.lessons.models import Lesson, Module, ModuleVideoLecture
from apps.mcqs.models import CourseCQ, CourseMCQ
from apps.student_dashboard.models import (
    CourseProgress, LessonProgress, ModuleVideoProgress, ProgressStatus,
)
from apps.mcqs.models import CQAttempt, MCQAttempt
from apps.payments.models import (
    PaymentInstruction,
    PaymentSubmission,
    PaymentSubmissionStatus,
    CourseEnrollment,
    EnrollmentStatus,
)
from apps.content.services import (
    create_or_update_payment_submission,
    ensure_enrollment,
    get_owned_course_ids,
    get_module_access,
    has_course_access,
)

from django.shortcuts import get_object_or_404
from apps.courses.permissions import CategoryPermission, SubcategoryPermission
from apps.courses.serializers import (
    CategorySubcategorySerializer,
    CategoryCreateUpdateSerializer,
    SubcategoryItemSerializer,
    SubcategoryCreateUpdateSerializer,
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
        # for filter gets params
        course_id = request.query_params.get("id") or request.query_params.get("course_id")
        if course_id and str(course_id).isdigit():
            courses = courses.filter(id=int(course_id))

        category_id = request.query_params.get("category_id")
        subcategory_id = request.query_params.get("subcategory_id")
        if category_id:
            courses = courses.filter(subcategory__category_id=category_id)
        if subcategory_id:
            courses = courses.filter(subcategory_id=subcategory_id)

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
            .prefetch_related("courses")
            .annotate(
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
    """Public landing-page data for a course OR a bundle (slug-based routing)."""

    # ------------------------------------------------------------------ helpers
    def _build_modules_data(self, course, published_lessons, published_videos, active_cqs, active_mcqs):
        """Return a list of module dicts for one course (public/safe fields only)."""
        modules_data = []
        for index, module in enumerate(course.modules.all()):
            lessons = list(module.lessons.all())
            videos = list(module.video_lectures.all())

            # De-duplicate assessments that appear on both module and lesson level
            cqs_by_id = {cq.id: cq for cq in module.cqs.all()}
            mcqs_by_id = {mcq.id: mcq for mcq in module.course_mcqs.all()}
            for lesson in lessons:
                cqs_by_id.update({cq.id: cq for cq in lesson.cqs.all()})
                mcqs_by_id.update({mcq.id: mcq for mcq in lesson.mcqs.all()})

            cqs = sorted(cqs_by_id.values(), key=lambda cq: (cq.order, -cq.id))
            mcqs = sorted(mcqs_by_id.values(), key=lambda mcq: (mcq.order, -mcq.id))

            modules_data.append(
                {
                    "id": module.id,
                    "title": module.title,
                    "slug": module.slug,
                    "description": module.description,
                    "order": module.order,
                    "is_free_preview": index == 0,
                    "stats": {
                        "lesson_count": len(lessons),
                        "video_count": len(videos),
                        "cq_count": len(cqs),
                        "mcq_count": len(mcqs),
                    },
                    "items": [
                        {
                            "type": "lesson",
                            "id": lesson.id,
                            "title": lesson.title,
                            # "slug": lesson.slug,
                            # "is_preview": lesson.is_preview,
                        }
                        for lesson in lessons
                    ]
                    + [
                        {
                            "type": "video",
                            "id": video.id,
                            "title": video.title,
                            # "slug": video.slug,
                            "duration_seconds": video.duration_seconds,
                            # "is_preview": video.is_preview,
                        }
                        for video in videos
                    ]
                    + [
                        {
                            "type": "cq_exam" if cq.is_duration_enabled else "cq_practice",
                            "id": cq.id,
                            "title": cq.title,
                        }
                        for cq in cqs
                    ]
                    + [
                        {
                            "type": "mcq_exam" if mcq.is_duration_enabled else "mcq_practice",
                            "id": mcq.id,
                            "title": mcq.title,
                        }
                        for mcq in mcqs
                    ],
                }
            )
        return modules_data

    def _teacher_dict(self, teacher, request):
        return {
            "id": teacher.id,
            "full_name": teacher.full_name,
            "bio": teacher.bio,
            "qualification": teacher.teacher_qualification,
            "institution": teacher.teacher_institution,
            "subjects": teacher.teacher_subject,
            "experience_years": teacher.teacher_experience_years,
            "profile_picture_url": (
                request.build_absolute_uri(teacher.profile_picture.url)
                if teacher.profile_picture
                else None
            ),
        }

    # ----------------------------------------------------------------- GET
    def get(self, request, course_slug):
        active_cqs = CourseCQ.objects.filter(is_active=True).order_by("order", "-id")
        active_mcqs = CourseMCQ.objects.filter(is_active=True).order_by("order", "-id")
        published_lessons = Lesson.objects.filter(is_published=True).order_by("order", "created_at")
        published_videos = ModuleVideoLecture.objects.filter(is_published=True).order_by("order", "created_at")

        module_prefetch = Prefetch(
            "modules",
            queryset=Module.objects.filter(is_published=True)
            .order_by("order", "id")
            .prefetch_related(
                Prefetch(
                    "lessons",
                    queryset=published_lessons.prefetch_related(
                        Prefetch("cqs", queryset=active_cqs),
                        Prefetch("mcqs", queryset=active_mcqs),
                    ),
                ),
                Prefetch("video_lectures", queryset=published_videos),
                Prefetch("cqs", queryset=active_cqs),
                Prefetch("course_mcqs", queryset=active_mcqs),
            ),
        )

        # ── 1. Try COURSE first ───────────────────────────────────────────────
        course = (
            Course.objects.filter(slug=course_slug, is_published=True)
            .select_related("subcategory__category", "teacher__user")
            .prefetch_related("highlights", module_prefetch)
            .first()
        )

        if course:
            modules_data = self._build_modules_data(
                course, published_lessons, published_videos, active_cqs, active_mcqs
            )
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
                        "teacher": self._teacher_dict(course.teacher, request),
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

        # ── 2. Try BUNDLE ─────────────────────────────────────────────────────
        bundle = (
            Bundle.objects.filter(slug=course_slug, is_published=True)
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

        if not bundle:
            return Response(
                {"message": "Course or bundle not found."}, status=status.HTTP_404_NOT_FOUND
            )

        enrolled_ids = get_owned_course_ids(request.user)
        bundle_courses = list(bundle.courses.all())

        # Cover image URL
        cover_image_url = (
            request.build_absolute_uri(bundle.cover_image.url) if bundle.cover_image else None
        )

        # Courses data (cards)
        courses_data = CourseListSerializer(
            bundle_courses,
            many=True,
            context={"request": request, "enrolled_ids": enrolled_ids},
        ).data

        # Unique teachers (preserve order of first appearance)
        seen_teacher_ids = set()
        teachers_data = []
        for c in bundle_courses:
            if c.teacher_id not in seen_teacher_ids:
                seen_teacher_ids.add(c.teacher_id)
                teachers_data.append(self._teacher_dict(c.teacher, request))

        # Curriculum: per-course module breakdown
        curriculum = []
        free_module = None
        for c in bundle_courses:
            mods = self._build_modules_data(
                c, published_lessons, published_videos, active_cqs, active_mcqs
            )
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
            # free_module = first free-preview module across all bundle courses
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
                        "price": bundle.price,
                        "original_price": bundle.original_price,
                        "total_courses_count": len(bundle_courses),
                    },
                    "has_access": False,  # bundle-level access check can be added later
                    "free_module": free_module,
                    "courses": courses_data,
                    "teachers": teachers_data,
                    "curriculum": curriculum,
                },
            },
            status=status.HTTP_200_OK,
        )


class StudentCourseDetailView(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request, course_slug):
        active_cqs = CourseCQ.objects.filter(is_active=True).order_by("order", "-created_at")
        active_mcqs = CourseMCQ.objects.filter(is_active=True).order_by("order", "-created_at")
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
                                Prefetch("cqs", queryset=active_cqs),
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
                    is_active=True,
                ).filter(Q(module__course=course) | Q(lesson__module__course=course)),
            ).values_list("cq_id", flat=True))
            completed_mcqs = set(MCQAttempt.objects.filter(
                user=request.user, mcq__in=CourseMCQ.objects.filter(
                    is_active=True,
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
            # A lesson assessment can also have its module set.  Keep it in this
            # module, but include it only once in both the count and item list.
            cqs_by_id = {cq.id: cq for cq in module.cqs.all()}
            mcqs_by_id = {mcq.id: mcq for mcq in module.course_mcqs.all()}
            for lesson in lessons:
                cqs_by_id.update({cq.id: cq for cq in lesson.cqs.all()})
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
                PaymentSubmission.objects.filter(user=request.user, course=pe.course)
                .order_by("-submitted_at")
                .first()
            )
            if latest_sub and latest_sub.status == PaymentSubmissionStatus.REJECTED:
                pe.status = EnrollmentStatus.REVOKED
                pe.save(update_fields=["status", "updated_at"])

        enrollments = CourseEnrollment.objects.filter(
            user=request.user,
            status__in=[EnrollmentStatus.ACTIVE, EnrollmentStatus.PENDING],
        ).select_related("course")

        certificate_map = {
            certificate.course_id: CertificateSerializer(certificate).data
            for certificate in CourseCertificate.objects.filter(user=request.user).select_related(
                "course"
            )
        }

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
                    "certificate": certificate_map.get(course["id"]),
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

    def get(self, request, course_slug):
        course = Course.objects.filter(slug=course_slug, is_published=True).first()
        if not course:
            return Response(
                {"message": "Course not found."}, status=status.HTTP_404_NOT_FOUND
            )

        payment_instructions = PaymentInstruction.objects.order_by(
            "payment_method_name"
        ).all()
        latest_submission = (
            PaymentSubmission.objects.filter(user=request.user, course=course)
            .order_by("-submitted_at")
            .first()
        )

        instructions_data = [
            {
                "id": pi.id,
                "payment_method_name": pi.payment_method_name,
                "details": pi.instruction,
                "image": request.build_absolute_uri(pi.image.url) if pi.image else None,
            }
            for pi in payment_instructions
        ]

        return Response(
            {
                "message": "Purchase info retrieved successfully",
                "data": {
                    "course": CourseListSerializer(
                        course,
                        context={
                            "request": request,
                            "enrolled_ids": get_owned_course_ids(request.user),
                        },
                    ).data,
                    "has_access": has_course_access(request.user, course),
                    "payment_instructions": instructions_data,
                    "latest_submission": {
                        "status": latest_submission.status if latest_submission else None,
                        "transaction_id": latest_submission.transaction_id if latest_submission else None,
                        "rejection_reason": latest_submission.rejection_reason if latest_submission else "",
                    }
                    if latest_submission
                    else None,
                },
            },
            status=status.HTTP_200_OK,
        )



# ==============================================================================
# Category & Subcategory Management Views (Admin / Teacher Dashboard)
# ==============================================================================

class CategoryListCreateView(APIView):
    """
    GET: List all categories with nested subcategories, counts, and search filter.
         Provides metrics: total_categories, total_subcategories.
    POST: Create a new category (Figma: Add Categories modal).
          Permissions: Super Admin, or Admin with 'category.edit'. Teachers blocked (403).
    """
    permission_classes = [IsAuthenticated, CategoryPermission]

    def get(self, request):
        search_query = request.query_params.get("search", "").strip()

        categories = Category.objects.prefetch_related(
            "subcategories__courses",
            "subcategories"
        ).all()

        cat_id = request.query_params.get("id") or request.query_params.get("category_id")
        if cat_id and str(cat_id).isdigit():
            categories = categories.filter(id=int(cat_id))

        if search_query:
            filter_q = (
                Q(name__icontains=search_query) |
                Q(description__icontains=search_query) |
                Q(subcategories__name__icontains=search_query)
            )
            if search_query.isdigit():
                filter_q |= Q(id=int(search_query))
            categories = categories.filter(filter_q).distinct()

        serializer = CategorySubcategorySerializer(
            categories,
            many=True,
            context={"request": request}
        )

        total_categories = Category.objects.count()
        total_subcategories = Subcategory.objects.count()

        return Response(
            {
                "message": "Category list retrieved successfully",
                "metrics": {
                    "total_categories": total_categories,
                    "total_subcategories": total_subcategories,
                },
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = CategoryCreateUpdateSerializer(
            data=request.data,
            context={"request": request}
        )
        if serializer.is_valid():
            category = serializer.save()
            return Response(
                {
                    "message": "Category created successfully",
                    "data": CategorySubcategorySerializer(
                        category,
                        context={"request": request}
                    ).data,
                },
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class CategoryDetailUpdateDeleteView(APIView):
    """
    GET: Retrieve specific category details.
    PATCH/PUT: Update category (name, description).
               Permissions: Super Admin, or Admin with 'category.edit'. Teachers blocked (403).
    DELETE: Delete category (Figma: Delete Categories modal).
            Protected: Cannot delete if subcategories exist!
            Permissions: Super Admin, or Admin with 'category.delete'. Teachers blocked (403).
    """
    permission_classes = [IsAuthenticated, CategoryPermission]

    def get_object(self, pk):
        return get_object_or_404(Category, pk=pk)

    def get(self, request, pk):
        category = self.get_object(pk)
        serializer = CategorySubcategorySerializer(
            category,
            context={"request": request}
        )
        return Response(
            {
                "message": "Category retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request, pk):
        category = self.get_object(pk)
        serializer = CategoryCreateUpdateSerializer(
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
                    "data": CategorySubcategorySerializer(
                        updated,
                        context={"request": request}
                    ).data,
                },
                status=status.HTTP_200_OK,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        category = self.get_object(pk)

        # Requirement 5: "kono category te sub category thakle ta delete hobe na."
        subcategories_count = category.subcategories.count()
        if subcategories_count > 0:
            # Check if the only subcategory is the auto-created default 'common' subcategory without courses
            is_only_empty_common = (
                subcategories_count == 1
                and category.subcategories.filter(slug="common", courses__isnull=True).exists()
            )
            if not is_only_empty_common:
                return Response(
                    {
                        "message": f"Cannot delete category '{category.name}' because it contains {subcategories_count} subcategory(ies). Please remove or reassign all subcategories first.",
                        "subcategories_count": subcategories_count,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        category_name = category.name
        category.delete()
        return Response(
            {
                "message": f"Category '{category_name}' deleted successfully.",
            },
            status=status.HTTP_200_OK,
        )


class SubcategoryListCreateView(APIView):
    """
    GET: Flat list of subcategories (Figma: SubCategories screen).
         Supports filtering by ?category_id=<id> (for 'All Categories' dropdown)
         and ?search=<keyword>.
         Provides metrics: total_categories, total_subcategories.
    POST: Create a new subcategory (Figma: Add subCategories modal).
          Permissions: Super Admin, or Admin with 'subcategory.edit'. Teachers blocked (403).
    """
    permission_classes = [IsAuthenticated, SubcategoryPermission]

    def get(self, request):
        search_query = request.query_params.get("search", "").strip()
        category_id = request.query_params.get("category_id")

        subcategories = Subcategory.objects.select_related("category").prefetch_related("courses").all()

        subcat_id = request.query_params.get("id") or request.query_params.get("subcategory_id")
        if subcat_id and str(subcat_id).isdigit():
            subcategories = subcategories.filter(id=int(subcat_id))

        if category_id:
            subcategories = subcategories.filter(category_id=category_id)

        if search_query:
            filter_q = (
                Q(name__icontains=search_query) |
                Q(description__icontains=search_query) |
                Q(category__name__icontains=search_query)
            )
            if search_query.isdigit():
                filter_q |= Q(id=int(search_query)) | Q(category_id=int(search_query))
            subcategories = subcategories.filter(filter_q)

        serializer = SubcategoryItemSerializer(
            subcategories,
            many=True,
            context={"request": request}
        )

        total_categories = Category.objects.count()
        total_subcategories = Subcategory.objects.count()

        return Response(
            {
                "message": "Subcategory list retrieved successfully",
                "metrics": {
                    "total_categories": total_categories,
                    "total_subcategories": total_subcategories,
                },
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = SubcategoryCreateUpdateSerializer(
            data=request.data,
            context={"request": request}
        )
        if serializer.is_valid():
            subcategory = serializer.save()
            return Response(
                {
                    "message": "Subcategory created successfully",
                    "data": SubcategoryItemSerializer(
                        subcategory,
                        context={"request": request}
                    ).data,
                },
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class SubcategoryDetailUpdateDeleteView(APIView):
    """
    GET: Retrieve specific subcategory details.
    PATCH/PUT: Update subcategory (name, description, category).
               Permissions: Super Admin, or Admin with 'subcategory.edit'. Teachers blocked (403).
    DELETE: Delete subcategory.
            Protected: Cannot delete if courses exist!
            Permissions: Super Admin, or Admin with 'subcategory.delete'. Teachers blocked (403).
    """
    permission_classes = [IsAuthenticated, SubcategoryPermission]

    def get_object(self, pk):
        return get_object_or_404(Subcategory, pk=pk)

    def get(self, request, pk):
        subcategory = self.get_object(pk)
        serializer = SubcategoryItemSerializer(
            subcategory,
            context={"request": request}
        )
        return Response(
            {
                "message": "Subcategory retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request, pk):
        subcategory = self.get_object(pk)
        serializer = SubcategoryCreateUpdateSerializer(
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
                    "data": SubcategoryItemSerializer(
                        updated,
                        context={"request": request}
                    ).data,
                },
                status=status.HTTP_200_OK,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        subcategory = self.get_object(pk)

        # Requirement 4: "kono sub category te cource thakle sei sub category delete hobe na."
        courses_count = subcategory.courses.count()
        if courses_count > 0:
            return Response(
                {
                    "message": f"Cannot delete subcategory '{subcategory.name}' because it contains {courses_count} course(s). Please remove or reassign all courses first.",
                    "courses_count": courses_count,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        name = subcategory.name
        subcategory.delete()
        return Response(
            {
                "message": f"Subcategory '{name}' deleted successfully.",
            },
            status=status.HTTP_200_OK,
        )


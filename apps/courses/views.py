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
    SubCategorySerializer,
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

# class StudentSubCategoryListView(APIView):
#     def get(self, request):
#         subcategories = (
#             Subcategory.objects.all()
#             .prefetch_related("courses")
#             .order_by("name")
#         )
#         return Response(
#             {"message": "Subcategories retrieved successfully", "data": SubCategorySerializer(subcategories, many=True).data},
#             status=status.HTTP_200_OK,
        # )

class StudentCourseListView(APIView):
    def get(self, request):
        courses = (
            Course.objects.filter(is_published=True)
            .select_related("subcategory__category")
            .prefetch_related("modules", "highlights")
            .order_by("name")
        )
        # for filter gets params
        category_id = request.query_params.get("category_id")
        subcategory_id = request.query_params.get("subcategory_id")
        if category_id:
            courses = courses.filter(subcategory__category_id=category_id)
        if subcategory_id:
            courses = courses.filter(subcategory_id=subcategory_id)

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


# class StudentEnrollView(APIView):
#     permission_classes = [IsAuthenticated]

#     def post(self, request, course_slug):
#         course = Course.objects.filter(slug=course_slug, is_published=True).first()
#         if not course:
#             return Response(
#                 {"message": "Course not found."}, status=status.HTTP_404_NOT_FOUND
#             )

#         if course.is_free:
#             ensure_enrollment(request.user, course)
#             return Response(
#                 {
#                     "message": f'"{course.name}" is now added to your account (free course).',
#                     "data": {"status": "active", "has_access": True},
#                 },
#                 status=status.HTTP_200_OK,
#             )

#         if has_course_access(request.user, course):
#             return Response(
#                 {"message": f'You already have access to "{course.name}".'},
#                 status=status.HTTP_200_OK,
#             )

#         submission = create_or_update_payment_submission(
#             user=request.user,
#             course=course,
#             payment_method=request.data.get("payment_method") or "other",
#             transaction_id=request.data.get("transaction_id") or "",
#             bkash_phone_number=request.data.get("bkash_phone_number") or "",
#             note=request.data.get("note") or "",
#         )
#         return Response(
#             {
#                 "message": "Payment details submitted. Access will be granted after admin approval.",
#                 "data": {"status": "pending", "has_access": False, "submission_id": submission.id},
#             },
#             status=status.HTTP_200_OK,
#         )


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




class StudentClaimCertificateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, course_id):
        course = Course.objects.filter(id=course_id).first()
        if not course:
            return Response(
                {"message": "Course not found."}, status=status.HTTP_404_NOT_FOUND
            )

        if not has_course_access(request.user, course):
            return Response(
                {"message": "You do not have access to this course."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not course.modules.exists():
            return Response(
                {"message": "No modules are available for this course yet."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not CourseProgress.objects.filter(
            user=request.user,
            course=course,
            status=ProgressStatus.COMPLETED,
        ).exists():
            return Response(
                {"message": "Complete all course learning items before claiming the certificate."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        certificate, created = CourseCertificate.objects.get_or_create(
            user=request.user,
            course=course,
            defaults={"certificate_code": _generate_certificate_code()},
        )
        message = (
            f"Certificate issued successfully: {certificate.certificate_code}"
            if created
            else f"Certificate already issued: {certificate.certificate_code}"
        )
        return Response(
            {
                "message": message,
                "data": CertificateSerializer(certificate).data,
            },
            status=status.HTTP_200_OK,
        )


# class StudentBundleListView(APIView):
#     def get(self, request):
#         bundles = Bundle.objects.filter(is_published=True).prefetch_related("courses").order_by("-created_at")
#         serializer = StudentBundleSerializer(bundles, many=True, context={"request": request})
#         return Response(
#             {"message": "Bundles retrieved successfully", "data": serializer.data},
#             status=status.HTTP_200_OK,
#         )


# class StudentBundleDetailView(APIView):
#     def get(self, request, bundle_slug):
#         bundle = Bundle.objects.filter(slug=bundle_slug, is_published=True).prefetch_related("courses").first()
#         if not bundle:
#             return Response(
#                 {"message": "Bundle not found."}, status=status.HTTP_404_NOT_FOUND
#             )
#         serializer = StudentBundleSerializer(bundle, context={"request": request})
#         return Response(
#             {"message": "Bundle detail retrieved successfully", "data": serializer.data},
#             status=status.HTTP_200_OK,
#         )


# def _generate_certificate_code():
#     import uuid
#     return f"CERT-{uuid.uuid4().hex[:12].upper()}"

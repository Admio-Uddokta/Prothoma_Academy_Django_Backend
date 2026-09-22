from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db.models import Prefetch

from apps.courses.models import Course, Bundle, CourseCertificate, Category, Subcategory
from apps.courses.serializers import (
    CourseListSerializer,
    CertificateSerializer,
    StudentBundleSerializer,
    CategorySimpleSerializer,
    CategorySerializer,
    SubCategorySerializer,
)
from apps.authentication.serializers import TeacherProfileSerializer
from apps.lessons.models import Lesson, Module, ModuleVideoLecture
from apps.mcqs.models import CourseCQ, CourseMCQ
from apps.student_dashboard.models import CourseProgress, ProgressStatus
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

class StudentCategoryListView(APIView):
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

class StudentSubCategoryListView(APIView):
    def get(self, request):
        subcategories = (
            Subcategory.objects.all()
            .prefetch_related("courses")
            .order_by("name")
        )
        return Response(
            {"message": "Subcategories retrieved successfully", "data": SubCategorySerializer(subcategories, many=True).data},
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

        enrolled_ids = get_owned_course_ids(request.user)
        serializer = CourseListSerializer(
            courses,
            many=True,
            context={"request": request, "enrolled_ids": enrolled_ids},
        )
        return Response(
            {"message": "Courses retrieved successfully", "data": serializer.data},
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
                    .order_by("order", "title")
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

        modules_data = []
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
                    }
                )

            for cq in cqs:
                items.append(
                    {
                        "type": "cq",
                        "cq_id": cq.id,
                        "title": cq.title,
                        "duration_minutes": cq.duration_minutes,
                        "is_duration_enabled": cq.is_duration_enabled,
                        "is_accessible": module_access["is_accessible"],
                    }
                )

            for mcq in mcqs:
                items.append(
                    {
                        "type": "mcq",
                        "mcq_id": mcq.id,
                        "title": mcq.title,
                        "duration_minutes": mcq.duration_minutes,
                        "is_duration_enabled": mcq.is_duration_enabled,
                        "is_accessible": module_access["is_accessible"],
                    }
                )

            lesson_count = len(lessons)
            video_count = len(videos)
            cq_count = len(cqs)
            mcq_count = len(mcqs)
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
                },
            },
            status=status.HTTP_200_OK,
        )


class StudentMyCoursesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        enrollments = CourseEnrollment.objects.filter(
            user=request.user, status=EnrollmentStatus.ACTIVE
        ).select_related("course")

        certificate_map = {
            certificate.course_id: CertificateSerializer(certificate).data
            for certificate in CourseCertificate.objects.filter(user=request.user).select_related(
                "course"
            )
        }

        courses = CourseListSerializer(
            [e.course for e in enrollments],
            many=True,
            context={
                "request": request,
                "enrolled_ids": set(enrollments.values_list("course_id", flat=True)),
            },
        ).data

        data = []
        for course in courses:
            data.append(
                {
                    "course": course,
                    "certificate": certificate_map.get(course["id"]),
                }
            )

        return Response(
            {"message": "My courses retrieved successfully", "data": data},
            status=status.HTTP_200_OK,
        )


class StudentEnrollView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, course_slug):
        course = Course.objects.filter(slug=course_slug, is_published=True).first()
        if not course:
            return Response(
                {"message": "Course not found."}, status=status.HTTP_404_NOT_FOUND
            )

        if course.is_free:
            ensure_enrollment(request.user, course)
            return Response(
                {
                    "message": f'"{course.name}" is now added to your account (free course).',
                    "data": {"status": "active", "has_access": True},
                },
                status=status.HTTP_200_OK,
            )

        if has_course_access(request.user, course):
            return Response(
                {"message": f'You already have access to "{course.name}".'},
                status=status.HTTP_200_OK,
            )

        submission = create_or_update_payment_submission(
            user=request.user,
            course=course,
            payment_method=request.data.get("payment_method") or "other",
            transaction_id=request.data.get("transaction_id") or "",
            bkash_phone_number=request.data.get("bkash_phone_number") or "",
            note=request.data.get("note") or "",
        )
        return Response(
            {
                "message": "Payment details submitted. Access will be granted after admin approval.",
                "data": {"status": "pending", "has_access": False, "submission_id": submission.id},
            },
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
                    }
                    if latest_submission
                    else None,
                },
            },
            status=status.HTTP_200_OK,
        )


class StudentSubmitPaymentView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, course_slug):
        course = Course.objects.filter(slug=course_slug, is_published=True).first()
        if not course:
            return Response(
                {"message": "Course not found."}, status=status.HTTP_404_NOT_FOUND
            )

        if course.is_free:
            ensure_enrollment(request.user, course)
            return Response(
                {"message": f'"{course.name}" is free and has been added to your account.'},
                status=status.HTTP_200_OK,
            )

        transaction_id = (request.data.get("transaction_id") or "").strip()
        bkash_phone_number = (request.data.get("bkash_phone_number") or "").strip()
        note = (request.data.get("note") or "").strip()
        payment_method = (request.data.get("payment_method") or "").strip()

        if not transaction_id:
            return Response(
                {"message": "Please provide a transaction ID."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not bkash_phone_number:
            return Response(
                {"message": "Please provide your Bkash number."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        submission = create_or_update_payment_submission(
            user=request.user,
            course=course,
            payment_method=payment_method or "other",
            transaction_id=transaction_id,
            bkash_phone_number=bkash_phone_number,
            note=note,
        )
        return Response(
            {
                "message": "Payment details submitted. Access will be granted after admin approval.",
                "data": {"submission_id": submission.id, "status": submission.status},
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


class StudentBundleListView(APIView):
    def get(self, request):
        bundles = Bundle.objects.filter(is_published=True).prefetch_related("courses").order_by("-created_at")
        serializer = StudentBundleSerializer(bundles, many=True, context={"request": request})
        return Response(
            {"message": "Bundles retrieved successfully", "data": serializer.data},
            status=status.HTTP_200_OK,
        )


class StudentBundleDetailView(APIView):
    def get(self, request, bundle_slug):
        bundle = Bundle.objects.filter(slug=bundle_slug, is_published=True).prefetch_related("courses").first()
        if not bundle:
            return Response(
                {"message": "Bundle not found."}, status=status.HTTP_404_NOT_FOUND
            )
        serializer = StudentBundleSerializer(bundle, context={"request": request})
        return Response(
            {"message": "Bundle detail retrieved successfully", "data": serializer.data},
            status=status.HTTP_200_OK,
        )


def _generate_certificate_code():
    import uuid
    return f"CERT-{uuid.uuid4().hex[:12].upper()}"

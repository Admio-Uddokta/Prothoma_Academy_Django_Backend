from datetime import timedelta

from django.conf import settings
from django.db.models import IntegerField, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.models import User, UserRole, UserStreak
from apps.student_dashboard.serializers import (
    CourseListSerializer,
    CertificateSerializer,
    LessonResourceSerializer,
)
from apps.mcqs.serializers import MCQPublicSerializer, StudentCourseCQSerializer
from apps.mcqs.models import CQAttempt, MCQAttempt
from apps.content.models import (
    Course,
    CourseCertificate,
    CourseEnrollment,
    EnrollmentStatus,
    Lesson,
    LessonResource,
    LessonResourceType,
    Module,
    ModuleVideoLecture,
    PaymentInstruction,
    PaymentSubmission,
    PaymentSubmissionStatus,
)
from apps.content.services import (
    create_or_update_payment_submission,
    ensure_enrollment,
    ensure_profile,
    get_owned_course_ids,
    get_module_access,
    has_course_access,
)
from apps.student_dashboard.models import (
    CourseProgress,
    PointTransaction,
    ProgressStatus,
)


BENGALI_WEEKDAYS = (
    "সোমবার",
    "মঙ্গলবার",
    "বুধবার",
    "বৃহস্পতিবার",
    "শুক্রবার",
    "শনিবার",
    "রবিবার",
)


def _nav_href(item_type, item_id):
    if item_type == "lesson":
        return f"/lessons/{item_id}"
    if item_type == "mcq":
        return f"/mcqs/{item_id}"
    if item_type == "cq":
        return f"/cq?cq_id={item_id}"
    return "#"


def _nav_accessible(request, course, linked_lesson=None, linked_module=None):
    module = linked_module or (getattr(linked_lesson, "module", None) if linked_lesson else None)
    if module is None:
        return has_course_access(request.user, course)
    return get_module_access(request.user, module)["is_accessible"]


# ---------------------------------------------------------------------------
# Course / content views
# ---------------------------------------------------------------------------
class StudentCourseListView(APIView):
    def get(self, request):
        courses = (
            Course.objects.filter(is_published=True)
            .select_related("subcategory__category")
            .prefetch_related("modules")
            .order_by("name")
        )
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
    def get(self, request, course_slug):
        course = Course.objects.filter(slug=course_slug).select_related(
            "subcategory__category"
        ).first()
        if not course:
            return Response(
                {"message": "Course not found."}, status=status.HTTP_404_NOT_FOUND
            )

        has_access = has_course_access(request.user, course)

        modules_data = []
        for module in course.modules.all():
            module_access = get_module_access(request.user, module)
            lessons = list(
                Lesson.objects.filter(module=module, is_published=True).order_by(
                    "order", "created_at"
                )
            )
            lesson_items = []
            resource_count = 0
            mcq_count = 0
            cq_count = 0
            for lesson in lessons:
                resources = list(lesson.resources.filter(is_published=True))
                mcqs = list(lesson.mcqs.filter(is_active=True))
                cqs = list(lesson.cqs.filter(is_active=True))
                resource_count += len(resources)
                mcq_count += len(mcqs)
                cq_count += len(cqs)
                lesson_items.append(
                    {
                        "id": lesson.id,
                        "title": lesson.title,
                        "slug": lesson.slug,
                        "is_preview": lesson.is_preview,
                        "resource_count": len(resources),
                        "mcq_count": len(mcqs),
                        "cq_count": len(cqs),
                        "is_accessible": module_access["is_accessible"],
                    }
                )

                for cq in cqs:
                    lesson_items.append(
                        {
                            "cq_id": cq.id,
                            "title": cq.title,
                            "is_cq": True,
                            "is_accessible": module_access["is_accessible"],
                        }
                    )

            module_mcqs = list(module.course_mcqs.filter(is_active=True))
            mcq_count += len(module_mcqs)
            for mcq in module_mcqs:
                lesson_items.append(
                    {
                        "mcq_id": mcq.id,
                        "title": mcq.title,
                        "is_mcq": True,
                        "is_accessible": module_access["is_accessible"],
                    }
                )

            module_cqs = list(module.cqs.filter(is_active=True, lesson__isnull=True))
            cq_count += len(module_cqs)
            for cq in module_cqs:
                lesson_items.append(
                    {
                        "cq_id": cq.id,
                        "title": cq.title,
                        "is_cq": True,
                        "is_accessible": module_access["is_accessible"],
                    }
                )

            modules_data.append(
                {
                    "id": module.id,
                    "title": module.title,
                    "slug": module.slug,
                    "description": module.description,
                    "order": module.order,
                    "lesson_count": len(lessons),
                    "resource_count": resource_count,
                    "mcq_count": mcq_count,
                    "cq_count": cq_count,
                    "video_lecture_count": ModuleVideoLecture.objects.filter(
                        module=module, is_published=True
                    ).count(),
                    "is_accessible": module_access["is_accessible"],
                    "access_status": module_access["status"],
                    "requires_login": module_access["requires_login"],
                    "requires_purchase": module_access["requires_purchase"],
                    "lessons": lesson_items,
                }
            )


        course_data = CourseListSerializer(
            course, context={"request": request, "enrolled_ids": get_owned_course_ids(request.user)}
        ).data

        return Response(
            {
                "message": "Course detail retrieved successfully",
                "data": {
                    "course": course_data,
                    "has_access": has_access,
                    "modules": modules_data,
                },
            },
            status=status.HTTP_200_OK,
        )


class StudentDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        profile = getattr(user, "student_profile", None)
        profile_picture_url = None
        if profile and profile.profile_picture:
            profile_picture_url = request.build_absolute_uri(profile.profile_picture.url)

        # This endpoint powers the dashboard's first paint.  Keep it deliberately
        # small: catalog, certificates, payments, rankings, and activity history
        # have their own endpoints and should not be duplicated here.
        enrollments = list(
            CourseEnrollment.objects.filter(
                user=user,
                status=EnrollmentStatus.ACTIVE,
            ).select_related("course")
        )
        course_ids = [enrollment.course_id for enrollment in enrollments]
        progress_by_course = {
            progress.course_id: progress
            for progress in CourseProgress.objects.filter(
                user=user,
                course_id__in=course_ids,
            ).select_related(
                "last_lesson__module",
                "last_video_lecture__module",
            )
        }

        def course_card(course, progress=None):
            cover_image_url = None
            if course.cover_image:
                cover_image_url = request.build_absolute_uri(course.cover_image.url)
            return {
                "id": course.id,
                "name": course.name,
                "slug": course.slug,
                "cover_image_url": cover_image_url,
                "progress_percent": progress.progress_percent if progress else 0,
                "status": progress.status if progress else ProgressStatus.NOT_STARTED,
                "last_accessed_at": progress.last_accessed_at if progress else None,
            }

        courses = [
            course_card(enrollment.course, progress_by_course.get(enrollment.course_id))
            for enrollment in enrollments
        ]
        courses.sort(
            key=lambda course: course["last_accessed_at"] is not None,
            reverse=True,
        )

        # Dashboard score is based on the first attempt only, never a retake.
        scores = list(
            MCQAttempt.objects.filter(user=user, is_retake=False).values_list(
                "score", flat=True
            )
        )
        scores.extend(
            CQAttempt.objects.filter(
                user=user, is_retake=False, status=CQAttempt.StatusChoices.GRADED
            ).values_list("total_marks", flat=True)
        )
        average_score = round(sum(scores) / len(scores), 2) if scores else 0
        total_points = PointTransaction.objects.filter(user=user).aggregate(
            total=Coalesce(Sum("points"), 0, output_field=IntegerField())
        )["total"]
        rank = None
        if user.role == UserRole.STUDENT:
            rank = (
                User.objects.filter(role=UserRole.STUDENT)
                .annotate(
                    total_points=Coalesce(
                        Sum("point_transactions__points"),
                        0,
                        output_field=IntegerField(),
                    )
                )
                .filter(
                    Q(total_points__gt=total_points)
                    | Q(total_points=total_points, id__lt=user.id)
                )
                .count()
                + 1
            )
        top_students = list(
            User.objects.filter(role=UserRole.STUDENT)
            .annotate(
                total_points=Coalesce(
                    Sum("point_transactions__points"),
                    0,
                    output_field=IntegerField(),
                )
            )
            .order_by("-total_points", "id")[:3]
        )
        leaderboard_entries = [
            {
                "rank": index,
                "name": student.get_short_name(),
                "points": student.total_points,
                "is_current_user": student.id == user.id,
            }
            for index, student in enumerate(top_students, start=1)
        ]
        if rank and user.id not in {student.id for student in top_students}:
            leaderboard_entries.append(
                {
                    "rank": rank,
                    "name": user.get_short_name(),
                    "points": total_points,
                    "is_current_user": True,
                }
            )
        # Auto-sync: if any pending enrollment has its latest submission rejected, revoke it
        for pe in list(CourseEnrollment.objects.filter(user=user, status=EnrollmentStatus.PENDING).select_related("course")):
            latest_sub = PaymentSubmission.objects.filter(user=user, course=pe.course).order_by("-submitted_at").first()
            if latest_sub and latest_sub.status == PaymentSubmissionStatus.REJECTED:
                pe.status = EnrollmentStatus.REVOKED
                pe.save(update_fields=["status", "updated_at"])

        pending_courses_count = CourseEnrollment.objects.filter(
            user=user,
            status=EnrollmentStatus.PENDING,
        ).count()
        streak, _ = UserStreak.objects.get_or_create(user=user)
        today = timezone.localdate()
        days_count = streak.current_login_streak_days
        if days_count > 7:
            days_count = days_count % 7
        # The reporting week runs Saturday through Friday. Start a fresh
        # reporting window every Saturday instead of showing a rolling 7 days.
        week_start = today - timedelta(days=(today.weekday() - 5) % 7)
        report_dates = [week_start + timedelta(days=offset) for offset in range(7)]
        daily_points = {
            item["created_at__date"]: item["points"]
            for item in PointTransaction.objects.filter(
                user=user,
                created_at__date__gte=week_start,
                created_at__date__lte=report_dates[-1],
            )
            .values("created_at__date")
            .annotate(points=Sum("points"))
        }
        weekly_report = {
            "days": [
                {
                    "day_name": BENGALI_WEEKDAYS[
                        report_date.weekday()
                    ],
                    "points_earned": daily_points.get(report_date, 0),
                }
                for report_date in report_dates
            ]
        }

        continue_learning = None
        in_progress = [
            progress
            for progress in progress_by_course.values()
            if progress.status == ProgressStatus.IN_PROGRESS
        ]
        if in_progress:
            progress = max(
                in_progress,
                key=lambda item: item.last_accessed_at or item.updated_at,
            )
            course = next(
                enrollment.course
                for enrollment in enrollments
                if enrollment.course_id == progress.course_id
            )
            resume = progress.last_lesson or progress.last_video_lecture
            module = resume.module if resume else None
            lesson = (
                progress.last_lesson
                if progress.last_lesson and progress.last_lesson.module_id == getattr(module, "id", None)
                else None
            )
            continue_learning = {
                "course_id": course.id,
                "course_name": course.name,
                "module_name": module.title if module else None,
                "module_id": module.id if module else None,
                "lesson_name": lesson.title if lesson else None,
                "lesson_id": lesson.id if lesson else None,
                "progress_percent": progress.progress_percent,
                "course": course_card(course, progress),
                "resume": (
                    {
                        "type": (
                            "lesson"
                            if progress.last_lesson_id
                            else "video_lecture"
                        ),
                        "id": resume.id,
                        "title": resume.title,
                    }
                    if resume
                    else None
                ),
            }

        completed_courses_count = sum(
            progress.status == ProgressStatus.COMPLETED
            for progress in progress_by_course.values()
        )

        return Response(
            {
                "message": "Student dashboard retrieved successfully",
                "data": {
                    "student": {
                        "name": user.get_short_name(),
                        "profile_picture_url": profile_picture_url,
                    },
                    "summary": {
                        "enrolled_courses_count": len(enrollments),
                        "pending_courses_count": pending_courses_count,
                        "completed_courses_count": completed_courses_count,
                        "average_score": average_score,
                        "total_points": total_points,
                        "rank": rank,
                    },
                    "streak": {
                        "current_days": streak.current_login_streak_days,
                        "longest_days": streak.longest_login_streak_days,
                        "days_count": days_count,
                    },
                    "weekly_report": weekly_report,
                    "leaderboard": {"entries": leaderboard_entries},
                    "continue_learning": continue_learning,
                    "courses": courses,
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


class StudentLessonDetailView(APIView):
    def get(self, request, lesson_id):
        lesson = (
            Lesson.objects.filter(id=lesson_id, is_published=True)
            .select_related("module__course__subcategory__category")
            .prefetch_related(
                "resources",
                "mcqs",
                "cqs",
            )
            .first()
        )
        if not lesson:
            return Response(
                {"message": "Lesson not found."}, status=status.HTTP_404_NOT_FOUND
            )

        course = lesson.module.course
        module_access = get_module_access(request.user, lesson.module)
        has_access = module_access["is_accessible"]
        if not has_access:
            response_status = (
                status.HTTP_401_UNAUTHORIZED
                if module_access["requires_login"]
                else status.HTTP_403_FORBIDDEN
            )
            return Response(
                {
                    "message": (
                        "Please log in to access this lesson."
                        if module_access["requires_login"]
                        else "Purchase this course to unlock this lesson."
                    ),
                    "data": {
                        "module_id": lesson.module_id,
                        "is_accessible": False,
                        **module_access,
                    },
                },
                status=response_status,
            )

        module_lessons = list(
            Lesson.objects.filter(module=lesson.module, is_published=True).order_by(
                "order", "created_at"
            )
        )
        navigation = [
            {
                "key": f"lesson-{sibling.id}",
                "id": sibling.id,
                "kind": "lesson",
                "title": sibling.title,
                "slug": sibling.slug,
                "href": _nav_href("lesson", sibling.id),
                "is_current": sibling.id == lesson.id,
                "is_accessible": _nav_accessible(request, course, sibling),
            }
            for sibling in module_lessons
        ]

        for sibling in module_lessons:
            sibling_mcqs = sibling.mcqs.filter(is_active=True).order_by("order", "created_at")
            for mcq in sibling_mcqs:
                navigation.append(
                    {
                        "key": f"mcq-{mcq.id}",
                        "id": mcq.id,
                        "kind": "mcq",
                        "title": mcq.title,
                        "slug": None,
                        "href": _nav_href("mcq", mcq.id),
                        "is_current": False,
                        "is_accessible": _nav_accessible(request, course, sibling),
                    }
                )

            sibling_cqs = sibling.cqs.filter(is_active=True).order_by("order", "created_at")
            for cq in sibling_cqs:
                navigation.append(
                    {
                        "key": f"cq-{cq.id}",
                        "id": cq.id,
                        "kind": "cq",
                        "title": cq.title,
                        "slug": None,
                        "href": _nav_href("cq", cq.id),
                        "is_current": False,
                        "is_accessible": _nav_accessible(request, course, sibling),
                    }
                )

        module_mcqs = lesson.module.course_mcqs.filter(
            is_active=True, lesson__isnull=True
        ).order_by("order", "created_at")
        for mcq in module_mcqs:
            navigation.append(
                {
                    "key": f"mcq-{mcq.id}",
                    "id": mcq.id,
                    "kind": "mcq",
                    "title": mcq.title,
                    "slug": None,
                    "href": _nav_href("mcq", mcq.id),
                    "is_current": False,
                    "is_accessible": _nav_accessible(request, course, linked_module=lesson.module),
                }
            )

        module_cqs = lesson.module.cqs.filter(is_active=True, lesson__isnull=True).order_by(
            "order", "created_at"
        )
        for cq in module_cqs:
            navigation.append(
                {
                    "key": f"cq-{cq.id}",
                    "id": cq.id,
                    "kind": "cq",
                    "title": cq.title,
                    "slug": None,
                    "href": _nav_href("cq", cq.id),
                    "is_current": False,
                    "is_accessible": _nav_accessible(request, course, linked_module=lesson.module),
                }
            )

        resources = LessonResourceSerializer(
            lesson.resources.filter(is_published=True).order_by("order", "created_at"),
            many=True,
            context={"request": request},
        ).data

        mcqs = MCQPublicSerializer(
            lesson.mcqs.filter(is_active=True).prefetch_related("questions"),
            many=True,
            context={"request": request},
        ).data

        cqs = StudentCourseCQSerializer(
            lesson.cqs.filter(is_active=True).prefetch_related("questions"),
            many=True,
            context={"request": request},
        ).data

        return Response(
            {
                "message": "Lesson retrieved successfully",
                "data": {
                    "lesson": {
                        "id": lesson.id,
                        "title": lesson.title,
                        "slug": lesson.slug,
                        "description": lesson.description,
                        "body_content": lesson.body_content,
                        "is_preview": lesson.is_preview,
                    },
                    "course": {
                        "id": course.id,
                        "name": course.name,
                        "slug": course.slug,
                    },
                    "module": {
                        "id": lesson.module.id,
                        "title": lesson.module.title,
                        "slug": lesson.module.slug,
                    },
                    "has_access": has_access,
                    "resources": resources,
                    "mcqs": mcqs,
                    "cqs": cqs,
                    "navigation": navigation,
                },
            },
            status=status.HTTP_200_OK,
        )




# ---------------------------------------------------------------------------
# Enrollment / payment / certificates
# ---------------------------------------------------------------------------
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
                        "rejection_reason": latest_submission.rejection_reason if latest_submission else "",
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


def _generate_certificate_code():
    import uuid

    return f"CERT-{uuid.uuid4().hex[:12].upper()}"

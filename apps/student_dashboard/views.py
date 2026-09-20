from datetime import timedelta

from django.conf import settings
from django.db.models import IntegerField, Sum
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
from apps.quizzes.serializers import QuizPublicSerializer, StudentCourseCQSerializer
from apps.quizzes.models import CQAttempt, MCQAttempt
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
    DailyLearningActivity,
    PointTransaction,
    ProgressStatus,
)


def _nav_href(item_type, item_id):
    if item_type == "lesson":
        return f"/lessons/{item_id}"
    if item_type == "quiz":
        return f"/quizzes/{item_id}"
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
            quiz_count = 0
            cq_count = 0
            for lesson in lessons:
                resources = list(lesson.resources.filter(is_published=True))
                mcqs = list(lesson.mcqs.filter(is_active=True))
                cqs = list(lesson.cqs.filter(is_active=True))
                resource_count += len(resources)
                quiz_count += len(mcqs)
                cq_count += len(cqs)
                lesson_items.append(
                    {
                        "id": lesson.id,
                        "title": lesson.title,
                        "slug": lesson.slug,
                        "is_preview": lesson.is_preview,
                        "resource_count": len(resources),
                        "quiz_count": len(mcqs),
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

            module_quizzes = list(module.course_mcqs.filter(is_active=True))
            quiz_count += len(module_quizzes)
            for mcq in module_quizzes:
                lesson_items.append(
                    {
                        "quiz_id": mcq.id,
                        "title": mcq.title,
                        "is_quiz": True,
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
                    "quiz_count": quiz_count,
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
        enrollments = CourseEnrollment.objects.filter(user=user).select_related("course")
        purchased_course_ids = set(enrollments.values_list("course_id", flat=True))

        active_enrollments = enrollments.filter(status=EnrollmentStatus.ACTIVE)
        pending_enrollments = enrollments.exclude(status=EnrollmentStatus.ACTIVE)

        certificate_map = {
            certificate.course_id: CertificateSerializer(certificate).data
            for certificate in CourseCertificate.objects.filter(user=user).select_related(
                "course"
            )
        }

        enrolled_courses = CourseListSerializer(
            [e.course for e in active_enrollments],
            many=True,
            context={"request": request, "enrolled_ids": purchased_course_ids},
        ).data

        pending_courses = CourseListSerializer(
            [e.course for e in pending_enrollments],
            many=True,
            context={"request": request, "enrolled_ids": purchased_course_ids},
        ).data

        completed_courses = CourseListSerializer(
            [e.course for e in active_enrollments if e.course_id in certificate_map],
            many=True,
            context={"request": request, "enrolled_ids": purchased_course_ids},
        ).data

        available_courses = CourseListSerializer(
            Course.objects.filter(is_published=True)
            .exclude(id__in=purchased_course_ids)
            .select_related("subcategory__category")
            .prefetch_related("modules")[:12],
            many=True,
            context={"request": request, "enrolled_ids": purchased_course_ids},
        ).data

        certificates = list(certificate_map.values())
        progress_by_course = {
            item.course_id: item
            for item in CourseProgress.objects.filter(user=user).select_related(
                "course", "last_lesson", "last_video_lecture"
            )
        }
        for course_data in enrolled_courses:
            progress = progress_by_course.get(course_data["id"])
            course_data["learning_progress"] = {
                "status": progress.status if progress else ProgressStatus.NOT_STARTED,
                "progress_percent": progress.progress_percent if progress else 0,
                "last_accessed_at": progress.last_accessed_at if progress else None,
            }

        scores = list(MCQAttempt.objects.filter(user=user).values_list("score", flat=True))
        scores += list(CQAttempt.objects.filter(user=user, score__isnull=False).values_list("score", flat=True))
        average_score = round(sum(scores) / len(scores), 2) if scores else 0
        total_points = PointTransaction.objects.filter(user=user).aggregate(
            total=Coalesce(Sum("points"), 0, output_field=IntegerField())
        )["total"]

        today = timezone.localdate()
        daily_activity = {
            item.activity_date: item
            for item in DailyLearningActivity.objects.filter(user=user, activity_date__gte=today - timedelta(days=6))
        }
        weekly_activity = []
        for offset in range(6, -1, -1):
            day = today - timedelta(days=offset)
            item = daily_activity.get(day)
            weekly_activity.append({
                "date": day,
                "study_seconds": item.study_seconds if item else 0,
                "lessons_completed": item.lessons_completed if item else 0,
                "videos_completed": item.videos_completed if item else 0,
                "quizzes_attempted": item.quizzes_attempted if item else 0,
                "cqs_submitted": item.cqs_submitted if item else 0,
                "points_earned": item.points_earned if item else 0,
                "is_active": bool(item),
            })

        streak, _ = UserStreak.objects.get_or_create(user=user)
        featured_progress = CourseProgress.objects.filter(
            user=user, status=ProgressStatus.IN_PROGRESS
        ).select_related("course", "last_lesson", "last_video_lecture").order_by("-last_accessed_at").first()
        featured_course = None
        if featured_progress:
            resume = featured_progress.last_lesson or featured_progress.last_video_lecture
            featured_course = {
                "course": CourseListSerializer(featured_progress.course, context={"request": request, "enrolled_ids": purchased_course_ids}).data,
                "progress_percent": featured_progress.progress_percent,
                "resume": {"type": "lesson" if featured_progress.last_lesson else "video_lecture", "id": resume.id, "title": resume.title} if resume else None,
            }

        ranked_users = list(User.objects.filter(role=UserRole.STUDENT).annotate(
            total_points=Coalesce(Sum("point_transactions__points"), 0, output_field=IntegerField())
        ).order_by("-total_points", "id").values("id", "full_name", "total_points"))
        leaderboard = [
            {"rank": rank, "user_id": item["id"], "name": item["full_name"], "points": item["total_points"]}
            for rank, item in enumerate(ranked_users[:10], start=1)
        ]
        user_rank = next((rank for rank, item in enumerate(ranked_users, start=1) if item["id"] == user.id), None)

        return Response(
            {
                "message": "Student dashboard retrieved successfully",
                "data": {
                    "enrolled_courses": enrolled_courses,
                    "pending_courses": pending_courses,
                    "completed_courses": completed_courses,
                    "available_courses": available_courses,
                    "certificates": certificates,
                    "summary": {
                        "enrolled_courses_count": active_enrollments.count(),
                        "pending_courses_count": pending_enrollments.count(),
                        "completed_courses_count": CourseProgress.objects.filter(user=user, status=ProgressStatus.COMPLETED).count(),
                        "average_score": average_score,
                        "total_points": total_points,
                        "rank": user_rank,
                    },
                    "streak": {
                        "current_days": streak.current_streak_days,
                        "longest_days": streak.longest_streak_days,
                        "last_active_date": streak.last_active_date,
                        "days": [{"date": item["date"], "is_active": item["is_active"]} for item in weekly_activity],
                    },
                    "featured_course": featured_course,
                    "weekly_activity": weekly_activity,
                    "leaderboard": leaderboard,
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
                        "key": f"quiz-{mcq.id}",
                        "id": mcq.id,
                        "kind": "quiz",
                        "title": mcq.title,
                        "slug": None,
                        "href": _nav_href("quiz", mcq.id),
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

        module_quizzes = lesson.module.course_mcqs.filter(
            is_active=True, lesson__isnull=True
        ).order_by("order", "created_at")
        for mcq in module_quizzes:
            navigation.append(
                {
                    "key": f"quiz-{mcq.id}",
                    "id": mcq.id,
                    "kind": "quiz",
                    "title": mcq.title,
                    "slug": None,
                    "href": _nav_href("quiz", mcq.id),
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

        mcqs = QuizPublicSerializer(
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

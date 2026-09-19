from django.conf import settings
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.models import User
from apps.student_dashboard.serializers import (
    CourseListSerializer,
    CertificateSerializer,
    LessonResourceSerializer,
    QuizPublicSerializer,
)
from apps.content.models import (
    Course,
    CourseCertificate,
    CourseEnrollment,
    CourseMCQ,
    CourseMCQQuestion,
    EnrollmentStatus,
    Lesson,
    LessonResource,
    LessonResourceType,
    Module,
    ModuleVideoLecture,
    PaymentInstruction,
    PaymentSubmission,
    PaymentSubmissionStatus,
    MCQAttempt,
)
from apps.content.services import (
    create_or_update_payment_submission,
    ensure_enrollment,
    ensure_profile,
    get_owned_course_ids,
    get_module_access,
    has_course_access,
)


def _get_mcq_course(mcq):
    """
    Resolve the course for an MCQ without assuming the lesson/module chain is intact.
    Returns None when the content record is incomplete or inconsistent.
    """
    if mcq.lesson_id:
        lesson = getattr(mcq, "lesson", None)
        module = getattr(lesson, "module", None) if lesson else None
        return getattr(module, "course", None) if module else None
    if mcq.module_id:
        module = getattr(mcq, "module", None)
        return getattr(module, "course", None) if module else None
    return None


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

        return Response(
            {
                "message": "Student dashboard retrieved successfully",
                "data": {
                    "enrolled_courses": enrolled_courses,
                    "pending_courses": pending_courses,
                    "completed_courses": completed_courses,
                    "available_courses": available_courses,
                    "certificates": certificates,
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

        from .serializers import StudentCourseCQSerializer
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


class StudentQuizDetailView(APIView):
    def get(self, request, quiz_id):
        mcq = (
            CourseMCQ.objects.filter(id=quiz_id, is_active=True)
            .select_related("lesson", "module")
            .prefetch_related("questions")
            .first()
        )
        if not mcq:
            return Response(
                {"message": "MCQ not found."}, status=status.HTTP_404_NOT_FOUND
            )

        course = _get_mcq_course(mcq)
        if not course:
            return Response(
                {"message": "MCQ is not linked to a valid course."},
                status=status.HTTP_404_NOT_FOUND,
            )

        has_access = _nav_accessible(
            request,
            course,
            mcq.lesson if mcq.lesson_id else None,
            mcq.module if mcq.module_id else None,
        )
        if not has_access:
            return Response(
                {"message": "You do not have access to this mcq."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = QuizPublicSerializer(mcq, context={"request": request})
        return Response(
            {"message": "MCQ retrieved successfully", "data": serializer.data},
            status=status.HTTP_200_OK,
        )


class StudentQuizListView(APIView):
    def get(self, request):
        from apps.content.models import CourseMCQ as QuizModel
        from django.db import models

        course_slug = request.query_params.get("course_slug")
        mcqs_query = QuizModel.objects.filter(is_active=True)
        
        if course_slug:
            mcqs_query = mcqs_query.filter(
                models.Q(module__course__slug=course_slug) | models.Q(lesson__module__course__slug=course_slug)
            )

        mcqs = (
            mcqs_query
            .select_related("lesson", "module")
            .prefetch_related("questions")
            .order_by("module__course__name", "module__order", "lesson__order", "order")
        )

        accessible = []
        for mcq in mcqs:
            course = _get_mcq_course(mcq)
            if not course:
                continue
            if not _nav_accessible(
                request,
                course,
                mcq.lesson if mcq.lesson_id else None,
                mcq.module if mcq.module_id else None,
            ):
                continue
            accessible.append(mcq)

        serializer = QuizPublicSerializer(
            accessible, many=True, context={"request": request}
        )
        return Response(
            {"message": "MCQs retrieved successfully", "data": serializer.data},
            status=status.HTTP_200_OK,
        )


def _get_cq_course(cq):
    if cq.lesson_id:
        lesson = getattr(cq, "lesson", None)
        module = getattr(lesson, "module", None) if lesson else None
        return getattr(module, "course", None) if module else None
    if cq.module_id:
        module = getattr(cq, "module", None)
        return getattr(module, "course", None) if module else None
    return None


class StudentCQListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.content.models import CourseCQ
        from apps.student_dashboard.serializers import StudentCourseCQSerializer
        from django.db import models

        course_slug = request.query_params.get("course_slug")
        cqs_query = CourseCQ.objects.filter(is_active=True)

        if course_slug:
            cqs_query = cqs_query.filter(
                models.Q(module__course__slug=course_slug) | models.Q(lesson__module__course__slug=course_slug)
            )

        cqs = (
            cqs_query
            .select_related("lesson", "module")
            .prefetch_related("questions")
            .order_by("module__course__name", "module__order", "lesson__order", "order")
        )

        accessible = []
        for cq in cqs:
            course = _get_cq_course(cq)
            if not course:
                continue
            if not _nav_accessible(
                request,
                course,
                cq.lesson if cq.lesson_id else None,
                cq.module if cq.module_id else None,
            ):
                continue
            accessible.append(cq)

        serializer = StudentCourseCQSerializer(accessible, many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class StudentMCQAttemptView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, quiz_id):
        mcq = (
            CourseMCQ.objects.filter(id=quiz_id, is_active=True)
            .prefetch_related("questions")
            .first()
        )
        if not mcq:
            return Response(
                {"message": "MCQ not found."}, status=status.HTTP_404_NOT_FOUND
            )

        course = _get_mcq_course(mcq)
        if not course:
            return Response(
                {"message": "MCQ is not linked to a valid course."},
                status=status.HTTP_404_NOT_FOUND,
            )

        has_access = _nav_accessible(
            request,
            course,
            mcq.lesson if mcq.lesson_id else None,
            mcq.module if mcq.module_id else None,
        )
        if not has_access:
            return Response(
                {"message": "You do not have access to this mcq."},
                status=status.HTTP_403_FORBIDDEN,
            )

        answers = request.data.get("answers") or {}
        if not isinstance(answers, dict):
            return Response(
                {"message": "answers must be an object mapping question ids to options."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        questions = list(mcq.questions.all())
        total = len(questions)
        correct = 0
        review = []
        for question in questions:
            selected = (str(answers.get(str(question.id)) or answers.get(question.id) or "")).upper()
            is_correct = selected == question.correct_option
            if is_correct:
                correct += 1
            review.append(
                {
                    "id": question.id,
                    "question": question.question,
                    "selected_option": selected,
                    "correct_option": question.correct_option,
                    "is_correct": is_correct,
                    "explanation": question.explanation,
                    "explanation_image": (
                        request.build_absolute_uri(question.explanation_image.url)
                        if question.explanation_image
                        else None
                    ),
                    "explanation_note": question.explanation_note,
                    "explanation_video_url": question.explanation_video_url,
                    "options": question.get_options(),
                }
            )

        score = round((correct / total) * 100) if total else 0
        passed = score >= mcq.pass_score

        MCQAttempt.objects.create(user=request.user, mcq=mcq, score=score)

        return Response(
            {
                "message": "MCQ submitted successfully",
                "data": {
                    "score": score,
                    "correct": correct,
                    "total": total,
                    "passed": passed,
                    "pass_score": mcq.pass_score,
                    "review": review,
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


class StudentPaymentSubmissionListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        submissions = (
            PaymentSubmission.objects.filter(user=request.user)
            .select_related("course")
            .order_by("-submitted_at")
        )
        data = [
            {
                "id": s.id,
                "course_id": s.course_id,
                "course_name": s.course.name if s.course else None,
                "course_slug": s.course.slug if s.course else None,
                "payment_method": s.payment_method,
                "transaction_id": s.transaction_id,
                "bkash_phone_number": s.bkash_phone_number,
                "note": s.note,
                "status": s.status,
                "rejection_reason": s.rejection_reason,
                "submitted_at": s.submitted_at,
                "updated_at": s.updated_at,
            }
            for s in submissions
        ]
        return Response(
            {"message": "Payment submissions retrieved successfully", "data": data},
            status=status.HTTP_200_OK,
        )


class StudentPaymentSubmissionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_submission(self, request, submission_id):
        return PaymentSubmission.objects.filter(
            id=submission_id, user=request.user
        ).first()

    def put(self, request, submission_id):
        submission = self._get_submission(request, submission_id)
        if not submission:
            return Response(
                {"message": "Submission not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if submission.status != PaymentSubmissionStatus.PENDING:
            return Response(
                {"message": "Only pending submissions can be edited."},
                status=status.HTTP_400_BAD_REQUEST,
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

        submission.transaction_id = transaction_id
        submission.bkash_phone_number = bkash_phone_number
        submission.note = note
        if payment_method:
            submission.payment_method = payment_method
        submission.save(
            update_fields=[
                "transaction_id",
                "bkash_phone_number",
                "note",
                "payment_method",
                "updated_at",
            ]
        )
        return Response(
            {
                "message": "Submission updated successfully.",
                "data": {
                    "id": submission.id,
                    "status": submission.status,
                },
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request, submission_id):
        submission = self._get_submission(request, submission_id)
        if not submission:
            return Response(
                {"message": "Submission not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if submission.status != PaymentSubmissionStatus.PENDING:
            return Response(
                {"message": "Only pending submissions can be deleted."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        submission.delete()
        return Response(
            {"message": "Submission deleted successfully."},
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


import json
from apps.content.models import CourseCQ, CourseCQQuestion, CQAttempt, CQAttemptAttachment, CQQuestionAnswer
from django.db import models
from .serializers import StudentCourseCQSerializer, StudentCQAttemptSerializer, StudentMCQAttemptSerializer
from rest_framework.parsers import MultiPartParser, FormParser

from rest_framework import viewsets, status
from rest_framework.views import APIView
class StudentCourseCQViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StudentCourseCQSerializer
    permission_classes = []
    
    def get_queryset(self):
        user = self.request.user
        queryset = CourseCQ.objects.filter(is_active=True).select_related(
            "module__course", "lesson__module__course"
        ).prefetch_related("questions")

        course = self.request.query_params.get('course') or self.request.query_params.get('course_id')
        course_slug = self.request.query_params.get('course_slug')

        if course:
            queryset = queryset.filter(
                models.Q(module__course_id=course) | models.Q(lesson__module__course_id=course)
            )
        if course_slug:
            queryset = queryset.filter(
                models.Q(module__course__slug=course_slug) | models.Q(lesson__module__course__slug=course_slug)
            )

        accessible_module_ids = {
            module.id
            for module in Module.objects.select_related("course").all()
            if get_module_access(self.request.user, module)["is_accessible"]
        }
        return queryset.filter(
            models.Q(module_id__in=accessible_module_ids)
            | models.Q(lesson__module_id__in=accessible_module_ids)
        ).distinct()

class SubmitCQAttemptView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    
    def post(self, request, cq_id):
        try:
            cq = CourseCQ.objects.get(pk=cq_id, is_active=True)
        except CourseCQ.DoesNotExist:
            return Response({'error': 'CQ not found'}, status=status.HTTP_404_NOT_FOUND)
            
        submitted_answer = request.data.get('submitted_answer', '')
        attempt = CQAttempt.objects.create(
            user=request.user,
            cq=cq,
            submitted_answer=submitted_answer
        )
        
        # Parse per-question answers
        raw_answers = request.data.get('answers', None)
        answers_dict = {}
        if raw_answers:
            if isinstance(raw_answers, str):
                try:
                    answers_dict = json.loads(raw_answers)
                except Exception:
                    pass
            elif isinstance(raw_answers, dict):
                answers_dict = raw_answers

        # Also check for answer_<q_id> in request.data
        for key, value in request.data.items():
            if key.startswith('answer_'):
                try:
                    q_id = int(key.split('_', 1)[1])
                    answers_dict[q_id] = value
                except ValueError:
                    pass

        # Create CQQuestionAnswer records
        valid_questions = {q.id: q for q in cq.questions.all()}
        for q_id_raw, ans_text in answers_dict.items():
            try:
                q_id = int(q_id_raw)
            except ValueError:
                continue
            if q_id in valid_questions:
                CQQuestionAnswer.objects.create(
                    attempt=attempt,
                    question=valid_questions[q_id],
                    user=request.user,
                    submitted_answer=ans_text
                )

        # Process per-question attachments or general attachments
        for key in request.FILES:
            question_obj = None
            if key.startswith('files_') or key.startswith('file_'):
                try:
                    q_id = int(key.split('_', 1)[1])
                    if q_id in valid_questions:
                        question_obj = valid_questions[q_id]
                except ValueError:
                    pass

            for file_obj in request.FILES.getlist(key):
                CQAttemptAttachment.objects.create(attempt=attempt, question=question_obj, file=file_obj)
            
        return Response(StudentCQAttemptSerializer(attempt).data, status=status.HTTP_201_CREATED)

class StudentMyCQAttemptsViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StudentCQAttemptSerializer
    permission_classes = [IsAuthenticated]
    
    def get_queryset(self):
        return CQAttempt.objects.filter(user=self.request.user).prefetch_related('answers', 'attachments')

class StudentMyMCQAttemptsViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StudentMCQAttemptSerializer
    permission_classes = [IsAuthenticated]
    
    def get_queryset(self):
        return MCQAttempt.objects.filter(user=self.request.user)

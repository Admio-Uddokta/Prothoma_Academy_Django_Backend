from django.db import transaction
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError
from django.db.models import Prefetch, Q

from apps.courses.services import get_module_access, has_course_access
from apps.mcqs.models import (
    CQAttempt, CQQuestionAnswer, CourseCQ, CourseMCQ, MCQAttempt,
)
from apps.mcqs.serializers import StudentCQAttemptSerializer
from apps.mcqs.serializers import (
    CourseCQQuestionSerializer, CourseCQSerializer, CourseMCQCreateSerializer,
    CourseMCQListSerializer, CourseMCQQuestionCreateSerializer, CQAttemptSerializer,
)
from apps.mcqs.models import CourseCQQuestion, CourseMCQQuestion
from apps.courses.models import Course
from apps.lessons.models import Lesson, Module, ModuleVideoLecture
from apps.lessons.serializers import ModuleVideoLectureSerializer
from apps.student_dashboard.models import PointTransaction
from apps.student_dashboard.services.learning import (
    record_learning_activity,
    recompute_course_progress,
)


def _get_mcq_course(mcq):
    if mcq.lesson_id:
        lesson = getattr(mcq, "lesson", None)
        module = getattr(lesson, "module", None) if lesson else None
        return getattr(module, "course", None) if module else None
    if mcq.module_id:
        module = getattr(mcq, "module", None)
        return getattr(module, "course", None) if module else None
    return None


def _get_cq_course(cq):
    if cq.lesson_id:
        lesson = getattr(cq, "lesson", None)
        module = getattr(lesson, "module", None) if lesson else None
        return getattr(module, "course", None) if module else None
    if cq.module_id:
        module = getattr(cq, "module", None)
        return getattr(module, "course", None) if module else None
    return None


def _has_mcq_access(user, course, linked_lesson=None, linked_module=None):
    module = linked_module or (getattr(linked_lesson, "module", None) if linked_lesson else None)
    return has_course_access(user, course) if module is None else get_module_access(user, module)["is_accessible"]


class SubmitCQAttemptView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, cq_id):
        try:
            cq = CourseCQ.objects.get(pk=cq_id, is_active=True)
        except CourseCQ.DoesNotExist:
            return Response({"error": "CQ not found"}, status=status.HTTP_404_NOT_FOUND)

        valid_questions = {q.id: q for q in cq.questions.all()}
        if not valid_questions:
            return Response({"error": "This CQ has no questions"}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            first_attempt = (
                CQAttempt.objects.select_for_update()
                .filter(user=request.user, cq=cq, is_retake=False)
                .order_by("submitted_at", "id")
                .first()
            )
            is_retake = first_attempt is not None

            attempt = CQAttempt.objects.create(
                user=request.user,
                cq=cq,
                is_retake=is_retake,
            )

            # Collect per-question answers (text + file)
            # Expected form-data keys: answer_text_{question_id}, file_{question_id}
            answers_to_create = []
            for qid, question in valid_questions.items():
                answer_text = request.data.get(f"answer_text_{qid}", "")
                answer_file = request.FILES.get(f"file_{qid}", None)

                # Only create answer if student provided text or file
                if answer_text or answer_file:
                    answers_to_create.append(
                        CQQuestionAnswer(
                            attempt=attempt,
                            question=question,
                            submitted_text=answer_text,
                            submitted_file=answer_file,
                        )
                    )

            if answers_to_create:
                CQQuestionAnswer.objects.bulk_create(answers_to_create)

        record_learning_activity(
            request.user,
            cqs_submitted=1,
            activity_type=(
                PointTransaction.ActivityType.RETAKE_ATTEMPTED
                if is_retake else PointTransaction.ActivityType.CQ_SUBMITTED
            ),
            source_key=f"cq_attempt:{attempt.id}",
        )
        course = _get_cq_course(cq)
        if course:
            recompute_course_progress(request.user, course)

        return Response(
            StudentCQAttemptSerializer(attempt, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class SubmitMCQView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, mcq_id):
        mcq = (
            CourseMCQ.objects.filter(id=mcq_id, is_active=True)
            .select_related("lesson", "module")
            .prefetch_related("questions")
            .first()
        )
        if not mcq:
            return Response(
                {"message": "MCQ not found."}, status=status.HTTP_404_NOT_FOUND
            )

        # Only duration-enabled MCQs can be submitted through this endpoint
        if not (mcq.is_duration_enabled or mcq.mode == CourseMCQ.Mode.QUIZ):
            return Response(
                {"message": "This MCQ does not have duration enabled. Use the regular attempt endpoint."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        course = _get_mcq_course(mcq)
        if not course:
            return Response(
                {"message": "MCQ is not linked to a valid course."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if not _has_mcq_access(
            request.user,
            course,
            mcq.lesson if mcq.lesson_id else None,
            mcq.module if mcq.module_id else None,
        ):
            return Response(
                {"message": "You do not have access to this MCQ."},
                status=status.HTTP_403_FORBIDDEN,
            )

        answers = request.data.get("answers") or {}
        if not isinstance(answers, dict):
            return Response(
                {"message": "answers must be an object mapping question ids to options."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        questions = list(mcq.questions.all())
        correct = 0
        review = []
        for question in questions:
            selected = str(
                answers.get(str(question.id)) or answers.get(question.id) or ""
            ).upper()
            is_correct = selected == question.correct_option
            correct += is_correct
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
                    "explanation_audio": (
                        request.build_absolute_uri(question.explanation_audio.url)
                        if question.explanation_audio else None
                    ),
                    "options": {
                        "A": question.option_a,
                        "B": question.option_b,
                        "C": question.option_c,
                        "D": question.option_d,
                    },
                }
            )

        total = len(questions)
        score = round((correct / total) * 100) if total else 0

        with transaction.atomic():
            first_attempt = (
                MCQAttempt.objects.select_for_update()
                .filter(user=request.user, mcq=mcq, is_retake=False)
                .order_by("submitted_at", "id")
                .first()
            )
            is_retake = first_attempt is not None
            official_score = first_attempt.score if first_attempt else score

            attempt = MCQAttempt.objects.create(
                user=request.user,
                mcq=mcq,
                score=official_score,
                is_retake=is_retake,
            )

            # Mark the MCQ as submitted
            if not mcq.is_submitted:
                mcq.is_submitted = True
                mcq.save(update_fields=["is_submitted"])

        record_learning_activity(
            request.user,
            mcqs_attempted=1,
            activity_type=(
                PointTransaction.ActivityType.RETAKE_ATTEMPTED
                if is_retake
                else PointTransaction.ActivityType.MCQ_ATTEMPTED
            ),
            source_key=f"mcq_attempt:{attempt.id}",
        )
        recompute_course_progress(request.user, course)

        return Response(
            {
                "message": "MCQ submitted successfully",
                "data": {
                    "score": official_score,
                    "calculated_score": score,
                    "is_retake": is_retake,
                    "correct": correct,
                    "total": total,
                    "passed": official_score >= mcq.pass_score,
                    "pass_score": mcq.pass_score,
                    "is_submitted": mcq.is_submitted,
                    "review": review,
                },
            },
            status=status.HTTP_200_OK,
        )


class MCQListView(APIView):
    """
    Single view backing mcq-list / mcq-detail / create-mcq / update-mcq / delete-mcq.

    GET    -> list (optionally filtered by course_id/module_id/lesson_id), or a single
              mcq when mcq_id is given
    POST   -> create a mcq (module_id/lesson_id may come from query params or the body)
    PATCH  -> mcq_id query param required, partial update
    DELETE -> mcq_id query param required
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
                | Q(lesson__module__course__teachers=profile)
                | Q(module__course__teacher=profile)
                | Q(module__course__teachers=profile)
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
        mcq_id = request.query_params.get("mcq_id")

        queryset = self._base_queryset(profile, user=user)

        if mcq_id:
            try:
                mcq = queryset.get(id=mcq_id)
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

        mcq_id = request.query_params.get("mcq_id")
        if not mcq_id:
            return Response(
                {"mcq_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            mcq = self._base_queryset(profile, user=user).get(id=mcq_id)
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

        mcq_id = request.query_params.get("mcq_id")
        if not mcq_id:
            return Response(
                {"mcq_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            mcq = self._base_queryset(profile, user=user).get(id=mcq_id)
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
                Q(module__course__teachers__user=user) |
                Q(lesson__module__course__teacher__user=user) |
                Q(lesson__module__course__teachers__user=user) |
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
            Q(cq__module__course__teacher__user=user)
            | Q(cq__module__course__teachers__user=user)
            | Q(cq__lesson__module__course__teacher__user=user)
            | Q(cq__lesson__module__course__teachers__user=user)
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
            return CQAttempt.objects.all().prefetch_related('answers__question').distinct()
        return CQAttempt.objects.filter(
            Q(cq__module__course__teacher__user=user)
            | Q(cq__module__course__teachers__user=user)
            | Q(cq__lesson__module__course__teacher__user=user)
            | Q(cq__lesson__module__course__teachers__user=user)
        ).prefetch_related('answers__question').distinct()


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
                    (Q(cq__module__course__teacher__user=request.user) |
                     Q(cq__module__course__teachers__user=request.user)), pk=pk
                )
            except CQAttempt.DoesNotExist:
                try:
                    attempt = CQAttempt.objects.get(
                        (Q(cq__lesson__module__course__teacher__user=request.user) |
                         Q(cq__lesson__module__course__teachers__user=request.user)), pk=pk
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
            attempt.total_marks = score
            attempt.feedback = feedback
            attempt.status = CQAttempt.StatusChoices.GRADED
            attempt.save()
            return Response(CQAttemptSerializer(attempt).data)
        return Response({'error': 'Score is required'}, status=status.HTTP_400_BAD_REQUEST)

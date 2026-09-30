import json

from django.db import models, transaction
from rest_framework import status, viewsets
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.content.services import get_module_access, has_course_access
from apps.lessons.models import Module
from apps.mcqs.models import (
    CQAttempt, CQAttemptAttachment, CQQuestionAnswer, CourseCQ, CourseMCQ, MCQAttempt,
)
from apps.mcqs.serializers import (
    MCQPublicSerializer, StudentCQAttemptSerializer, StudentCourseCQSerializer,
    StudentMCQAttemptSerializer,
)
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


# class StudentMCQDetailView(APIView):
#     def get(self, request, mcq_id):
#         mcq = (CourseMCQ.objects.filter(id=mcq_id, is_active=True).select_related("lesson", "module").prefetch_related("questions").first())
#         if not mcq:
#             return Response({"message": "MCQ not found."}, status=status.HTTP_404_NOT_FOUND)
#         course = _get_mcq_course(mcq)
#         if not course:
#             return Response({"message": "MCQ is not linked to a valid course."}, status=status.HTTP_404_NOT_FOUND)
#         if not _has_mcq_access(request.user, course, mcq.lesson if mcq.lesson_id else None, mcq.module if mcq.module_id else None):
#             return Response({"message": "You do not have access to this mcq."}, status=status.HTTP_403_FORBIDDEN)
#         return Response({"message": "MCQ retrieved successfully", "data": MCQPublicSerializer(mcq, context={"request": request}).data}, status=status.HTTP_200_OK)


# class StudentMCQListView(APIView):
#     def get(self, request):
#         course_slug = request.query_params.get("course_slug")
#         queryset = CourseMCQ.objects.filter(is_active=True)
#         if course_slug:
#             queryset = queryset.filter(models.Q(module__course__slug=course_slug) | models.Q(lesson__module__course__slug=course_slug))
#         mcqs = queryset.select_related("lesson", "module").prefetch_related("questions").order_by("module__course__name", "module__order", "lesson__order", "order")
#         accessible = [mcq for mcq in mcqs if (course := _get_mcq_course(mcq)) and _has_mcq_access(request.user, course, mcq.lesson if mcq.lesson_id else None, mcq.module if mcq.module_id else None)]
#         return Response({"message": "MCQs retrieved successfully", "data": MCQPublicSerializer(accessible, many=True, context={"request": request}).data}, status=status.HTTP_200_OK)


class StudentCQListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        course_slug = request.query_params.get("course_slug")
        queryset = CourseCQ.objects.filter(is_active=True)
        if course_slug:
            queryset = queryset.filter(models.Q(module__course__slug=course_slug) | models.Q(lesson__module__course__slug=course_slug))
        cqs = queryset.select_related("lesson", "module").prefetch_related("questions").order_by("module__course__name", "module__order", "lesson__order", "order")
        accessible = [cq for cq in cqs if (course := _get_cq_course(cq)) and _has_mcq_access(request.user, course, cq.lesson if cq.lesson_id else None, cq.module if cq.module_id else None)]
        return Response(StudentCourseCQSerializer(accessible, many=True, context={"request": request}).data, status=status.HTTP_200_OK)


class StudentMCQAttemptView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, mcq_id):
        mcq = CourseMCQ.objects.filter(id=mcq_id, is_active=True).prefetch_related("questions").first()
        if not mcq:
            return Response({"message": "MCQ not found."}, status=status.HTTP_404_NOT_FOUND)
        course = _get_mcq_course(mcq)
        if not course:
            return Response({"message": "MCQ is not linked to a valid course."}, status=status.HTTP_404_NOT_FOUND)
        if not _has_mcq_access(request.user, course, mcq.lesson if mcq.lesson_id else None, mcq.module if mcq.module_id else None):
            return Response({"message": "You do not have access to this mcq."}, status=status.HTTP_403_FORBIDDEN)
        answers = request.data.get("answers") or {}
        if not isinstance(answers, dict):
            return Response({"message": "answers must be an object mapping question ids to options."}, status=status.HTTP_400_BAD_REQUEST)
        questions = list(mcq.questions.all())
        correct = 0
        review = []
        for question in questions:
            selected = str(answers.get(str(question.id)) or answers.get(question.id) or "").upper()
            is_correct = selected == question.correct_option
            correct += is_correct
            review.append({"id": question.id, "question": question.question, "selected_option": selected, "correct_option": question.correct_option, "is_correct": is_correct, "explanation": question.explanation, "explanation_image": request.build_absolute_uri(question.explanation_image.url) if question.explanation_image else None, "explanation_note": question.explanation_note, "explanation_video_url": question.explanation_video_url, "options": question.get_options()})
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
            # The first exam score is the official score. Retake answers are
            # kept in the response review, but never replace that score.
            official_score = first_attempt.score if first_attempt else score
            attempt = MCQAttempt.objects.create(
                user=request.user,
                mcq=mcq,
                score=official_score,
                is_retake=is_retake,
            )
        record_learning_activity(
            request.user,
            mcqs_attempted=1,
            activity_type=(
                PointTransaction.ActivityType.RETAKE_ATTEMPTED
                if is_retake else PointTransaction.ActivityType.MCQ_ATTEMPTED
            ),
            source_key=f"mcq_attempt:{attempt.id}",
        )
        recompute_course_progress(request.user, course)
        return Response({"message": "MCQ submitted successfully", "data": {"score": official_score, "calculated_score": score, "is_retake": is_retake, "correct": correct, "total": total, "passed": official_score >= mcq.pass_score, "pass_score": mcq.pass_score, "review": review}}, status=status.HTTP_200_OK)


class StudentCourseCQViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StudentCourseCQSerializer
    permission_classes = []

    def get_queryset(self):
        queryset = CourseCQ.objects.filter(is_active=True).select_related("module__course", "lesson__module__course").prefetch_related("questions")
        course = self.request.query_params.get("course") or self.request.query_params.get("course_id")
        course_slug = self.request.query_params.get("course_slug")
        if course:
            queryset = queryset.filter(models.Q(module__course_id=course) | models.Q(lesson__module__course_id=course))
        if course_slug:
            queryset = queryset.filter(models.Q(module__course__slug=course_slug) | models.Q(lesson__module__course__slug=course_slug))
        accessible_module_ids = {module.id for module in Module.objects.select_related("course") if get_module_access(self.request.user, module)["is_accessible"]}
        return queryset.filter(models.Q(module_id__in=accessible_module_ids) | models.Q(lesson__module_id__in=accessible_module_ids)).distinct()


class SubmitCQAttemptView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, cq_id):
        try:
            cq = CourseCQ.objects.get(pk=cq_id, is_active=True)
        except CourseCQ.DoesNotExist:
            return Response({"error": "CQ not found"}, status=status.HTTP_404_NOT_FOUND)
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
                submitted_answer=request.data.get("submitted_answer", ""),
                submitted_file=request.FILES.get("submitted_file", None),
                # CQ is graded later; a retake must not overwrite the first
                # attempt's grade, which stays on the first record.
                score=first_attempt.score if first_attempt else None,
                is_retake=is_retake,
            )
        raw_answers = request.data.get("answers")
        answers_dict = {}
        if raw_answers:
            if isinstance(raw_answers, str):
                try:
                    answers_dict = json.loads(raw_answers)
                except Exception:
                    pass
            elif isinstance(raw_answers, dict):
                answers_dict = raw_answers
        for key, value in request.data.items():
            if key.startswith("answer_"):
                try:
                    answers_dict[int(key.split("_", 1)[1])] = value
                except ValueError:
                    pass
        valid_questions = {question.id: question for question in cq.questions.all()}
        for question_id, answer in answers_dict.items():
            try:
                question_id = int(question_id)
            except ValueError:
                continue
            if question_id in valid_questions:
                CQQuestionAnswer.objects.create(attempt=attempt, question=valid_questions[question_id], user=request.user, submitted_answer=answer)
        for key in request.FILES:
            question = None
            if key.startswith("files_") or key.startswith("file_"):
                try:
                    question = valid_questions.get(int(key.split("_", 1)[1]))
                except ValueError:
                    pass
            for file_obj in request.FILES.getlist(key):
                CQAttemptAttachment.objects.create(attempt=attempt, question=question, file=file_obj)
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
        return Response(StudentCQAttemptSerializer(attempt).data, status=status.HTTP_201_CREATED)


class StudentMyCQAttemptsViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StudentCQAttemptSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return CQAttempt.objects.filter(user=self.request.user).prefetch_related("answers", "attachments")


class StudentMyMCQAttemptsViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StudentMCQAttemptSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return MCQAttempt.objects.filter(user=self.request.user)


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
        if not mcq.is_duration_enabled:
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
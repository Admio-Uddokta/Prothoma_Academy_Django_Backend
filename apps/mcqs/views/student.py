from django.db import transaction
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_management.common import get_object_or_404_response
from apps.courses.services import get_module_access, has_course_access
from apps.mcqs.models import CQAttempt, CQQuestionAnswer, CourseCQ, CourseMCQ, MCQAttempt
from apps.mcqs.serializers import StudentCQAttemptSerializer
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
            cq = CourseCQ.objects.get(pk=cq_id, is_published=True)
        except CourseCQ.DoesNotExist:
            return Response({"error": "CQ not found"}, status=status.HTTP_404_NOT_FOUND)

        valid_questions = {q.id: q for q in cq.questions.all()}
        if not valid_questions:
            return Response({"error": "This CQ has no questions"}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            first_submitted = (
                CQAttempt.objects.select_for_update()
                .filter(user=request.user, cq=cq, is_submitted=True, is_retake=False)
                .order_by("submitted_at", "id")
                .first()
            )
            is_retake = first_submitted is not None

            # If an unsubmitted placeholder attempt exists (e.g. from viewing practice CQ), reuse it
            unsubmitted_attempt = (
                CQAttempt.objects.select_for_update()
                .filter(user=request.user, cq=cq, is_submitted=False)
                .order_by("submitted_at", "id")
                .first()
            )

            if unsubmitted_attempt:
                attempt = unsubmitted_attempt
                attempt.is_submitted = True
                attempt.is_retake = is_retake
                attempt.status = CQAttempt.StatusChoices.PENDING
                attempt.answers.all().delete()
                attempt.save(update_fields=["is_submitted", "is_retake", "status"])
            else:
                attempt = CQAttempt.objects.create(
                    user=request.user,
                    cq=cq,
                    is_retake=is_retake,
                    is_submitted=True,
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
        mcq, err = get_object_or_404_response(
            CourseMCQ.objects.filter(is_published=True).select_related("lesson", "module").prefetch_related("questions"),
            "MCQ not found.",
            id=mcq_id,
        )
        if err:
            return err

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
                    "marks_obtained": int(is_correct),
                    "question_marks": 1,
                    "explanation": question.explanation,
                    "explanation_image": (
                        request.build_absolute_uri(question.explanation_image.url)
                        if question.explanation_image
                        else None
                    ),
                    "explanation_image_url": question.explanation_image_url,
                    "explanation_audio_url": question.explanation_audio_url,
                    "explanation_video": (
                        request.build_absolute_uri(question.explanation_video.url)
                        if question.explanation_video else None
                    ),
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
                .filter(user=request.user, mcq=mcq, is_submitted=True, is_retake=False)
                .order_by("submitted_at", "id")
                .first()
            )
            is_retake = first_attempt is not None
            official_score = first_attempt.score if first_attempt else score

            unsubmitted_attempt = (
                MCQAttempt.objects.select_for_update()
                .filter(user=request.user, mcq=mcq, is_submitted=False)
                .order_by("submitted_at", "id")
                .first()
            )

            answers_dict = {
                str(question.id): str(
                    answers.get(str(question.id)) or answers.get(question.id) or ""
                ).upper()
                for question in questions
            }

            if unsubmitted_attempt:
                attempt = unsubmitted_attempt
                attempt.score = score
                attempt.is_retake = is_retake
                attempt.is_submitted = True
                attempt.answers = answers_dict
                attempt.save(update_fields=["score", "is_retake", "is_submitted", "answers"])
            else:
                attempt = MCQAttempt.objects.create(
                    user=request.user,
                    mcq=mcq,
                    score=score,
                    is_retake=is_retake,
                    is_submitted=True,
                    answers=answers_dict,
                )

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
                    "score": score,
                    "calculated_score": score,
                    "official_score": official_score,
                    "is_retake": is_retake,
                    "correct": correct,
                    "total": total,
                    "passed": score >= mcq.pass_score,
                    "pass_score": mcq.pass_score,
                    "is_submitted": attempt.is_submitted,
                    "review": review,
                },
            },
            status=status.HTTP_200_OK,
        )


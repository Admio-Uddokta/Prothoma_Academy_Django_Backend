from datetime import datetime

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import viewsets
from rest_framework.exceptions import ValidationError
from django.db import transaction
from django.db.models import Prefetch, Q
from django.http import QueryDict
from django.shortcuts import get_object_or_404

from apps.mcqs.models import CQAttempt, CQQuestionAnswer, CourseCQ, CourseMCQ
from apps.mcqs.serializers import (
    CourseCQQuestionSerializer, CourseCQSerializer, CourseMCQCreateSerializer,
    CourseMCQListSerializer, CourseMCQQuestionCreateSerializer,
    CourseMCQQuestionSerializer, CQAttemptSerializer,
)
from apps.mcqs.models import CourseCQQuestion, CourseMCQQuestion
from apps.access_management.common import (
    get_object_or_404_response,
    save_serializer_or_400,
)
from apps.teacher_dashboard.utils import _copy_request_data, get_teacher_profile_or_404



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
        profile, err = get_teacher_profile_or_404(request)
        if err:
            return err
        user = request.user

        mcq_id = request.query_params.get("mcq_id")

        queryset = self._base_queryset(profile, user=user)

        if mcq_id:
            mcq, err = get_object_or_404_response(queryset, "MCQ not found.", id=mcq_id)
            if err:
                return err

            serializer = CourseMCQListSerializer(mcq, context={"request": request})
            return Response(
                {"message": "MCQ retrieved successfully", "data": serializer.data},
                status=status.HTTP_200_OK,
            )

        serializer = CourseMCQListSerializer(
            queryset.order_by("order", "-created_at"), many=True, context={"request": request}
        )

        return Response(
            {"message": "MCQ list retrieved successfully", "data": serializer.data},
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        profile, err = get_teacher_profile_or_404(request)
        if err:
            return err
        user = request.user

        payload = _copy_request_data(request.data)

        # Allow module_id/lesson_id to be supplied as query params too,
        # mirroring the lesson-creation flow (?module_id=...).
        module_id = request.query_params.get("module_id")
        if module_id and not payload.get("module"):
            payload["module"] = module_id

        serializer = CourseMCQCreateSerializer(data=payload, context={"request": request})
        return save_serializer_or_400(
            serializer,
            "MCQ created successfully",
            read_serializer_cls=CourseMCQListSerializer,
            status_code=status.HTTP_201_CREATED,
            context={"request": request},
        )

    def patch(self, request):
        profile, err = get_teacher_profile_or_404(request)
        if err:
            return err
        user = request.user

        mcq_id = request.query_params.get("mcq_id")
        if not mcq_id:
            return Response(
                {"mcq_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        mcq, err = get_object_or_404_response(self._base_queryset(profile, user=user), "MCQ not found.", id=mcq_id)
        if err:
            return err

        serializer = CourseMCQCreateSerializer(
            mcq, data=request.data, partial=True, context={"request": request}
        )
        return save_serializer_or_400(
            serializer,
            "MCQ updated successfully",
            read_serializer_cls=CourseMCQListSerializer,
            status_code=status.HTTP_200_OK,
            context={"request": request},
        )

    def delete(self, request):
        profile, err = get_teacher_profile_or_404(request)
        if err:
            return err
        user = request.user

        mcq_id = request.query_params.get("mcq_id")
        if not mcq_id:
            return Response(
                {"mcq_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        mcq, err = get_object_or_404_response(self._base_queryset(profile, user=user), "MCQ not found.", id=mcq_id)
        if err:
            return err

        title = mcq.title
        mcq.delete()

        return Response(
            {"message": f'{title} deleted successfully'},
            status=status.HTTP_200_OK,
        )


#======================================#
#       Course CQ Views                #
#======================================#
class CourseCQAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get_queryset(self, request):
        user = request.user
        if user.is_staff:
            queryset = CourseCQ.objects.all().prefetch_related('questions').distinct()
        else:
            queryset = CourseCQ.objects.filter(
                Q(module__course__teacher__user=user) |
                Q(module__course__teachers__user=user) |
                (Q(module__course__enrollments__user=user) & Q(is_published=True))
            ).prefetch_related('questions').distinct()

        course = request.query_params.get('course') or request.query_params.get('course_id')
        course_slug = request.query_params.get('course_slug')
        module = request.query_params.get('module') or request.query_params.get('module_id')

        if course:
            queryset = queryset.filter(module__course_id=course)
        if course_slug:
            queryset = queryset.filter(module__course__slug=course_slug)
        if module:
            queryset = queryset.filter(module_id=module)

        return queryset

    def get(self, request):
        cq_id = request.query_params.get('cq_id')
        queryset = self.get_queryset(request)
        if cq_id is not None:
            cq = get_object_or_404(queryset, pk=cq_id)
            data = CourseCQSerializer(cq, context={"request": request}).data
            return Response({"message": "CQ retrieved successfully", "data": data})

        serializer = CourseCQSerializer(queryset, many=True, context={"request": request})
        return Response({"message": "CQ list retrieved successfully", "data": serializer.data})

    def post(self, request):
        payload = _copy_request_data(request.data)
        module_id = request.query_params.get("module_id")
        if module_id and not payload.get("module"):
            payload["module"] = module_id

        serializer = CourseCQSerializer(data=payload, context={"request": request})
        return save_serializer_or_400(
            serializer,
            "CQ created successfully",
            read_serializer_cls=CourseCQSerializer,
            status_code=status.HTTP_201_CREATED,
            context={"request": request},
        )

    def _update(self, request, pk, partial):
        cq = get_object_or_404(self.get_queryset(request), pk=pk)
        serializer = CourseCQSerializer(
            cq, data=request.data, partial=partial, context={"request": request}
        )
        return save_serializer_or_400(
            serializer,
            "CQ updated successfully",
            read_serializer_cls=CourseCQSerializer,
            status_code=status.HTTP_200_OK,
            context={"request": request},
        )

    def put(self, request, pk):
        return self._update(request, pk, partial=False)

    def patch(self, request):
        cq_id = request.query_params.get('cq_id')
        if not cq_id:
            return Response(
                {"cq_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return self._update(request, cq_id, partial=True)

    def delete(self, request):
        cq_id = request.query_params.get('cq_id')
        if not cq_id:
            return Response(
                {"cq_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        cq = get_object_or_404(self.get_queryset(request), pk=cq_id)
        title = cq.title
        cq.delete()
        return Response(
            {"message": f"{title} deleted successfully", "data": None},
            status=status.HTTP_200_OK,
        )


#======================================#
#       Course CQ Question Views       #
#======================================#
class CourseCQQuestionView(APIView):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_staff:
            return CourseCQQuestion.objects.all().distinct()
        return CourseCQQuestion.objects.filter(
            Q(cq__module__course__teacher__user=user)
            | Q(cq__module__course__teachers__user=user)
        ).distinct()

    def get(self, request):
        queryset = self.get_queryset()
        question_id = request.query_params.get("question_id")
        if question_id:
            question = get_object_or_404(queryset, pk=question_id)
            return Response({
                "message": "Question fetched successfully",
                "data": CourseCQQuestionSerializer(question, context={"request": request}).data,
            })

        serializer = CourseCQQuestionSerializer(queryset, many=True, context={"request": request})
        return Response({"message": "Questions fetched successfully", "data": serializer.data})

    def post(self, request):
        cq_id = request.query_params.get("cq_id")
        if not cq_id:
            return Response(
                {
                    "message": "cq_id query parameter is required.",
                    "data": {"cq_id": "This query parameter is required."},
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        payload = _copy_request_data(request.data)
        payload["cq"] = cq_id
        serializer = CourseCQQuestionSerializer(data=payload, context={"request": request})
        if not serializer.is_valid():
            return Response(
                {"message": "Question validation failed", "data": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        question = serializer.save()
        return Response(
            {
                "message": "Question created successfully",
                "data": CourseCQQuestionSerializer(question, context={"request": request}).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def put(self, request):
        return self._update(request, partial=False)

    def patch(self, request):
        return self._update(request, partial=True)

    def _update(self, request, partial):
        question_id = request.query_params.get("question_id")
        if not question_id:
            return Response(
                {
                    "message": "question_id query parameter is required.",
                    "data": {"question_id": "This query parameter is required."},
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        question = get_object_or_404(self.get_queryset(), pk=question_id)
        serializer = CourseCQQuestionSerializer(
            question, data=request.data, partial=partial, context={"request": request}
        )
        if not serializer.is_valid():
            return Response(
                {"message": "Question validation failed", "data": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        updated = serializer.save()
        return Response({
            "message": "Question updated successfully",
            "data": CourseCQQuestionSerializer(updated, context={"request": request}).data,
        })

    def delete(self, request):
        question_id = request.query_params.get("question_id")
        if not question_id:
            return Response(
                {
                    "message": "question_id query parameter is required.",
                    "data": {"question_id": "This query parameter is required."},
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        question = get_object_or_404(self.get_queryset(), pk=question_id)
        question.delete()
        return Response(
            {"message": "Question deleted successfully", "data": None},
            status=status.HTTP_200_OK,
        )


def _teacher_cq_attempt_queryset(user):
    queryset = CQAttempt.objects.filter(is_submitted=True).select_related(
        "user",
        "user__student_profile",
        "cq",
        "cq__module__course",
    ).prefetch_related(
        "answers__question"
    )
    if user.is_staff:
        return queryset.distinct()
    return queryset.filter(
        Q(cq__module__course__teacher__user=user)
        | Q(cq__module__course__teachers__user=user)
    ).distinct()


class TeacherCQAttemptViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = CQAttemptSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = _teacher_cq_attempt_queryset(self.request.user)

        submission_status = (self.request.query_params.get("status") or "").strip().lower()
        if submission_status and submission_status != "all":
            valid_statuses = {choice[0] for choice in CQAttempt.StatusChoices.choices}
            if submission_status not in valid_statuses:
                raise ValidationError({
                    "status": f"Use one of: {', '.join(sorted(valid_statuses))}, all."
                })
            queryset = queryset.filter(status=submission_status)

        def parse_submission_date(parameter):
            raw_value = (self.request.query_params.get(parameter) or "").strip()
            if not raw_value:
                return None
            try:
                parsed_date = datetime.strptime(raw_value, "%d-%m-%Y").date()
                if parsed_date.strftime("%d-%m-%Y") != raw_value:
                    raise ValueError
            except ValueError:
                raise ValidationError({
                    parameter: "Use DD-MM-YYYY format, for example 12-11-2026."
                })
            return parsed_date

        date = parse_submission_date("date")
        date_from = parse_submission_date("date_from")
        date_to = parse_submission_date("date_to")

        if date:
            queryset = queryset.filter(submitted_at__date=date)
        if date_from and date_to and date_from > date_to:
            raise ValidationError({"date_to": "date_to must be on or after date_from."})
        if date_from:
            queryset = queryset.filter(submitted_at__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(submitted_at__date__lte=date_to)

        # CQs now belong to modules directly.
        id_filters = (
            ("course_id", "Course"),
            ("category_id", "Category"),
            ("subcategory_id", "Subcategory"),
        )
        parsed_ids = {}
        for parameter, label in id_filters:
            raw_value = (self.request.query_params.get(parameter) or "").strip()
            if not raw_value or raw_value.lower() == "all":
                continue
            try:
                parsed_id = int(raw_value)
                if parsed_id < 1:
                    raise ValueError
            except (TypeError, ValueError):
                raise ValidationError({parameter: f"Provide a valid {label.lower()} ID."})
            parsed_ids[parameter] = parsed_id

        if "course_id" in parsed_ids:
            queryset = queryset.filter(cq__module__course_id=parsed_ids["course_id"])

        if "category_id" in parsed_ids:
            queryset = queryset.filter(
                cq__module__course__subcategory__category_id=parsed_ids["category_id"]
            )

        if "subcategory_id" in parsed_ids:
            queryset = queryset.filter(
                cq__module__course__subcategory_id=parsed_ids["subcategory_id"]
            )

        search = (
            self.request.query_params.get("search")
            or self.request.query_params.get("q")
            or ""
        ).strip()
        if search:
            search_filter = (
                Q(user__student_profile__full_name__icontains=search)
                | Q(user__teacher_profile__full_name__icontains=search)
                | Q(user__email__icontains=search)
                | Q(user__phone_number__icontains=search)
                | Q(cq__title__icontains=search)
                | Q(cq__module__title__icontains=search)
                | Q(cq__module__course__name__icontains=search)
            )
            if search.isdigit():
                search_id = int(search)
                search_filter |= (
                    Q(id=search_id)
                    | Q(user_id=search_id)
                    | Q(cq_id=search_id)
                    | Q(cq__module_id=search_id)
                    | Q(cq__module__course_id=search_id)
                )
            queryset = queryset.filter(search_filter)

        return queryset.order_by("-submitted_at", "-id").distinct()

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        attempts = list(queryset)
        serialized_attempts = self.get_serializer(attempts, many=True).data

        courses = {}
        for attempt, attempt_data in zip(attempts, serialized_attempts):
            cq = attempt.cq
            module = cq.module if cq.module_id else None
            course = module.course if module and module.course_id else None

            course_id = course.id if course else None
            module_id = module.id if module else None
            course_group = courses.setdefault(course_id, {
                "course_id": course_id,
                "course_name": course.name if course else None,
                "modules": [],
                "_modules_by_id": {},
            })
            module_group = course_group["_modules_by_id"].get(module_id)
            if module_group is None:
                module_group = {
                    "module_id": module_id,
                    "module_name": module.title if module else None,
                    "module_order": module.order if module else 0,
                    "cqs": [],
                    "_cqs_by_id": {},
                }
                course_group["_modules_by_id"][module_id] = module_group

            cq_group = module_group["_cqs_by_id"].get(cq.id)
            if cq_group is None:
                cq_group = {
                    "cq_id": cq.id,
                    "cq_name": cq.title,
                    "cq_order": cq.order,
                    "mode": cq.mode,
                    "students": [],
                }
                module_group["_cqs_by_id"][cq.id] = cq_group

            cq_group["students"].append({
                "attempt_id": attempt_data["id"],
                "student_id": attempt_data["user"],
                "full_name": attempt_data["user_full_name"],
                "profile_image": attempt_data["user_profile_image"],
                "email": attempt_data["user_email"],
                "status": attempt_data["status"],
                "is_retake": attempt_data["is_retake"],
                "submitted_at": attempt_data["submitted_at"],
                "total_marks": attempt_data["total_marks"],
                "feedback": attempt_data["feedback"],
                "answers": attempt_data["answers"],
            })

        grouped_data = []
        for course_group in courses.values():
            module_groups = list(course_group.pop("_modules_by_id").values())
            for module_group in module_groups:
                cqs = list(module_group.pop("_cqs_by_id").values())
                for cq in cqs:
                    # Sort students by newest submission first
                    cq["students"].sort(
                        key=lambda s: (s.get("submitted_at") or "", s.get("attempt_id") or 0),
                        reverse=True,
                    )
                    cq["_latest_submitted_at"] = (
                        cq["students"][0]["submitted_at"] if cq["students"] else ""
                    )

                # Secondary: order by cq_order, cq_id; Primary: newest submission first
                cqs.sort(key=lambda item: (item.get("cq_order") or 0, item.get("cq_id") or 0))
                cqs.sort(key=lambda item: item.get("_latest_submitted_at") or "", reverse=True)
                module_group["cqs"] = cqs
                module_group["_latest_submitted_at"] = (
                    cqs[0]["_latest_submitted_at"] if cqs else ""
                )

            # Secondary: order by module_order; Primary: newest submission first
            module_groups.sort(key=lambda item: (item.get("module_order") or 0, item.get("module_id") or 0))
            module_groups.sort(key=lambda item: item.get("_latest_submitted_at") or "", reverse=True)
            course_group["modules"] = module_groups
            course_group["_latest_submitted_at"] = (
                module_groups[0]["_latest_submitted_at"] if module_groups else ""
            )
            grouped_data.append(course_group)

        # Secondary: alphabetical course name; Primary: newest submission first
        grouped_data.sort(key=lambda item: ((item.get("course_name") or "").casefold(), item.get("course_id") or 0))
        grouped_data.sort(key=lambda item: item.get("_latest_submitted_at") or "", reverse=True)

        # Clean up internal helper fields before returning
        for course_item in grouped_data:
            course_item.pop("_latest_submitted_at", None)
            for module_item in course_item.get("modules", []):
                module_item.pop("_latest_submitted_at", None)
                for cq_item in module_item.get("cqs", []):
                    cq_item.pop("_latest_submitted_at", None)

        return Response({
            "message": "CQ attempts fetched successfully",
            "data": grouped_data,
        })

    def retrieve(self, request, *args, **kwargs):
        attempt = self.get_object()
        serializer = self.get_serializer(attempt)
        return Response({
            "message": "CQ attempt fetched successfully",
            "data": serializer.data,
        })


class GradeCQAttemptView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        attempt = get_object_or_404(_teacher_cq_attempt_queryset(request.user), pk=pk)
        is_retake = attempt.is_retake
        is_practice = attempt.cq.mode == CourseCQ.Mode.PRACTICE
        can_grade_marks = (not is_retake) or is_practice

        attempt_feedback = request.data.get("feedback", attempt.feedback)
        if not isinstance(attempt_feedback, str):
            return Response(
                {"message": "Attempt feedback must be text.", "data": None},
                status=status.HTTP_400_BAD_REQUEST,
            )

        answer_updates = request.data.get("answers")
        if answer_updates is None:
            answer_id = request.data.get("answer_id")
            if answer_id is None:
                if "feedback" not in request.data and "status" not in request.data:
                    return Response(
                        {"message": "Provide feedback, answer_id, or an answers list.", "data": None},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                answer_updates = []
            else:
                answer_update = {"answer_id": answer_id}
                if can_grade_marks:
                    answer_update["marks_obtained"] = request.data.get("marks_obtained")
                if "answer_feedback" in request.data:
                    answer_update["feedback"] = request.data.get("answer_feedback")
                answer_updates = [answer_update]

        if not isinstance(answer_updates, list) or (not answer_updates and "feedback" not in request.data and "status" not in request.data):
            return Response(
                {"message": "answers must be a list with at least one item unless updating attempt feedback only.", "data": None},
                status=status.HTTP_400_BAD_REQUEST,
            )

        answer_queryset = {
            answer.id: answer
            for answer in attempt.answers.select_related("question").all()
        }
        validated_updates = []
        seen_answer_ids = set()
        for item in answer_updates:
            if not isinstance(item, dict):
                return Response(
                    {"message": "Each answer update must be an object.", "data": None},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            raw_answer_id = item.get("answer_id", item.get("id"))
            try:
                answer_id = int(raw_answer_id)
            except (TypeError, ValueError):
                answer_id = None
            answer = answer_queryset.get(answer_id)
            if answer is None:
                return Response(
                    {"message": f"Answer {answer_id} was not found in this attempt.", "data": None},
                    status=status.HTTP_404_NOT_FOUND,
                )
            if answer.id in seen_answer_ids:
                return Response(
                    {"message": f"Answer {answer.id} was provided more than once.", "data": None},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            seen_answer_ids.add(answer.id)

            marks_obtained = None
            if can_grade_marks:
                raw_marks = item.get("marks_obtained")
                if raw_marks is not None:
                    try:
                        if isinstance(raw_marks, bool):
                            raise ValueError
                        marks_obtained = int(raw_marks)
                    except (TypeError, ValueError):
                        return Response(
                            {
                                "message": f"A valid marks_obtained value is required for answer {answer.id}.",
                                "data": None,
                            },
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    if marks_obtained < 0 or marks_obtained > answer.question.marks:
                        return Response(
                            {
                                "message": f"Marks for answer {answer.id} must be between 0 and {answer.question.marks}.",
                                "data": None,
                            },
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                elif "feedback" not in item:
                    return Response(
                        {
                            "message": f"Provide marks_obtained or feedback for answer {answer.id}.",
                            "data": None,
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            elif "feedback" not in item:
                return Response(
                    {"message": f"Feedback is required for answer {answer.id} on a retake.", "data": None},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            feedback = item.get("feedback", answer.feedback)
            if not isinstance(feedback, str):
                return Response(
                    {"message": f"Feedback for answer {answer.id} must be text.", "data": None},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            validated_updates.append((answer, marks_obtained, feedback))

        with transaction.atomic():
            for answer, marks_obtained, feedback in validated_updates:
                answer.feedback = feedback
                answer.is_graded = True
                if can_grade_marks and marks_obtained is not None:
                    answer.marks_obtained = marks_obtained
                    answer.save(update_fields=["marks_obtained", "feedback", "is_graded"])
                else:
                    answer.save(update_fields=["feedback", "is_graded"])

            attempt.feedback = attempt_feedback

            answer_states = list(
                CQQuestionAnswer.objects.filter(attempt_id=attempt.pk)
                .values_list("marks_obtained", "is_graded")
            )

            if can_grade_marks:
                attempt.total_marks = sum(
                    marks for marks, is_graded in answer_states if is_graded
                )

            requested_status = (request.data.get("status") or "").strip().lower()
            all_answers_graded = not answer_states or all(is_graded for _, is_graded in answer_states)

            if requested_status == CQAttempt.StatusChoices.GRADED or all_answers_graded or (is_retake and not is_practice):
                attempt.status = CQAttempt.StatusChoices.GRADED
            elif requested_status == CQAttempt.StatusChoices.PENDING:
                attempt.status = CQAttempt.StatusChoices.PENDING
            else:
                attempt.status = (
                    CQAttempt.StatusChoices.GRADED
                    if all_answers_graded
                    else CQAttempt.StatusChoices.PENDING
                )

            attempt.save(update_fields=["total_marks", "feedback", "status"])

        attempt.refresh_from_db()
        return Response({
            "message": "Retake feedback saved successfully" if (is_retake and not is_practice) else "Answer grading saved successfully",
            "data": CQAttemptSerializer(attempt, context={"request": request}).data,
        })


#====================================#
#        Mcq Questions View          #
#====================================#
class McqQuestionsView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_mcq(self, request, mcq_id):
        profile, err = get_teacher_profile_or_404(request)
        if err:
            return None, err
        user = request.user

        queryset = CourseMCQ.objects.all()
        if not user.is_staff:
            queryset = queryset.filter(
                Q(module__course__teacher=profile)
                | Q(module__course__teachers=profile)
                | Q(lesson__module__course__teacher=profile)
                | Q(lesson__module__course__teachers=profile)
            )
        return get_object_or_404_response(queryset, "MCQ not found.", pk=mcq_id)

    def get(self, request):
        mcq_id = request.query_params.get("mcq_id")
        mcq_question_id = request.query_params.get("mcq_question_id")

        if mcq_question_id is not None:
            question, err = get_object_or_404_response(
                CourseMCQQuestion.objects.select_related("mcq"),
                "MCQ question not found.",
                pk=mcq_question_id,
            )
            if err:
                return err
            if mcq_id is not None and str(question.mcq_id) != str(mcq_id):
                return Response(
                    {"message": "MCQ question not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            _, error = self._get_mcq(request, question.mcq_id)
            if error:
                return error
            return Response(
                {
                    "message": "MCQ question retrieved successfully",
                    "data": CourseMCQQuestionSerializer(
                        question, context={"request": request}
                    ).data,
                },
                status=status.HTTP_200_OK,
            )
        if mcq_id is None:
            return Response(
                {"message": "mcq_id or mcq_question_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        mcq, error = self._get_mcq(request, mcq_id)
        if error:
            return error
        questions = CourseMCQQuestion.objects.filter(mcq=mcq).order_by("order", "id")
        return Response(
            {
                "message": "MCQ questions retrieved successfully",
                "data": CourseMCQQuestionSerializer(
                    questions, many=True, context={"request": request}
                ).data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        mcq_id = request.query_params.get("mcq_id")
        if mcq_id is None:
            return Response(
                {"mcq_id": "This URL must include the parent MCQ id."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        mcq, error = self._get_mcq(request, mcq_id)
        if error:
            return error

        payload = _copy_request_data(request.data)
        payload["mcq"] = mcq.pk
        serializer = CourseMCQQuestionCreateSerializer(
            data=payload, context={"request": request}
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        question = serializer.save()
        return Response(
            {
                "message": "MCQ question created successfully",
                "data": CourseMCQQuestionSerializer(
                    question, context={"request": request}
                ).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def patch(self, request):
        mcq_question_id = (
            request.query_params.get("mcq_question_id")
            or request.query_params.get("question_id")
        )
        if mcq_question_id is None:
            return Response(
                {"mcq_question_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        question = (
            CourseMCQQuestion.objects.select_related("mcq")
            .filter(pk=mcq_question_id)
            .first()
        )
        if question is None:
            return Response(
                {"message": "MCQ question not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        mcq_id = request.query_params.get("mcq_id")
        if mcq_id is not None and str(question.mcq_id) != str(mcq_id):
            return Response(
                {"message": "MCQ question not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        _, error = self._get_mcq(request, question.mcq_id)
        if error:
            return error

        payload = _copy_request_data(request.data)
        # A question cannot be moved to another MCQ through this endpoint.
        payload["mcq"] = question.mcq_id
        serializer = CourseMCQQuestionCreateSerializer(
            question, data=payload, partial=True, context={"request": request}
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        question = serializer.save()
        return Response(
            {
                "message": "MCQ question updated successfully",
                "data": CourseMCQQuestionSerializer(
                    question, context={"request": request}
                ).data,
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request):
        mcq_question_id = (
            request.query_params.get("mcq_question_id")
            or request.query_params.get("question_id")
        )
        if mcq_question_id is None:
            return Response(
                {"mcq_question_id": "This query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        question = (
            CourseMCQQuestion.objects.select_related("mcq")
            .filter(pk=mcq_question_id)
            .first()
        )
        if question is None:
            return Response(
                {"message": "MCQ question not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        mcq_id = request.query_params.get("mcq_id")
        if mcq_id is not None and str(question.mcq_id) != str(mcq_id):
            return Response(
                {"message": "MCQ question not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        _, error = self._get_mcq(request, question.mcq_id)
        if error:
            return error
        question.delete()
        return Response(
            {"message": "MCQ question deleted successfully"},
            status=status.HTTP_200_OK,
        )

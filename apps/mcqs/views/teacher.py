from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import viewsets
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404

from apps.mcqs.models import CQAttempt, CourseCQ, CourseMCQ
from apps.mcqs.serializers import (
    CourseCQQuestionSerializer, CourseCQSerializer, CourseMCQCreateSerializer,
    CourseMCQListSerializer, CourseMCQQuestionCreateSerializer,
    CourseMCQQuestionSerializer, CQAttemptSerializer,
)
from apps.mcqs.models import CourseCQQuestion, CourseMCQQuestion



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

        # course_id = request.query_params.get("course_id")
        # module_id = request.query_params.get("module_id")
        # lesson_id = request.query_params.get("lesson_id")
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

            # The create serializer exposes `questions` as JSONField for writes;
            # on reads that attribute is a RelatedManager. Use the nested read
            # serializer so the relation is converted into question objects.
            serializer = CourseMCQListSerializer(mcq, context={"request": request})
            return Response(
                {"message": "MCQ retrieved successfully", "data": serializer.data},
                status=status.HTTP_200_OK,
            )

        # if course_id:
        #     queryset = queryset.filter(
        #         Q(lesson__module__course_id=course_id) | Q(module__course_id=course_id)
        #     )
        # if module_id:
        #     queryset = queryset.filter(
        #         Q(lesson__module_id=module_id) | Q(module_id=module_id)
        #     )
        # if lesson_id:
        #     queryset = queryset.filter(lesson_id=lesson_id)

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
        if module_id and not payload.get("module"):
            payload["module"] = module_id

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
                Q(lesson__module__course__teacher__user=user) |
                Q(lesson__module__course__teachers__user=user) |
                (
                    (Q(module__course__enrollments__user=user) | Q(lesson__module__course__enrollments__user=user)) &
                    Q(is_active=True)
                )
            ).prefetch_related('questions').distinct()

        course = request.query_params.get('course') or request.query_params.get('course_id')
        course_slug = request.query_params.get('course_slug')
        module = request.query_params.get('module') or request.query_params.get('module_id')
        lesson = request.query_params.get('lesson') or request.query_params.get('lesson_id')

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
        payload = request.data.copy()
        for field in ("module", "lesson"):
            query_value = request.query_params.get(f"{field}_id")
            if query_value and not payload.get(field):
                payload[field] = query_value

        serializer = CourseCQSerializer(data=payload, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        cq = serializer.save()
        return Response(
            {
                "message": "CQ created successfully",
                "data": CourseCQSerializer(cq, context={"request": request}).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def _update(self, request, pk, partial):
        cq = get_object_or_404(self.get_queryset(request), pk=pk)
        serializer = CourseCQSerializer(
            cq, data=request.data, partial=partial, context={"request": request}
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        updated = serializer.save()
        return Response(
            {
                "message": "CQ updated successfully",
                "data": CourseCQSerializer(updated, context={"request": request}).data,
            },
            status=status.HTTP_200_OK,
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
            | Q(cq__lesson__module__course__teacher__user=user)
            | Q(cq__lesson__module__course__teachers__user=user)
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

        payload = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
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


#====================================#
#        Mcq Questions View          #
#====================================#
class McqQuestionsView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_mcq(self, request, mcq_id):
        user = request.user
        profile = getattr(user, "teacher_profile", None)
        if not profile and not user.is_staff:
            return None, Response(
                {"message": "Teacher profile not found."}, status=status.HTTP_404_NOT_FOUND
            )

        queryset = CourseMCQ.objects.all()
        if not user.is_staff:
            queryset = queryset.filter(
                Q(module__course__teacher=profile)
                | Q(module__course__teachers=profile)
                | Q(lesson__module__course__teacher=profile)
                | Q(lesson__module__course__teachers=profile)
            )
        mcq = queryset.filter(pk=mcq_id).first()
        if mcq is None:
            return None, Response({"message": "MCQ not found."}, status=status.HTTP_404_NOT_FOUND)
        return mcq, None

    def get(self, request):
        mcq_id = request.query_params.get("mcq_id")
        mcq_question_id = request.query_params.get("mcq_question_id")

        if mcq_question_id is not None:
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

        payload = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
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

        payload = request.data.copy() if hasattr(request.data, "copy") else dict(request.data)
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

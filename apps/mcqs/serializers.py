from django.db import transaction
from apps.lessons.models import Lesson, Module
from apps.teacher_dashboard.models import TeacherProfile
from rest_framework import serializers
from django.db.models import Sum

from apps.mcqs.models import (
    CQAttempt,
    CQQuestionAnswer,
    CourseCQ,
    CourseCQQuestion,
    CourseMCQ,
    CourseMCQQuestion,
    MCQAttempt,
)


class MCQQuestionPublicSerializer(serializers.ModelSerializer):
    explanation_image = serializers.SerializerMethodField()
    explanation_audio = serializers.SerializerMethodField()
    explanation_video = serializers.SerializerMethodField()
    correct_option = serializers.SerializerMethodField()

    class Meta:
        model = CourseMCQQuestion
        fields = (
            "id", "question", "option_a", "option_b", "option_c", "option_d",
            "order", "explanation", "explanation_image", "explanation_image_url",
            "explanation_audio", "explanation_audio_url", "explanation_video",
            "explanation_video_url", "correct_option",
        )

    def get_explanation_image(self, obj):
        request = self.context.get("request")
        if obj.explanation_image and request:
            return request.build_absolute_uri(obj.explanation_image.url)
        return None

    def get_explanation_audio(self, obj):
        request = self.context.get("request")
        if obj.explanation_audio and request:
            return request.build_absolute_uri(obj.explanation_audio.url)
        return obj.explanation_audio.url if obj.explanation_audio else None

    def get_explanation_video(self, obj):
        request = self.context.get("request")
        if obj.explanation_video and request:
            return request.build_absolute_uri(obj.explanation_video.url)
        return obj.explanation_video.url if obj.explanation_video else None

    def get_correct_option(self, obj):
        """Return correct_option only when duration is disabled (no timed exam)."""
        if self.context.get("include_answers", False):
            return obj.correct_option
        return None


class MCQPublicSerializer(serializers.ModelSerializer):
    questions = serializers.SerializerMethodField()
    module_title = serializers.CharField(source="module.title", read_only=True, default=None)
    course_title = serializers.SerializerMethodField()
    question_count = serializers.IntegerField(source="questions.count", read_only=True, default=0)
    is_retake = serializers.SerializerMethodField()

    class Meta:
        model = CourseMCQ
        fields = (
            "id", "title", "mode", "pass_score", "order", "is_published",
            "module_title", "course_title", "question_count", "questions",
            "duration_minutes", "is_duration_enabled", "is_retake",
        )

    def get_questions(self, obj):
        """Forward include_answers context based on is_duration_enabled."""
        include_answers = not obj.is_duration_enabled
        context = {**self.context, "include_answers": include_answers}
        return MCQQuestionPublicSerializer(
            obj.questions.all(), many=True, context=context
        ).data

    def get_course_title(self, obj):
        if obj.module_id and obj.module:
            course = getattr(obj.module, "course", None)
            return getattr(course, "name", None) or getattr(course, "title", None) if course else None
        return None

    def get_is_retake(self, obj):
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            return MCQAttempt.objects.filter(user=request.user, mcq=obj, is_submitted=True).exists()
        return False


class StudentCourseCQQuestionSerializer(serializers.ModelSerializer):
    class Meta:
        model = CourseCQQuestion
        fields = ["id", "question", "order", "marks", "question_image", "question_image_url"]


class StudentCourseCQSerializer(serializers.ModelSerializer):
    questions = StudentCourseCQQuestionSerializer(many=True, read_only=True)
    is_retake = serializers.SerializerMethodField()

    class Meta:
        model = CourseCQ
        fields = ["id", "title", "mode", "pass_score", "header_text", "order", "questions", "duration_minutes", "is_duration_enabled", "is_retake"]

    def get_is_retake(self, obj):
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            return CQAttempt.objects.filter(user=request.user, cq=obj, is_submitted=True).exists()
        return False


class StudentCQQuestionAnswerSerializer(serializers.ModelSerializer):
    submitted_file = serializers.SerializerMethodField()
    question_marks = serializers.IntegerField(source="question.marks", read_only=True)

    class Meta:
        model = CQQuestionAnswer
        fields = [
            "id", "question", "question_marks", "submitted_text", "submitted_file",
            "marks_obtained", "feedback", "is_graded",
        ]

    def get_submitted_file(self, obj):
        request = self.context.get("request")
        if obj.submitted_file and request:
            return request.build_absolute_uri(obj.submitted_file.url)
        return None


class StudentCQAttemptSerializer(serializers.ModelSerializer):
    answers = StudentCQQuestionAnswerSerializer(many=True, read_only=True)

    class Meta:
        model = CQAttempt
        fields = ["id", "cq", "total_marks", "feedback", "status", "is_retake", "submitted_at", "answers"]
        read_only_fields = ["total_marks", "feedback", "status", "submitted_at"]


class StudentMCQAttemptSerializer(serializers.ModelSerializer):
    review = serializers.SerializerMethodField()
    calculated_score = serializers.SerializerMethodField()
    correct = serializers.SerializerMethodField()
    total = serializers.SerializerMethodField()
    passed = serializers.SerializerMethodField()
    pass_score = serializers.IntegerField(source="mcq.pass_score", read_only=True)
    is_submitted = serializers.BooleanField(read_only=True)

    class Meta:
        model = MCQAttempt
        fields = [
            "score", "calculated_score", "is_retake", "correct", "total",
            "passed", "pass_score", "is_submitted", "review",
        ]

    def _review(self, obj):
        selected = obj.answers or {}
        request = self.context.get("request")
        return [
            {
                "id": question.id,
                "question": question.question,
                "selected_option": selected.get(str(question.id), ""),
                "correct_option": question.correct_option,
                "is_correct": selected.get(str(question.id), "") == question.correct_option,
                "marks_obtained": int(selected.get(str(question.id), "") == question.correct_option),
                "question_marks": 1,
                "explanation": question.explanation,
                "explanation_image": (
                    request.build_absolute_uri(question.explanation_image.url)
                    if request and question.explanation_image else None
                ),
                "explanation_image_url": question.explanation_image_url,
                "explanation_audio_url": question.explanation_audio_url,
                "explanation_video": (
                    request.build_absolute_uri(question.explanation_video.url)
                    if request and question.explanation_video else None
                ),
                "explanation_video_url": question.explanation_video_url,
                "explanation_audio": (
                    request.build_absolute_uri(question.explanation_audio.url)
                    if request and question.explanation_audio else None
                ),
                "options": {
                    "A": question.option_a,
                    "B": question.option_b,
                    "C": question.option_c,
                    "D": question.option_d,
                },
            }
            for question in obj.mcq.questions.all()
        ]

    def get_review(self, obj):
        return self._review(obj)

    def get_correct(self, obj):
        return sum(answer["is_correct"] for answer in self._review(obj))

    def get_total(self, obj):
        return obj.mcq.questions.count()

    def get_calculated_score(self, obj):
        total = obj.mcq.questions.count()
        return round(self.get_correct(obj) * 100 / total) if total else 0

    def get_passed(self, obj):
        return obj.score >= obj.mcq.pass_score



class CourseMCQQuestionSerializer(serializers.ModelSerializer):
    """Read-only representation of a question, used when returning mcq detail."""
    image = serializers.SerializerMethodField()
    explanation_image = serializers.SerializerMethodField()
    explanation_audio = serializers.SerializerMethodField()
    explanation_video = serializers.SerializerMethodField()

    class Meta:
        model = CourseMCQQuestion
        fields = (
            "id",
            "question",
            "option_a",
            "option_b",
            "option_c",
            "option_d",
            "correct_option",
            "order",
            "image",
            "explanation",
            "explanation_image",
            "explanation_image_url",
            "explanation_audio_url",
            "explanation_video",
            "explanation_video_url",
            "explanation_audio",
        )

    def get_image(self, obj):
        if not obj.image:
            return ""
        request = self.context.get("request")
        url = obj.image.url
        if request is not None:
            return request.build_absolute_uri(url)
        return url

    def get_explanation_image(self, obj):
        if not obj.explanation_image:
            return ""
        request = self.context.get("request")
        url = obj.explanation_image.url
        if request is not None:
            return request.build_absolute_uri(url)
        return url

    def get_explanation_audio(self, obj):
        if not obj.explanation_audio:
            return None
        request = self.context.get("request")
        url = obj.explanation_audio.url
        return request.build_absolute_uri(url) if request else url

    def get_explanation_video(self, obj):
        if not obj.explanation_video:
            return None
        request = self.context.get("request")
        url = obj.explanation_video.url
        return request.build_absolute_uri(url) if request else url


def _sync_file_and_url_pairs(validated_data, pairs):
    """Clear stale uploaded files when a link URL is set, and vice versa."""
    for file_field, url_field in pairs:
        if validated_data.get(file_field):
            if url_field not in validated_data:
                validated_data[url_field] = ""
        elif validated_data.get(url_field) and file_field not in validated_data:
            validated_data[file_field] = None


class CourseMCQQuestionCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = CourseMCQQuestion
        fields = (
            "id",
            "mcq",
            "question",
            "option_a",
            "option_b",
            "option_c",
            "option_d",
            "correct_option",
            "order",
            "image",
            "explanation",
            "explanation_image",
            "explanation_image_url",
            "explanation_audio_url",
            "explanation_video",
            "explanation_video_url",
            "explanation_audio",
        )
        read_only_fields = ("id",)

    def update(self, instance, validated_data):
        _sync_file_and_url_pairs(
            validated_data,
            (
                ("explanation_image", "explanation_image_url"),
                ("explanation_audio", "explanation_audio_url"),
                ("explanation_video", "explanation_video_url"),
            ),
        )
        return super().update(instance, validated_data)

class CourseMCQListSerializer(serializers.ModelSerializer):
    """Read serializer — used for list, detail, and as the response after create/update."""

    questions = CourseMCQQuestionSerializer(many=True, read_only=True)
    module_title = serializers.CharField(
        source="module.title", read_only=True, default=None
    )
    course_title = serializers.SerializerMethodField()
    question_count = serializers.SerializerMethodField()
    attempts_count = serializers.SerializerMethodField()

    class Meta:
        model = CourseMCQ
        fields = (
            "id",
            "module",
            "module_title",
            "course_title",
            "title",
            "mode",
            "pass_score",
            "order",
            "is_published",
            "created_at",
            "question_count",
            "attempts_count",
            "questions",
            "duration_minutes",
            "is_duration_enabled",
        )

    def get_course_title(self, obj):
        if obj.module_id and obj.module:
            course = obj.module.course
            if course is not None:
                return getattr(course, "name", None) or getattr(course, "title", None)
        return None

    def get_question_count(self, obj):
        # obj.questions is prefetched in the view, so this doesn't re-hit the DB
        return len(obj.questions.all())

    def get_attempts_count(self, obj):
        return obj.attempts.count()


class CourseMCQCreateSerializer(serializers.ModelSerializer):
    """Write serializer for create/update, accepts nested questions as JSON."""

    questions = serializers.JSONField(required=False, default=list)

    class Meta:
        model = CourseMCQ
        fields = (
            "id",
            "module",
            "title",
            "mode",
            "pass_score",
            "order",
            "is_published",
            "duration_minutes",
            "is_duration_enabled",
            "questions",
        )
        read_only_fields = ("id",)

    # ---- ownership checks ----

    def _teacher_profile(self):
        request = self.context.get("request")
        return getattr(getattr(request, "user", None), "teacher_profile", None)

    def validate_module(self, value):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user and (user.is_staff or user.is_superuser):
            return value

        teacher_profile = self._teacher_profile()
        if teacher_profile and value and not (
            value.course.teachers.filter(pk=teacher_profile.pk).exists()
        ):
            raise serializers.ValidationError(
                "You can only attach mcqs to your own modules."
            )
        return value

    def validate_questions(self, value):
        if value in (None, ""):
            return []

        if not isinstance(value, list):
            raise serializers.ValidationError("questions must be a list of question objects.")

        required_fields = (
            "question",
            "option_a",
            "option_b",
            "option_c",
            "option_d",
            "correct_option",
        )

        for index, item in enumerate(value, start=1):
            if not isinstance(item, dict):
                raise serializers.ValidationError(f"Question #{index} must be an object.")
            if not isinstance(item.get("question"), str):
                raise serializers.ValidationError(f"Question #{index} question must be text or HTML string.")

            missing = [field for field in required_fields if not str(item.get(field, "")).strip()]
            if missing:
                raise serializers.ValidationError(
                    f"Question #{index} is missing: {', '.join(missing)}."
                )

            correct_option = str(item.get("correct_option")).strip().upper()
            if correct_option not in {"A", "B", "C", "D"}:
                raise serializers.ValidationError(
                    f"Question #{index} has an invalid correct_option; must be A, B, C, or D."
                )

            qid = item.get("id")
            if qid is not None and self.instance:
                try:
                    qid_int = int(qid)
                    if not self.instance.questions.filter(id=qid_int).exists():
                        raise serializers.ValidationError(
                            f"Question #{index} with id {qid} does not belong to this MCQ."
                        )
                except (ValueError, TypeError):
                    raise serializers.ValidationError(f"Question #{index} has an invalid id.")

        return value

    def validate(self, attrs):
        module = attrs.get("module", getattr(self.instance, "module", None))
        if not module:
            raise serializers.ValidationError(
                {"module": "This field is required."}
            )

        mode = attrs.get("mode")
        if mode is not None:
            attrs["is_duration_enabled"] = mode == CourseMCQ.Mode.QUIZ

        return attrs

    # ---- persistence ----

    def _save_question_item(self, mcq, item, index, existing_question=None):
        from django.conf import settings
        request = self.context.get("request")
        files = getattr(request, "FILES", {}) if request else {}

        def clean_media_path(url):
            if not url:
                return None
            media_url = getattr(settings, "MEDIA_URL", "/media/")
            if "://" in url:
                url = url.split("://", 1)[1]
                if "/" in url:
                    url = "/" + url.split("/", 1)[1]
            if url.startswith(media_url):
                return url[len(media_url):]
            return url

        image_key = item.get("image_key")
        explanation_image_key = item.get("explanation_image_key")

        uploaded_image = files.get(image_key) if image_key else None
        uploaded_explanation_image = files.get(explanation_image_key) if explanation_image_key else None
        explanation_audio_key = item.get("explanation_audio_key")
        uploaded_explanation_audio = files.get(explanation_audio_key) if explanation_audio_key else None
        explanation_video_key = item.get("explanation_video_key")
        uploaded_explanation_video = files.get(explanation_video_key) if explanation_video_key else None

        fields_to_set = {
            "question": item.get("question", ""),
            "option_a": item.get("option_a", "").strip(),
            "option_b": item.get("option_b", "").strip(),
            "option_c": item.get("option_c", "").strip(),
            "option_d": item.get("option_d", "").strip(),
            "correct_option": str(item.get("correct_option")).strip().upper(),
            "order": int(item.get("order") or index),
            "explanation": item.get("explanation", "").strip(),
            "explanation_video_url": item.get("explanation_video_url", "").strip(),
            "explanation_image_url": item.get("explanation_image_url", "").strip(),
            "explanation_audio_url": item.get("explanation_audio_url", "").strip(),
        }

        if existing_question:
            question_obj = existing_question
            for field, val in fields_to_set.items():
                setattr(question_obj, field, val)
        else:
            question_obj = CourseMCQQuestion(mcq=mcq, **fields_to_set)

        if uploaded_image:
            question_obj.image = uploaded_image
        elif item.get("clear_image"):
            question_obj.image = None
        elif item.get("image"):
            cleaned = clean_media_path(item.get("image"))
            if cleaned:
                question_obj.image = cleaned

        if uploaded_explanation_image:
            question_obj.explanation_image = uploaded_explanation_image
        elif item.get("clear_explanation_image") or fields_to_set["explanation_image_url"]:
            question_obj.explanation_image = None

        if uploaded_explanation_audio:
            question_obj.explanation_audio = uploaded_explanation_audio
        elif item.get("clear_explanation_audio") or fields_to_set["explanation_audio_url"]:
            question_obj.explanation_audio = None

        if uploaded_explanation_video:
            question_obj.explanation_video = uploaded_explanation_video
        elif item.get("clear_explanation_video") or fields_to_set["explanation_video_url"]:
            question_obj.explanation_video = None

        question_obj.save()
        return question_obj

    def _save_questions(self, mcq, questions):
        for index, item in enumerate(questions, start=1):
            self._save_question_item(mcq, item, index)

    @transaction.atomic
    def create(self, validated_data):
        questions = validated_data.pop("questions", [])
        mcq = CourseMCQ.objects.create(**validated_data)
        self._save_questions(mcq, questions)
        return mcq

    @transaction.atomic
    def update(self, instance, validated_data):
        # questions is popped separately so "not provided at all" (PATCH without
        # touching questions) is distinguishable from "provided as an empty list"
        questions = validated_data.pop("questions", None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if questions is not None:
            existing_questions = {q.id: q for q in instance.questions.all()}
            retained_ids = set()

            for index, item in enumerate(questions, start=1):
                raw_qid = item.get("id")
                try:
                    qid = int(raw_qid) if raw_qid is not None else None
                except (ValueError, TypeError):
                    qid = None

                existing_q = existing_questions.get(qid)
                saved_q = self._save_question_item(
                    instance, item, index, existing_question=existing_q
                )
                retained_ids.add(saved_q.id)

            # Delete questions that were omitted from the provided list
            instance.questions.exclude(id__in=retained_ids).delete()

        return instance


class CourseCQQuestionSerializer(serializers.ModelSerializer):
    class Meta:
        model = CourseCQQuestion
        fields = [
            'id', 'cq', 'question', 'order', 'marks', 'question_image',
            'question_image_url', 'answer_text', 'answer_attachment', 'answer_attachment_url',
        ]

    def validate_cq(self, value):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        profile = getattr(user, "teacher_profile", None)
        if profile and not (user.is_staff or user.is_superuser):
            course = value.module.course if value.module_id else None
            if course and not course.teachers.filter(pk=profile.pk).exists():
                raise serializers.ValidationError("You can only manage questions for your assigned courses.")
        return value

    def update(self, instance, validated_data):
        _sync_file_and_url_pairs(
            validated_data,
            (
                ("question_image", "question_image_url"),
                ("answer_attachment", "answer_attachment_url"),
            ),
        )
        return super().update(instance, validated_data)


class CourseCQSerializer(serializers.ModelSerializer):
    questions = CourseCQQuestionSerializer(many=True, read_only=True)
    course_title = serializers.SerializerMethodField()
    module_title = serializers.SerializerMethodField()

    class Meta:
        model = CourseCQ
        fields = ['id', 'module', 'title', 'mode', 'pass_score', 'header_text', 'order', 'is_published', 'created_at', 'questions', 'course_title', 'module_title', 'duration_minutes', 'is_duration_enabled']
        read_only_fields = ['created_at', 'questions', 'course_title', 'module_title']

    def validate(self, attrs):
        mode = attrs.get("mode")
        if mode is not None:
            attrs["is_duration_enabled"] = mode == CourseCQ.Mode.EXAM
        request = self.context.get("request")
        user = getattr(request, "user", None)
        profile = getattr(user, "teacher_profile", None)
        module = attrs.get("module", getattr(self.instance, "module", None))
        if module is None:
            raise serializers.ValidationError({"module": "This field is required."})
        if profile and not (user.is_staff or user.is_superuser):
            course = module.course
            if course and not course.teachers.filter(pk=profile.pk).exists():
                raise serializers.ValidationError("You can only manage assessments for your assigned courses.")
        return attrs

    def get_course_title(self, obj):
        if obj.module_id and obj.module:
            course = getattr(obj.module, "course", None)
            return getattr(course, "name", None) if course else None
        return None

    def get_module_title(self, obj):
        if obj.module_id and obj.module:
            return obj.module.title
        return None


class CQQuestionAnswerSerializer(serializers.ModelSerializer):
    question_text = serializers.CharField(source='question.question', read_only=True)
    question_order = serializers.IntegerField(source='question.order', read_only=True)
    question_marks = serializers.IntegerField(source='question.marks', read_only=True)
    question_image = serializers.SerializerMethodField()
    question_image_url = serializers.CharField(source='question.question_image_url', read_only=True)
    teacher_answer = serializers.CharField(source='question.answer_text', read_only=True)
    teacher_answer_attachment = serializers.SerializerMethodField()
    teacher_answer_attachment_url = serializers.CharField(
        source='question.answer_attachment_url', read_only=True
    )

    class Meta:
        model = CQQuestionAnswer
        fields = [
            'id', 'question', 'question_text', 'question_order', 'question_marks',
            'question_image', 'question_image_url', 'teacher_answer',
            'teacher_answer_attachment', 'teacher_answer_attachment_url',
            'submitted_text', 'submitted_file', 'marks_obtained', 'feedback', 'is_graded',
        ]

    def get_question_image(self, obj):
        image = obj.question.question_image
        if not image:
            return None
        url = image.url
        request = self.context.get('request')
        return request.build_absolute_uri(url) if request else url

    def get_teacher_answer_attachment(self, obj):
        attachment = obj.question.answer_attachment
        if not attachment:
            return None
        url = attachment.url
        request = self.context.get('request')
        return request.build_absolute_uri(url) if request else url


class CQAttemptSerializer(serializers.ModelSerializer):
    answers = CQQuestionAnswerSerializer(many=True, read_only=True)
    total_marks = serializers.SerializerMethodField()
    user_full_name = serializers.CharField(source="user.get_full_name", read_only=True)
    user_profile_image = serializers.SerializerMethodField()
    user_email = serializers.CharField(source='user.email', read_only=True)
    cq_title = serializers.CharField(source='cq.title', read_only=True)
    cq_name = serializers.CharField(source='cq.title', read_only=True)
    course_name = serializers.SerializerMethodField()
    module_name = serializers.SerializerMethodField()

    class Meta:
        model = CQAttempt
        fields = [
            'id', 'user', 'user_full_name', 'user_profile_image', 'user_email',
            'cq', 'cq_title', 'cq_name', 'course_name', 'module_name',
            'total_marks', 'feedback', 'status', 'is_retake',
            'submitted_at', 'answers',
        ]
        read_only_fields = [
            'user', 'user_full_name', 'user_profile_image', 'user_email',
            'cq', 'cq_title', 'submitted_at', 'answers',
        ]

    def _get_module(self, obj):
        return obj.cq.module if obj.cq.module_id else None

    def get_total_marks(self, obj):
        """Return the latest sum of graded answers, including immediately updated marks."""
        total = obj.answers.filter(is_graded=True).aggregate(
            total=Sum("marks_obtained")
        )["total"]
        return total or 0

    def get_course_name(self, obj):
        module = self._get_module(obj)
        return module.course.name if module and module.course_id else None

    def get_module_name(self, obj):
        module = self._get_module(obj)
        return module.title if module else None

    def get_user_profile_image(self, obj):
        profile = getattr(obj.user, "profile", None)
        picture = getattr(profile, "profile_picture", None) if profile else None
        if not picture:
            return None
        request = self.context.get("request")
        url = picture.url
        return request.build_absolute_uri(url) if request else url

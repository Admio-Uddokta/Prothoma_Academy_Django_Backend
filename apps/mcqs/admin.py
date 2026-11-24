from django import forms
from django.contrib import admin
from django.db.models import Count
from django.utils.html import strip_tags
from unfold.admin import ModelAdmin, TabularInline

from apps.mcqs.models import (
    CQAttempt,
    CQQuestionAnswer,
    CourseCQ,
    CourseCQQuestion,
    CourseMCQ,
    CourseMCQQuestion,
    MCQAttempt,
)


class CourseMCQQuestionInline(TabularInline):
    model = CourseMCQQuestion
    extra = 0
    show_change_link = True
    fields = (
        "question", "option_a", "option_b", "option_c", "option_d",
        "correct_option", "order", "image", "explanation",
        "explanation_image", "explanation_image_url", "explanation_audio",
        "explanation_audio_url", "explanation_video", "explanation_video_url",
    )
    formfield_overrides = {
        CourseMCQQuestion._meta.get_field("question").__class__: {
            "widget": forms.Textarea(attrs={"rows": 5}),
        },
        CourseMCQQuestion._meta.get_field("explanation").__class__: {
            "widget": forms.Textarea(attrs={"rows": 3}),
        },
    }


class CourseCQQuestionInline(TabularInline):
    model = CourseCQQuestion
    extra = 0
    show_change_link = True
    fields = (
        "question", "order", "marks", "question_image", "question_image_url",
        "answer_text", "answer_attachment", "answer_attachment_url",
    )
    formfield_overrides = {
        CourseCQQuestion._meta.get_field("question").__class__: {
            "widget": forms.Textarea(attrs={"rows": 5}),
        },
        CourseCQQuestion._meta.get_field("answer_text").__class__: {
            "widget": forms.Textarea(attrs={"rows": 4}),
        },
    }


class CQQuestionAnswerAdminForm(forms.ModelForm):
    class Meta:
        model = CQQuestionAnswer
        fields = "__all__"

    def clean(self):
        cleaned_data = super().clean()
        question = cleaned_data.get("question")
        if question is None and self.instance.pk:
            question = self.instance.question
        marks_obtained = cleaned_data.get("marks_obtained")
        if question and marks_obtained is not None and marks_obtained > question.marks:
            self.add_error(
                "marks_obtained",
                f"Marks cannot exceed this question's maximum of {question.marks}.",
            )
        return cleaned_data


class CQQuestionAnswerInline(TabularInline):
    model = CQQuestionAnswer
    form = CQQuestionAnswerAdminForm
    extra = 0
    show_change_link = True
    can_delete = False
    fields = (
        "question", "submitted_text", "submitted_file", "marks_obtained",
        "feedback", "is_graded",
    )
    readonly_fields = ("question", "submitted_text", "submitted_file")
    formfield_overrides = {
        CQQuestionAnswer._meta.get_field("submitted_text").__class__: {
            "widget": forms.Textarea(attrs={"rows": 3}),
        },
        CQQuestionAnswer._meta.get_field("feedback").__class__: {
            "widget": forms.Textarea(attrs={"rows": 2}),
        },
    }

    def has_add_permission(self, request, obj=None):
        return False


def _sync_cq_attempt_grading_state(attempt):
    answer_states = list(
        attempt.answers.values_list("marks_obtained", "is_graded")
    )
    attempt.total_marks = sum(marks for marks, is_graded in answer_states if is_graded)
    attempt.status = (
        CQAttempt.StatusChoices.GRADED
        if answer_states and all(is_graded for _, is_graded in answer_states)
        else CQAttempt.StatusChoices.PENDING
    )
    attempt.save(update_fields=("total_marks", "status"))


@admin.register(CourseMCQ)
class CourseMCQAdmin(ModelAdmin):
    list_display = (
        "id", "title", "course_name", "module", "lesson", "mode",
        "pass_score", "question_total", "is_published",
        "created_at",
    )
    list_filter = ("mode", "is_published", "is_duration_enabled", "created_at")
    search_fields = (
        "title", "lesson__title", "module__title", "module__course__name",
        "lesson__module__course__name",
    )
    autocomplete_fields = ("lesson", "module")
    readonly_fields = ("created_at", "question_total")
    date_hierarchy = "created_at"
    list_per_page = 50
    inlines = (CourseMCQQuestionInline,)
    fieldsets = (
        ("Assessment", {"fields": ("title", "module", "lesson", "mode", "order")} ),
        ("Publication and Results", {"fields": ("is_published", "pass_score")} ),
        ("Duration", {"fields": ("is_duration_enabled", "duration_minutes")} ),
        ("Summary", {"fields": ("question_total", "created_at")} ),
    )

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .select_related("lesson", "lesson__module", "lesson__module__course", "module", "module__course")
            .annotate(question_total=Count("questions", distinct=True))
        )

    @admin.display(description="Questions", ordering="question_total")
    def question_total(self, obj):
        return obj.question_total

    @admin.display(description="Course", ordering="module__course__name")
    def course_name(self, obj):
        if obj.module_id:
            return obj.module.course.name
        if obj.lesson_id:
            return obj.lesson.module.course.name
        return "—"


@admin.register(CourseMCQQuestion)
class CourseMCQQuestionAdmin(ModelAdmin):
    list_display = ("id", "question_preview", "mcq", "order", "correct_option")
    list_filter = ("correct_option", "mcq__mode", "mcq__is_published")
    search_fields = ("question", "option_a", "option_b", "option_c", "option_d", "mcq__title")
    autocomplete_fields = ("mcq",)
    list_select_related = ("mcq",)
    list_per_page = 50
    fieldsets = (
        ("Question", {"fields": ("mcq", "question", "image", "order")} ),
        ("Options and Correct Answer", {"fields": ("option_a", "option_b", "option_c", "option_d", "correct_option")} ),
        ("Explanation", {"fields": ("explanation",)} ),
        ("Explanation Media", {"fields": (
            "explanation_image", "explanation_image_url", "explanation_audio",
            "explanation_audio_url", "explanation_video", "explanation_video_url",
        ), "classes": ("collapse",)} ),
    )
    formfield_overrides = {
        CourseMCQQuestion._meta.get_field("question").__class__: {
            "widget": forms.Textarea(attrs={"rows": 6}),
        },
        CourseMCQQuestion._meta.get_field("explanation").__class__: {
            "widget": forms.Textarea(attrs={"rows": 4}),
        },
    }

    @admin.display(description="Question", ordering="question")
    def question_preview(self, obj):
        plain_text = strip_tags(obj.question).strip()
        return plain_text[:100] + ("…" if len(plain_text) > 100 else "")


@admin.register(MCQAttempt)
class MCQAttemptAdmin(ModelAdmin):
    list_display = ("id", "student_name", "user", "mcq", "score", "is_retake", "is_submitted", "submitted_at")
    list_filter = ("is_submitted", "is_retake", "submitted_at", "mcq__mode")
    search_fields = ("user__username", "user__email", "user__first_name", "user__last_name", "mcq__title")
    autocomplete_fields = ("user", "mcq")
    list_select_related = ("user", "mcq")
    date_hierarchy = "submitted_at"
    list_per_page = 50
    readonly_fields = ("submitted_at",)
    fieldsets = (
        ("Submission", {"fields": ("user", "mcq", "submitted_at", "is_submitted", "is_retake")} ),
        ("Result", {"fields": ("score",)} ),
    )

    @admin.display(description="Student", ordering="user__username")
    def student_name(self, obj):
        return obj.user.get_full_name() or obj.user.username


@admin.register(CourseCQ)
class CourseCQAdmin(ModelAdmin):
    list_display = (
        "id", "title", "course_name", "module_name", "mode",
        "is_published", "question_total", "attempt_total", "created_at",
    )
    list_filter = ("mode", "is_published", "is_duration_enabled", "created_at")
    search_fields = (
        "title", "module__title", "module__course__name",
    )
    autocomplete_fields = ("module",)
    readonly_fields = ("created_at", "question_total", "attempt_total")
    date_hierarchy = "created_at"
    list_per_page = 50
    inlines = (CourseCQQuestionInline,)
    fieldsets = (
        ("Assessment", {"fields": ("title", "module", "mode", "order", "header_text")} ),
        ("Publication and Results", {"fields": ("is_published", "pass_score")} ),
        ("Duration", {"fields": ("is_duration_enabled", "duration_minutes")} ),
        ("Summary", {"fields": ("question_total", "attempt_total", "created_at")} ),
    )

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .select_related("module", "module__course")
            .annotate(
                question_total=Count("questions", distinct=True),
                attempt_total=Count("attempts", distinct=True),
            )
        )

    @admin.display(description="Questions", ordering="question_total")
    def question_total(self, obj):
        return obj.question_total

    @admin.display(description="Attempts", ordering="attempt_total")
    def attempt_total(self, obj):
        return obj.attempt_total

    @admin.display(description="Course", ordering="module__course__name")
    def course_name(self, obj):
        return obj.module.course.name if obj.module_id else "—"

    @admin.display(description="Module", ordering="module__title")
    def module_name(self, obj):
        return obj.module.title if obj.module_id else "—"


@admin.register(CourseCQQuestion)
class CourseCQQuestionAdmin(ModelAdmin):
    list_display = ("id", "question_preview", "cq", "order", "marks", "has_teacher_answer")
    list_filter = ("cq__mode", "cq__is_published")
    search_fields = ("question", "answer_text", "cq__title", "cq__module__title")
    autocomplete_fields = ("cq",)
    list_select_related = ("cq",)
    list_per_page = 50
    fieldsets = (
        ("Question", {"fields": ("cq", "question", "order", "marks")} ),
        ("Question Image", {"fields": ("question_image", "question_image_url")} ),
        ("Teacher Model Answer", {"fields": ("answer_text", "answer_attachment", "answer_attachment_url")} ),
    )
    formfield_overrides = {
        CourseCQQuestion._meta.get_field("question").__class__: {
            "widget": forms.Textarea(attrs={"rows": 6}),
        },
        CourseCQQuestion._meta.get_field("answer_text").__class__: {
            "widget": forms.Textarea(attrs={"rows": 5}),
        },
    }

    @admin.display(description="Question", ordering="question")
    def question_preview(self, obj):
        plain_text = strip_tags(obj.question).strip()
        return plain_text[:100] + ("…" if len(plain_text) > 100 else "")

    @admin.display(boolean=True, description="Model answer")
    def has_teacher_answer(self, obj):
        return bool(obj.answer_text or obj.answer_attachment or obj.answer_attachment_url)


@admin.register(CQAttempt)
class CQAttemptAdmin(ModelAdmin):
    list_display = (
        "id", "student_name", "user", "cq", "total_marks", "status",
        "is_retake", "answer_total", "submitted_at",
    )
    list_filter = ("status", "is_retake", "submitted_at", "cq__mode")
    search_fields = (
        "user__username", "user__email", "user__first_name", "user__last_name",
        "cq__title", "cq__module__title",
    )
    autocomplete_fields = ("user", "cq")
    list_select_related = (
        "user", "cq", "cq__module__course",
    )
    readonly_fields = ("total_marks", "status", "submitted_at", "answer_total")
    date_hierarchy = "submitted_at"
    list_per_page = 50
    inlines = (CQQuestionAnswerInline,)
    fieldsets = (
        ("Student Submission", {"fields": ("user", "cq", "submitted_at", "is_retake")} ),
        ("Grading Summary", {"fields": ("status", "total_marks", "feedback", "answer_total")} ),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(answer_total=Count("answers", distinct=True))

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        _sync_cq_attempt_grading_state(form.instance)

    @admin.display(description="Student", ordering="user__username")
    def student_name(self, obj):
        return obj.user.get_full_name() or obj.user.username

    @admin.display(description="Answers", ordering="answer_total")
    def answer_total(self, obj):
        return obj.answer_total


@admin.register(CQQuestionAnswer)
class CQQuestionAnswerAdmin(ModelAdmin):
    form = CQQuestionAnswerAdminForm
    list_display = (
        "id", "student_name", "cq_title", "question_order", "marks_obtained",
        "question_marks", "is_graded", "submitted_at",
    )
    list_filter = ("is_graded", "attempt__status", "attempt__is_retake", "attempt__cq__mode")
    search_fields = (
        "attempt__user__username", "attempt__user__email", "attempt__user__first_name",
        "attempt__user__last_name", "attempt__cq__title", "question__question",
    )
    autocomplete_fields = ("attempt", "question")
    list_select_related = ("attempt__user", "attempt__cq", "question")
    date_hierarchy = "attempt__submitted_at"
    list_per_page = 50
    fieldsets = (
        ("Submission", {"fields": ("attempt", "question", "submitted_at")} ),
        ("Student Answer", {"fields": ("submitted_text", "submitted_file")} ),
        ("Teacher Grading", {"fields": ("marks_obtained", "feedback", "is_graded")} ),
    )
    readonly_fields = ("attempt", "question", "submitted_at", "submitted_text", "submitted_file")

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "attempt__user", "attempt__cq", "question"
        )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        _sync_cq_attempt_grading_state(obj.attempt)

    def delete_model(self, request, obj):
        attempt = obj.attempt
        super().delete_model(request, obj)
        _sync_cq_attempt_grading_state(attempt)

    def delete_queryset(self, request, queryset):
        attempt_ids = set(queryset.values_list("attempt_id", flat=True))
        super().delete_queryset(request, queryset)
        for attempt in CQAttempt.objects.filter(pk__in=attempt_ids):
            _sync_cq_attempt_grading_state(attempt)

    @admin.display(description="Student", ordering="attempt__user__username")
    def student_name(self, obj):
        return obj.attempt.user.get_full_name() or obj.attempt.user.username

    @admin.display(description="CQ", ordering="attempt__cq__title")
    def cq_title(self, obj):
        return obj.attempt.cq.title

    @admin.display(description="Question #", ordering="question__order")
    def question_order(self, obj):
        return obj.question.order

    @admin.display(description="Max marks", ordering="question__marks")
    def question_marks(self, obj):
        return obj.question.marks

    @admin.display(description="Submitted", ordering="attempt__submitted_at")
    def submitted_at(self, obj):
        return obj.attempt.submitted_at

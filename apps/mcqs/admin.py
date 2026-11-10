from django import forms
from django.contrib import admin
from django.db.models import Count
from unfold.admin import ModelAdmin, TabularInline

from apps.mcqs.models import (
    CQAttempt,
    CourseCQ,
    CourseCQQuestion,
    CourseMCQ,
    CourseMCQQuestion,
    MCQAttempt,
)


class CourseMCQQuestionInline(TabularInline):
    model = CourseMCQQuestion
    extra = 0
    formfield_overrides = {
        CourseMCQQuestion._meta.get_field("question").__class__: {
            "widget": forms.Textarea(
                attrs={
                    "rows": 6,
                    "placeholder": "Type the question here. Press Enter for a new line, or paste simple HTML if needed.",
                }
            )
        }
    }


class CourseCQQuestionInline(TabularInline):
    model = CourseCQQuestion
    extra = 0
    formfield_overrides = {
        CourseCQQuestion._meta.get_field("question").__class__: {
            "widget": forms.Textarea(attrs={"rows": 5})
        },
        CourseCQQuestion._meta.get_field("answer_text").__class__: {
            "widget": forms.Textarea(attrs={"rows": 5})
        },
    }


@admin.register(CourseCQ)
class CourseCQAdmin(ModelAdmin):
    list_display = ("id", "title", "lesson", "mode", "is_published", "created_at")
    list_filter = ("mode", "is_published", "created_at")
    search_fields = ("title", "lesson__title", "lesson__module__title", "lesson__module__course__name")
    autocomplete_fields = ("lesson", "module")
    inlines = [CourseCQQuestionInline]


@admin.register(CourseCQQuestion)
class CourseCQQuestionAdmin(ModelAdmin):
    list_display = ("id", "cq", "order", "marks")
    list_filter = ("cq__mode",)
    search_fields = ("question", "cq__title")
    autocomplete_fields = ("cq",)


@admin.register(CQAttempt)
class CQAttemptAdmin(ModelAdmin):
    list_display = ("user", "cq", "total_marks", "status", "is_retake", "submitted_at")
    list_filter = ("status", "is_retake", "submitted_at")
    search_fields = ("user__email", "cq__title")
    autocomplete_fields = ("user", "cq")


@admin.register(CourseMCQ)
class CourseMCQAdmin(ModelAdmin):
    list_display = ("id", "title", "lesson", "pass_score", "question_total", "mcq_state", "created_at")
    list_filter = ("is_published", "created_at")
    search_fields = ("title", "lesson__title", "lesson__module__title", "lesson__module__course__name")
    autocomplete_fields = ("lesson", "module")
    inlines = [CourseMCQQuestionInline]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("lesson", "lesson__module", "module").annotate(
            question_total=Count("questions", distinct=True)
        )

    @admin.display(description="Questions", ordering="question_total")
    def question_total(self, obj):
        return obj.question_total

    @admin.display(description="State", ordering="is_published")
    def mcq_state(self, obj):
        return "Published" if obj.is_published else "Draft"


@admin.register(MCQAttempt)
class MCQAttemptAdmin(ModelAdmin):
    list_display = ("user", "mcq", "score_badge", "is_retake", "submitted_at")
    list_filter = ("is_retake", "submitted_at")
    search_fields = ("user__email", "mcq__title")
    autocomplete_fields = ("user", "mcq")

    @admin.display(description="Score", ordering="score")
    def score_badge(self, obj):
        if obj.score >= 80:
            return f"{obj.score}%"
        if obj.score >= 50:
            return f"{obj.score}%"
        return f"{obj.score}%"

from django import forms
from django.contrib import admin
from django.db.models import Count
from unfold.admin import ModelAdmin, TabularInline

from apps.content.admin_utils import RelatedCourseCategoryFilter, tone_badge
from apps.mcqs.models import (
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


@admin.register(CourseMCQ)
class CourseMCQAdmin(ModelAdmin):
    list_display = ("title", "lesson", "pass_score", "question_total", "mcq_state", "created_at")
    list_filter = ("is_active", "created_at", RelatedCourseCategoryFilter)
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

    @admin.display(description="State", ordering="is_active")
    def mcq_state(self, obj):
        return tone_badge("Active", "emerald") if obj.is_active else tone_badge("Archived", "amber")


@admin.register(MCQAttempt)
class MCQAttemptAdmin(ModelAdmin):
    list_display = ("user", "mcq", "score_badge", "is_retake", "submitted_at")
    list_filter = ("is_retake", "submitted_at", RelatedCourseCategoryFilter)
    search_fields = ("user__email", "mcq__title")
    autocomplete_fields = ("user", "mcq")

    @admin.display(description="Score", ordering="score")
    def score_badge(self, obj):
        if obj.score >= 80:
            return tone_badge(f"{obj.score}%", "emerald")
        if obj.score >= 50:
            return tone_badge(f"{obj.score}%", "amber")
        return tone_badge(f"{obj.score}%", "rose")

from django import forms
from django.contrib import admin
from django.db.models import Count, Q
from django.urls import reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline

from apps.content.admin_utils import (
    RelatedCourseCategoryFilter,
    object_link,
    tone_badge,
)
from apps.lessons.models import (
    Lesson,
    LessonResource,
    LessonResourceType,
    Module,
    ModuleVideoLecture,
)


class ModuleCompletenessFilter(admin.SimpleListFilter):
    title = "module readiness"
    parameter_name = "module_readiness"

    def lookups(self, request, model_admin):
        return (
            ("ready", "Has lessons and mcq"),
            ("missing_lessons", "Missing lessons"),
            ("missing_resources", "Lessons without resources"),
            ("missing_mcq", "Missing mcq"),
        )

    def queryset(self, request, queryset):
        queryset = queryset.annotate(
            lesson_total=Count("lessons", distinct=True),
            resource_total=Count("lessons__resources", filter=Q(lessons__resources__is_published=True), distinct=True),
            mcq_total=Count("lessons__mcqs", distinct=True),
        )
        if self.value() == "ready":
            return queryset.filter(lesson_total__gt=0, resource_total__gt=0, mcq_total__gt=0)
        if self.value() == "missing_lessons":
            return queryset.filter(lesson_total=0)
        if self.value() == "missing_resources":
            return queryset.filter(lesson_total__gt=0, resource_total=0)
        if self.value() == "missing_mcq":
            return queryset.filter(lesson_total__gt=0, mcq_total=0)
        return queryset


class LessonInline(TabularInline):
    model = Lesson
    extra = 0
    show_change_link = True
    fields = ("title", "slug", "order", "is_preview", "is_published")
    readonly_fields = ("slug",)


@admin.register(Module)
class ModuleAdmin(ModelAdmin):
    list_display = (
        "id",
        "title",
        "course",
        "order",
        "lesson_total",
        "resource_total",
        "mcq_total",
        "module_health",
    )
    search_fields = ("title", "slug", "course__name", "description")
    autocomplete_fields = ("course",)
    list_filter = (ModuleCompletenessFilter, RelatedCourseCategoryFilter, "updated_at")
    inlines = [LessonInline]
    readonly_fields = ("module_shortcuts", "created_at", "updated_at", "slug")

    class ModuleForm(forms.ModelForm):
        class Meta:
            model = Module
            fields = "__all__"
            widgets = {
                "body_content": forms.Textarea(attrs={"class": "rte-enabled", "rows": 10}),
                "description": forms.Textarea(attrs={"rows": 4}),
            }

    form = ModuleForm

    class Media:
        js = ("js/admin_rte.js",)
        css = {"all": ("css/admin_rte.css",)}

    fieldsets = (
        ("Basic Info", {"fields": ("course", "title", "slug", "order")}),
        ("Legacy Module Body", {"fields": ("description", "body_content")}),
        ("Management Shortcuts", {"fields": ("module_shortcuts",)}),
        ("Audit", {"fields": ("created_at", "updated_at")}),
    )

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("course", "course__subcategory", "course__subcategory__category")
            .annotate(
                lesson_total=Count("lessons", distinct=True),
                resource_total=Count("lessons__resources", filter=Q(lessons__resources__is_published=True), distinct=True),
                mcq_total=Count("lessons__mcqs", distinct=True),
            )
        )

    @admin.display(description="Lessons", ordering="lesson_total")
    def lesson_total(self, obj):
        return obj.lesson_total

    @admin.display(description="Resources", ordering="resource_total")
    def resource_total(self, obj):
        return obj.resource_total

    @admin.display(description="MCQs", ordering="mcq_total")
    def mcq_total(self, obj):
        return obj.mcq_total

    @admin.display(description="Readiness")
    def module_health(self, obj):
        if obj.lesson_total and obj.resource_total and obj.mcq_total:
            return tone_badge("Ready", "emerald")
        if obj.lesson_total and (obj.resource_total or obj.mcq_total):
            return tone_badge("In progress", "amber")
        return tone_badge("Draft", "rose")

    @admin.display(description="Management")
    def module_shortcuts(self, obj):
        if not obj.pk:
            return "Save first."
        lesson_url = f"{reverse('admin:lessons_lesson_changelist')}?module__id__exact={obj.id}"
        resource_url = f"{reverse('admin:lessons_lessonresource_changelist')}?lesson__module__id__exact={obj.id}"
        return format_html("{} {}", object_link(lesson_url, "Lessons"), object_link(resource_url, "Resources"))


class LessonResourceInline(TabularInline):
    model = LessonResource
    extra = 0
    show_change_link = True
    fields = ("title", "content_type", "order", "is_preview", "is_published")


@admin.register(Lesson)
class LessonAdmin(ModelAdmin):
    list_display = (
        "id",
        "title",
        "module",
        "order",
        "resource_total",
        "mcq_total",
        "is_preview",
        "is_published",
    )
    list_filter = ("is_preview", "is_published", RelatedCourseCategoryFilter)
    search_fields = ("title", "slug", "module__title", "module__course__name")
    autocomplete_fields = ("module",)
    inlines = [LessonResourceInline]
    readonly_fields = ("slug",)

    class LessonForm(forms.ModelForm):
        class Meta:
            model = Lesson
            fields = "__all__"
            widgets = {
                "body_content": forms.Textarea(attrs={"class": "rte-enabled", "rows": 12}),
                "description": forms.Textarea(attrs={"rows": 4}),
            }

    form = LessonForm

    class Media:
        js = ("js/admin_rte.js",)
        css = {"all": ("css/admin_rte.css",)}

    fieldsets = (
        ("Basic Info", {"fields": ("module", "title", "slug", "order")}),
        ("Content", {"fields": ("description", "body_content")}),
        ("Visibility", {"fields": ("is_preview", "is_published")}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("module", "module__course").annotate(
            resource_total=Count("resources", distinct=True),
            mcq_total=Count("mcqs", distinct=True),
        )

    @admin.display(description="Resources", ordering="resource_total")
    def resource_total(self, obj):
        return obj.resource_total

    @admin.display(description="MCQs", ordering="mcq_total")
    def mcq_total(self, obj):
        return obj.mcq_total


@admin.register(LessonResource)
class LessonResourceAdmin(ModelAdmin):
    list_display = ("id", "title", "lesson", "resource_kind", "order", "is_preview", "is_published", "preview")
    list_filter = ("content_type", "is_preview", "is_published", RelatedCourseCategoryFilter)
    search_fields = ("title", "slug", "lesson__title", "lesson__module__title", "lesson__module__course__name")
    autocomplete_fields = ("lesson",)
    readonly_fields = ("preview", "created_at", "updated_at", "slug")

    fieldsets = (
        ("Basic", {"fields": ("lesson", "title", "slug", "content_type", "order", "is_preview", "is_published")}),
        ("Text", {"fields": ("text_content",), "classes": ("collapse",)}),
        ("File / URL", {"fields": ("file", "external_url", "embed_url", "duration_seconds"), "classes": ("collapse",)}),
        ("Preview", {"fields": ("preview",)}),
        ("Audit", {"fields": ("created_at", "updated_at")}),
    )

    def resource_kind(self, obj):
        tone_map = {
            LessonResourceType.TEXT: "slate",
            LessonResourceType.VIDEO: "emerald",
            LessonResourceType.PDF: "rose",
            LessonResourceType.MCQ: "amber",
            LessonResourceType.AUDIO: "violet",
            LessonResourceType.ATTACHMENT: "blue",
            LessonResourceType.EXTERNAL_LINK: "blue",
            LessonResourceType.EMBED: "teal",
            LessonResourceType.IMAGE: "blue",
        }
        return tone_badge(obj.get_content_type_display(), tone_map.get(obj.content_type, "slate"))

    resource_kind.short_description = "Type"

    def preview(self, obj):
        if obj.content_type == LessonResourceType.IMAGE and obj.file:
            return format_html('<img src="{}" style="max-height:88px;max-width:160px;border-radius:12px;" />', obj.file.url)
        if obj.content_type == LessonResourceType.AUDIO and obj.file:
            return format_html('<audio controls style="max-width:220px;"><source src="{}"></audio>', obj.file.url)
        if obj.content_type == LessonResourceType.VIDEO and obj.file:
            return format_html('<video controls style="max-height:88px;max-width:160px;"><source src="{}"></video>', obj.file.url)
        if obj.external_url:
            return object_link(obj.external_url, "Open link", new_tab=True)
        if obj.text_content:
            return format_html('<div style="max-width:260px;overflow:hidden;font-size:12px;line-height:1.6;color:#475569;">{}</div>', obj.text_content[:140])
        return "—"


@admin.register(ModuleVideoLecture)
class ModuleVideoLectureAdmin(ModelAdmin):
    list_display = ("id", "title", "module", "order", "is_published", "is_preview")
    list_filter = ("is_published", "is_preview")
    search_fields = ("title", "slug", "module__title", "module__course__name")
    autocomplete_fields = ("module",)
    readonly_fields = ("slug", "created_at", "updated_at")


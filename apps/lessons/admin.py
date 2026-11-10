from django import forms
from django.contrib import admin
from django.db.models import Count, Q
from django.urls import reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline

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
            ("ready", "Ready for learners"),
            ("missing_lessons", "Missing lessons"),
            ("missing_resources", "Lessons without resources"),
            ("missing_assessments", "Missing assessments"),
        )

    def queryset(self, request, queryset):
        queryset = queryset.annotate(
            lesson_total=Count("lessons", distinct=True),
            resource_total=Count("lessons__resources", filter=Q(lessons__resources__is_published=True), distinct=True),
            mcq_total=Count("course_mcqs", distinct=True) + Count("lessons__mcqs", distinct=True),
            cq_total=Count("cqs", distinct=True),
        )
        if self.value() == "ready":
            return queryset.filter(
                lesson_total__gt=0,
                resource_total__gt=0,
            ).filter(Q(mcq_total__gt=0) | Q(cq_total__gt=0))
        if self.value() == "missing_lessons":
            return queryset.filter(lesson_total=0)
        if self.value() == "missing_resources":
            return queryset.filter(lesson_total__gt=0, resource_total=0)
        if self.value() == "missing_assessments":
            return queryset.filter(lesson_total__gt=0, mcq_total=0, cq_total=0)
        return queryset


class LessonInline(TabularInline):
    model = Lesson
    extra = 0
    show_change_link = True
    fields = ("title", "slug", "order", "is_preview", "is_published")
    readonly_fields = ("slug",)


class ModuleVideoLectureInline(TabularInline):
    model = ModuleVideoLecture
    extra = 0
    show_change_link = True
    fields = ("title", "order", "duration_seconds", "is_preview", "is_published")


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
        "cq_total",
        "video_total",
        "is_published",
        "module_health",
    )
    search_fields = ("title", "slug", "course__name", "description")
    autocomplete_fields = ("course",)
    list_filter = (ModuleCompletenessFilter, "is_published", "updated_at")
    list_select_related = ("course", "course__subcategory", "course__subcategory__category")
    date_hierarchy = "created_at"
    list_per_page = 50
    inlines = (LessonInline, ModuleVideoLectureInline)
    readonly_fields = ("module_shortcuts", "created_at", "updated_at", "slug")

    fieldsets = (
        ("Module", {"fields": ("course", "title", "slug", "order", "is_published")}),
        ("Description and Content", {"fields": ("description", "body_content"), "classes": ("collapse",)}),
        ("Content Shortcuts", {"fields": ("module_shortcuts",)}),
        ("Audit", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("course", "course__subcategory", "course__subcategory__category")
            .annotate(
                lesson_total=Count("lessons", distinct=True),
                resource_total=Count("lessons__resources", filter=Q(lessons__resources__is_published=True), distinct=True),
                mcq_total=Count("course_mcqs", distinct=True) + Count("lessons__mcqs", distinct=True),
                cq_total=Count("cqs", distinct=True),
                video_total=Count("video_lectures", distinct=True),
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

    @admin.display(description="CQs", ordering="cq_total")
    def cq_total(self, obj):
        return obj.cq_total

    @admin.display(description="Videos", ordering="video_total")
    def video_total(self, obj):
        return obj.video_total

    @admin.display(description="Readiness")
    def module_health(self, obj):
        if obj.lesson_total and obj.resource_total and (obj.mcq_total or obj.cq_total):
            return "Ready"
        if obj.lesson_total and (obj.resource_total or obj.mcq_total or obj.cq_total or obj.video_total):
            return "In progress"
        return "Draft"

    @admin.display(description="Management")
    def module_shortcuts(self, obj):
        if not obj.pk:
            return "Save first."
        lesson_url = f"{reverse('admin:lessons_lesson_changelist')}?module__id__exact={obj.id}"
        resource_url = f"{reverse('admin:lessons_lessonresource_changelist')}?lesson__module__id__exact={obj.id}"
        video_url = f"{reverse('admin:lessons_modulevideolecture_changelist')}?module__id__exact={obj.id}"
        return format_html(
            '<a href="{}">Lessons</a> | <a href="{}">Resources</a> | <a href="{}">Video lectures</a>',
            lesson_url,
            resource_url,
            video_url,
        )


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
        "updated_at",
    )
    list_filter = ("module__course", "module", "is_preview", "is_published", "created_at")
    search_fields = ("title", "slug", "module__title", "module__course__name")
    autocomplete_fields = ("module",)
    list_select_related = ("module", "module__course")
    date_hierarchy = "created_at"
    list_per_page = 50
    inlines = (LessonResourceInline,)
    readonly_fields = ("slug", "resource_total", "mcq_total", "created_at", "updated_at")

    fieldsets = (
        ("Basic Info", {"fields": ("module", "title", "slug", "order")}),
        ("Content", {"fields": ("description", "body_content")}),
        ("Visibility", {"fields": ("is_preview", "is_published")}),
        ("Summary", {"fields": ("resource_total", "mcq_total")}),
        ("Audit", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .select_related("module", "module__course")
            .annotate(
                resource_total=Count("resources", distinct=True),
                mcq_total=Count("mcqs", distinct=True),
            )
        )

    @admin.display(description="Resources", ordering="resource_total")
    def resource_total(self, obj):
        return obj.resource_total

    @admin.display(description="MCQs", ordering="mcq_total")
    def mcq_total(self, obj):
        return obj.mcq_total


@admin.register(LessonResource)
class LessonResourceAdmin(ModelAdmin):
    list_display = (
        "id", "title", "lesson", "resource_kind", "order", "duration_seconds",
        "is_preview", "is_published", "preview", "created_at",
    )
    list_filter = ("content_type", "is_preview", "is_published", "created_at")
    search_fields = ("title", "slug", "lesson__title", "lesson__module__title", "lesson__module__course__name")
    autocomplete_fields = ("lesson",)
    list_select_related = ("lesson", "lesson__module", "lesson__module__course")
    ordering = ("lesson__module__course__name", "lesson__module__order", "lesson__order", "order")
    date_hierarchy = "created_at"
    list_per_page = 50
    readonly_fields = ("preview", "created_at", "updated_at", "slug")

    fieldsets = (
        ("Resource", {"fields": ("lesson", "title", "slug", "content_type", "order")}),
        ("Visibility", {"fields": ("is_preview", "is_published")}),
        ("Text", {"fields": ("text_content",), "classes": ("collapse",)}),
        ("File and Links", {"fields": ("file", "external_url", "embed_url", "duration_seconds"), "classes": ("collapse",)}),
        ("Preview", {"fields": ("preview",)}),
        ("Audit", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    @admin.display(description="Type", ordering="content_type")
    def resource_kind(self, obj):
        return obj.get_content_type_display()

    @admin.display(description="Preview")
    def preview(self, obj):
        if obj.content_type == LessonResourceType.IMAGE and obj.file:
            return format_html('<img src="{}" style="max-height:88px;max-width:160px;border-radius:12px;object-fit:contain;" />', obj.file.url)
        if obj.content_type == LessonResourceType.AUDIO and obj.file:
            return format_html('<audio controls preload="none" style="max-width:220px;"><source src="{}"></audio>', obj.file.url)
        if obj.content_type == LessonResourceType.VIDEO and obj.file:
            return format_html('<video controls preload="none" style="max-height:100px;max-width:180px;"><source src="{}"></video>', obj.file.url)
        if obj.external_url:
            return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">Open external link</a>', obj.external_url)
        if obj.embed_url:
            return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">Open embedded link</a>', obj.embed_url)
        if obj.text_content:
            return format_html('<div style="max-width:260px;overflow:hidden;font-size:12px;line-height:1.6;color:#475569;">{}</div>', obj.text_content[:140])
        return "—"


@admin.register(ModuleVideoLecture)
class ModuleVideoLectureAdmin(ModelAdmin):
    list_display = (
        "id", "title", "module", "media_source", "order", "duration_seconds",
        "is_preview", "is_published", "preview", "created_at",
    )
    list_filter = ("is_published", "is_preview", "created_at")
    search_fields = ("title", "slug", "module__title", "module__course__name")
    autocomplete_fields = ("module",)
    list_select_related = ("module", "module__course")
    ordering = ("module__course__name", "module__order", "order", "created_at")
    date_hierarchy = "created_at"
    list_per_page = 50
    readonly_fields = ("slug", "preview", "created_at", "updated_at")

    fieldsets = (
        ("Lecture", {"fields": ("module", "title", "slug", "order", "description")} ),
        ("Video Source", {"fields": ("file", "external_url", "embed_url")} ),
        ("Playback and Visibility", {"fields": ("duration_seconds", "is_preview", "is_published")} ),
        ("Preview", {"fields": ("preview",)} ),
        ("Audit", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)} ),
    )
    formfield_overrides = {
        ModuleVideoLecture._meta.get_field("description").__class__: {
            "widget": forms.Textarea(attrs={"rows": 4}),
        },
    }

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("module", "module__course")

    @admin.display(description="Source")
    def media_source(self, obj):
        if obj.file:
            return "Uploaded file"
        if obj.embed_url:
            return "Embed URL"
        if obj.external_url:
            return "External URL"
        return "Not configured"

    @admin.display(description="Preview")
    def preview(self, obj):
        if obj.file:
            return format_html(
                '<video controls preload="none" style="max-height:100px;max-width:180px;"><source src="{}"></video>',
                obj.file.url,
            )
        url = obj.embed_url or obj.external_url
        if url:
            return format_html(
                '<a href="{}" target="_blank" rel="noopener noreferrer">Open video</a>',
                url,
            )
        return "No media configured"


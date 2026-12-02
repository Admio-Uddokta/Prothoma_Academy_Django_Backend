import re
from urllib.parse import parse_qs, urlparse

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.text import slugify


class Module(models.Model):
    course = models.ForeignKey("courses.Course", on_delete=models.CASCADE, related_name="modules")
    title = models.CharField(max_length=255)
    slug = models.SlugField(unique=True, blank=True, allow_unicode=True)
    body_content = models.TextField(blank=True, default="")
    description = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        db_table = "content_module"
        verbose_name = "Module"
        verbose_name_plural = "Modules"
        ordering = ["order", "title"]
        unique_together = [("course", "slug")]
        indexes = [models.Index(fields=["course", "order"])]

    def __str__(self):
        return f"{self.course.name} -> {self.title}"

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.title, allow_unicode=True) or "module"
            self.slug = base_slug
            counter = 2
            while Module.objects.filter(course=self.course, slug=self.slug).exclude(pk=self.pk).exists():
                self.slug = f"{base_slug}-{counter}"
                counter += 1
        if not self.pk and self.order == 0:
            max_order = Module.objects.filter(course=self.course).aggregate(models.Max("order"))["order__max"]
            self.order = (max_order or 0) + 1
        super().save(*args, **kwargs)

    @property
    def primary_lesson(self):
        return self.lessons.order_by("order", "created_at").first()

    @property
    def primary_video_lecture(self):
        return self.video_lectures.filter(is_published=True).first()


class Lesson(models.Model):
    module = models.ForeignKey("lessons.Module", on_delete=models.CASCADE, related_name="lessons")
    title = models.CharField(max_length=255)
    slug = models.SlugField(blank=True, allow_unicode=True)
    description = models.TextField(blank=True, default="")
    body_content = models.TextField(blank=True, default="")
    order = models.PositiveIntegerField(default=0)
    is_preview = models.BooleanField(default=False)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "content_lesson"
        ordering = ["order", "created_at"]
        constraints = [models.UniqueConstraint(fields=["module", "slug"], name="uniq_lesson_slug_per_module")]
        indexes = [
            models.Index(fields=["module", "order"]),
            models.Index(fields=["module", "is_published", "order"]),
        ]

    def __str__(self):
        return f"{self.module.title} -> {self.title}"

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.title, allow_unicode=True) or "lesson"
            self.slug = base_slug
            counter = 2
            while Lesson.objects.filter(module=self.module, slug=self.slug).exclude(pk=self.pk).exists():
                self.slug = f"{base_slug}-{counter}"
                counter += 1
        if not self.pk and self.order == 0:
            max_order = Lesson.objects.filter(module=self.module).aggregate(models.Max("order"))["order__max"]
            self.order = (max_order or 0) + 1
        super().save(*args, **kwargs)

    @property
    def primary_resource(self):
        return self.resources.order_by("order", "created_at").first()


class LessonResourceType(models.TextChoices):
    TEXT = "text", "Text / Rich HTML"
    VIDEO = "video", "Video"
    PDF = "pdf", "PDF"
    MCQ = "quiz", "MCQ"
    AUDIO = "audio", "Audio"
    ATTACHMENT = "attachment", "Attachment"
    EXTERNAL_LINK = "external_link", "External Link"
    EMBED = "embed", "Embedded Content"
    IMAGE = "image", "Image"
    # WEB_URL = "web_url", "Web URL"


class ModuleVideoLecture(models.Model):
    module = models.ForeignKey(
        "lessons.Module",
        on_delete=models.CASCADE,
        related_name="video_lectures",
    )
    title = models.CharField(max_length=255)
    slug = models.SlugField(blank=True, allow_unicode=True)
    description = models.TextField(blank=True, default="")
    order = models.PositiveIntegerField(default=0)
    is_preview = models.BooleanField(default=False)
    is_published = models.BooleanField(default=True)
    file = models.FileField(upload_to="module_video_lectures/", blank=True, null=True)
    external_url = models.URLField(blank=True, default="")
    embed_url = models.URLField(blank=True, default="")
    duration_seconds = models.PositiveIntegerField(default=0, validators=[MinValueValidator(0)])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "content_modulevideolecture"
        ordering = ["order", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["module", "slug"],
                name="uniq_module_video_lecture_slug",
            )
        ]
        indexes = [
            models.Index(fields=["module", "order"]),
            models.Index(fields=["module", "is_published", "order"]),
        ]

    def __str__(self):
        return f"{self.module.title} - {self.title}"

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.title, allow_unicode=True) or "video-lecture"
            self.slug = base_slug
            counter = 2
            while ModuleVideoLecture.objects.filter(
                module=self.module, slug=self.slug
            ).exclude(pk=self.pk).exists():
                self.slug = f"{base_slug}-{counter}"
                counter += 1
        if not self.pk and self.order == 0:
            max_order = ModuleVideoLecture.objects.filter(module=self.module).aggregate(
                models.Max("order")
            )["order__max"]
            self.order = (max_order or 0) + 1
        super().save(*args, **kwargs)

    def get_youtube_embed_url(self):
        raw_url = (self.embed_url or self.external_url or "").strip()
        if not raw_url:
            return ""
        video_id = None
        try:
            parsed = urlparse(raw_url)
            host = (parsed.netloc or "").lower().replace("www.", "")
            if host in ("youtube.com", "m.youtube.com"):
                if parsed.path == "/watch":
                    video_id = (parse_qs(parsed.query).get("v") or [None])[0]
                elif parsed.path.startswith(("/shorts/", "/live/", "/embed/")):
                    video_id = parsed.path.split("/", 2)[2]
            elif host == "youtu.be":
                video_id = parsed.path.lstrip("/").split("/", 1)[0]
        except Exception:
            video_id = None
        if not video_id:
            match = re.search(
                r"(?:v=|youtu\.be/|/embed/|/shorts/|/live/)([a-zA-Z0-9_-]{11})",
                raw_url,
            )
            video_id = match.group(1) if match else None
        return (
            f"https://www.youtube.com/embed/{video_id}"
            if video_id and re.fullmatch(r"[a-zA-Z0-9_-]{11}", video_id)
            else ""
        )


class LessonResource(models.Model):
    lesson = models.ForeignKey("lessons.Lesson", on_delete=models.CASCADE, related_name="resources")
    title = models.CharField(max_length=255, null=True, blank=True)
    slug = models.SlugField(blank=True, allow_unicode=True)
    content_type = models.CharField(max_length=30, choices=LessonResourceType.choices, default=LessonResourceType.TEXT)
    order = models.PositiveIntegerField(default=0)
    is_preview = models.BooleanField(default=False)
    is_published = models.BooleanField(default=True)
    text_content = models.TextField(blank=True, default="")
    file = models.FileField(upload_to="lesson_resources/", blank=True, null=True)
    external_url = models.URLField(blank=True, default="")
    embed_url = models.URLField(blank=True, default="")
    duration_seconds = models.PositiveIntegerField(default=0, validators=[MinValueValidator(0)])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "content_lessonresource"
        ordering = ["order", "created_at"]
        constraints = [models.UniqueConstraint(fields=["lesson", "slug"], name="uniq_resource_slug_per_lesson")]
        indexes = [
            models.Index(fields=["lesson", "order"]),
            models.Index(fields=["lesson", "content_type", "order"]),
            models.Index(fields=["lesson", "is_published", "order"]),
        ]

    def __str__(self):
        return f"{self.lesson.title} - {self.title}"

    def save(self, *args, **kwargs):
        # Resource slugs are unique within a lesson. Generate one here so all
        # creation paths (API, admin, imports) obey the same constraint.
        base_slug = slugify(self.slug or self.title or "resource", allow_unicode=True) or "resource"
        candidate = base_slug
        counter = 2
        resources = LessonResource.objects.filter(lesson=self.lesson).exclude(pk=self.pk)
        while resources.filter(slug=candidate).exists():
            candidate = f"{base_slug}-{counter}"
            counter += 1
        self.slug = candidate
        super().save(*args, **kwargs)

    @property
    def module(self):
        return self.lesson.module

    @property
    def course(self):
        return self.lesson.module.course

    @property
    def youtube_url(self):
        return self.embed_url or self.external_url if self.content_type == LessonResourceType.VIDEO else ""

    def get_youtube_embed_url(self):
        raw_url = (self.embed_url or self.external_url or "").strip()
        if not raw_url:
            return ""
        video_id = None
        try:
            parsed = urlparse(raw_url)
            host = (parsed.netloc or "").lower().replace("www.", "")
            if host in ("youtube.com", "m.youtube.com"):
                if parsed.path == "/watch":
                    video_id = (parse_qs(parsed.query).get("v") or [None])[0]
                elif parsed.path.startswith(("/shorts/", "/live/", "/embed/")):
                    video_id = parsed.path.split("/", 2)[2]
            elif host == "youtu.be":
                video_id = parsed.path.lstrip("/").split("/", 1)[0]
        except Exception:
            video_id = None
        if not video_id:
            match = re.search(r"(?:v=|youtu\.be/|/embed/|/shorts/|/live/)([a-zA-Z0-9_-]{11})", raw_url)
            video_id = match.group(1) if match else None
        return f"https://www.youtube.com/embed/{video_id}" if video_id and re.fullmatch(r"[a-zA-Z0-9_-]{11}", video_id) else ""

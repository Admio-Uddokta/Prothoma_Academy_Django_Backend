
from django.db import transaction
from django.utils.text import slugify
from apps.lessons.models import Lesson, LessonResource, LessonResourceType, Module
from rest_framework import serializers
import json

from .models import ModuleVideoLecture


class ModuleVideoLectureSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()
    youtube_embed_url = serializers.SerializerMethodField()

    class Meta:
        model = ModuleVideoLecture
        fields = (
            "id",
            "module",
            "title",
            "slug",
            "description",
            "order",
            "is_preview",
            "is_published",
            "file",
            "file_url",
            "external_url",
            "embed_url",
            "youtube_embed_url",
            "duration_seconds",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "slug", "file_url", "youtube_embed_url", "created_at", "updated_at")

    def get_file_url(self, obj):
        if not obj.file:
            return ""
        request = self.context.get("request")
        url = obj.file.url
        return request.build_absolute_uri(url) if request else url

    def get_youtube_embed_url(self, obj):
        return obj.get_youtube_embed_url()

    def update(self, instance, validated_data):
        uploaded_file = validated_data.get("file")
        new_external_url = validated_data.get("external_url")
        new_embed_url = validated_data.get("embed_url")
        if uploaded_file:
            if "external_url" not in validated_data:
                validated_data["external_url"] = ""
            if "embed_url" not in validated_data:
                validated_data["embed_url"] = ""
        elif (new_external_url or new_embed_url) and "file" not in validated_data:
            validated_data["file"] = None
        return super().update(instance, validated_data)


class ModuleSerializer(serializers.ModelSerializer):
    slug = serializers.SlugField(read_only=True)
    lesson_count = serializers.IntegerField(source="lessons.count", read_only=True)
    video_lecture_count = serializers.IntegerField(source="video_lectures.count", read_only=True)
    class Meta:
        model = Module
        fields = (
            "id",
            "title",
            "description",
            "order",
            "is_published",
            "slug",
            "lesson_count",
            "video_lecture_count",
        )
        read_only_fields = ("id", "course", "slug", "lesson_count", "video_lecture_count")


    def _generate_unique_slug(self, title):
        base_slug = slugify(title) or "module"
        slug = base_slug
        counter = 2
        while Module.objects.filter(slug=slug).exists():
            slug = f"{base_slug}-{counter}"
            counter += 1
        return slug

    def create(self, validated_data):
        course = validated_data["course"]
        validated_data["slug"] = self._generate_unique_slug(validated_data["title"])
        return Module.objects.create(**validated_data)

    def update(self, instance, validated_data):
        if "title" in validated_data:
            instance.slug = self._generate_unique_slug(validated_data["title"])
        return super().update(instance, validated_data)


class LessonResourceSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()
    youtube_embed_url = serializers.SerializerMethodField()
    youtube_url = serializers.ReadOnlyField()

    class Meta:
        model = LessonResource
        fields = (
            "id",
            "title",
            "slug",
            "content_type",
            "order",
            "is_preview",
            "is_published",
            "text_content",
            "file_url",
            "youtube_url",
            "youtube_embed_url",
            "external_url",
            "embed_url",
            "created_at",
        )

    def get_file_url(self, obj):
        if not obj.file:
            return ""
        request = self.context.get("request")
        url = obj.file.url
        if request is not None:
            return request.build_absolute_uri(url)
        return url

    def get_youtube_embed_url(self, obj):
        return obj.get_youtube_embed_url()


class LessonSerializer(serializers.ModelSerializer):
    resources = LessonResourceSerializer(many=True, read_only=True)
    module_title = serializers.CharField(source="module.title", read_only=True)
    module_name = serializers.CharField(source="module.title", read_only=True)
    course_id = serializers.IntegerField(source="module.course.id", read_only=True)
    course_title = serializers.CharField(source="module.course.name", read_only=True)
    course_name = serializers.CharField(source="module.course.name", read_only=True)
    course_slug = serializers.CharField(source="module.course.slug", read_only=True)

    class Meta:
        model = Lesson
        fields = (
            "id",
            "module",
            "module_title",
            "module_name",
            "course_id",
            "course_title",
            "course_name",
            "course_slug",
            "title",
            "slug",
            "description",
            "body_content",
            "order",
            "is_preview",
            "is_published",
            "created_at",
            "updated_at",
            "resources",
        )
        read_only_fields = ("id", "slug", "created_at", "updated_at", "resources")


class LessonCreateSerializer(serializers.ModelSerializer):
    resources = serializers.JSONField(required=False, write_only=True, default=list)

    class Meta:
        model = Lesson
        fields = (
            "id",
            "module",
            "title",
            "description",
            "body_content",
            "order",
            "is_preview",
            "is_published",
            "resources",
        )
        read_only_fields = ("id",)

    def validate_module(self, module):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        teacher_profile = getattr(user, "teacher_profile", None)

        if user and user.is_staff:
            return module

        if teacher_profile and not (
            module.course.teachers.filter(pk=teacher_profile.pk).exists()
        ):
            raise serializers.ValidationError("You can only add lessons to your own modules.")
        return module

    @staticmethod
    def _extract_external_url(resource_data):
        return (
            resource_data.get("external_url", "")
            or resource_data.get("web_url", "")
            or resource_data.get("youtube_url", "")
            or resource_data.get("video_url", "")
        )

    def validate_resources(self, resources):
        if resources in (None, ""):
            return []
        if isinstance(resources, str):
            try:
                resources = json.loads(resources)
            except Exception:
                raise serializers.ValidationError("resources must be valid JSON.")
        if not isinstance(resources, list):
            raise serializers.ValidationError("resources must be a list of media items.")
        allowed_types = {choice[0] for choice in LessonResourceType.choices}
        allowed_types.add("youtube")
        for resource in resources:
            content_type = str(resource.get("content_type") or LessonResourceType.TEXT).strip().lower()
            if content_type not in allowed_types:
                raise serializers.ValidationError(f"Unsupported content_type '{content_type}'.")
            if content_type == "youtube" and not (resource.get("youtube_url") or resource.get("external_url")):
                raise serializers.ValidationError("YouTube media items require a youtube_url or external_url.")
            if content_type == LessonResourceType.WEB_URL and not str(
                resource.get("external_url") or resource.get("web_url") or ""
            ).strip():
                raise serializers.ValidationError("Web URL items require an external_url or web_url.")
        return resources

    @transaction.atomic
    def create(self, validated_data):
        resources = validated_data.pop("resources", [])
        lesson = Lesson.objects.create(**validated_data)

        request = self.context.get("request")
        files = getattr(request, "FILES", {})

        for index, resource_data in enumerate(resources, start=1):
            file_key = (resource_data.get("file_key") or "").strip()
            uploaded_file = files.get(file_key) if file_key else None

            content_type = str(resource_data.get("content_type") or LessonResourceType.TEXT).strip().lower()
            if content_type == "youtube":
                content_type = LessonResourceType.VIDEO
            text_content = resource_data.get("text_content", "")
            external_url = self._extract_external_url(resource_data)
            embed_url = resource_data.get("embed_url", "")

            if content_type == LessonResourceType.VIDEO and not embed_url:
                embed_url = external_url

            kwargs = {
                "lesson": lesson,
                "title": (resource_data.get("title") or "Untitled").strip() or "Untitled",
                "content_type": content_type,
                "order": int(resource_data.get("order") or index),
                "is_preview": bool(resource_data.get("is_preview", lesson.is_preview)),
                "is_published": bool(resource_data.get("is_published", True)),
                "text_content": text_content,
                "external_url": external_url,
                "embed_url": embed_url,
                "duration_seconds": int(resource_data.get("duration_seconds") or 0),
            }
            resource = LessonResource.objects.create(**kwargs)

            if uploaded_file:
                resource.file = uploaded_file
                resource.save(update_fields=["file"])

        return lesson

    @transaction.atomic
    def update(self, instance, validated_data):
        resources_data = validated_data.pop("resources", None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if resources_data is not None:
            request = self.context.get("request")
            files = getattr(request, "FILES", {})

            existing_resources = {r.id: r for r in instance.resources.all()}
            incoming_ids = set()
            for resource_data in resources_data:
                try:
                    r_id = int(resource_data.get("id"))
                except (TypeError, ValueError):
                    continue
                if r_id in existing_resources:
                    incoming_ids.add(r_id)

            for r_id, r in existing_resources.items():
                if r_id not in incoming_ids:
                    r.delete()

            for index, resource_data in enumerate(resources_data, start=1):
                try:
                    r_id = int(resource_data.get("id"))
                except (TypeError, ValueError):
                    r_id = None
                file_key = (resource_data.get("file_key") or "").strip()
                uploaded_file = files.get(file_key) if file_key else None

                content_type = str(resource_data.get("content_type") or LessonResourceType.TEXT).strip().lower()
                if content_type == "youtube":
                    content_type = LessonResourceType.VIDEO
                text_content = resource_data.get("text_content", "")
                external_url = self._extract_external_url(resource_data)
                embed_url = resource_data.get("embed_url", "")

                if content_type == LessonResourceType.VIDEO and not embed_url:
                    embed_url = external_url

                if r_id and r_id in existing_resources:
                    resource = existing_resources[r_id]
                    old_external_url = resource.external_url
                    old_embed_url = resource.embed_url
                    resource.title = (resource_data.get("title") or "Untitled").strip() or "Untitled"
                    resource.content_type = content_type
                    resource.order = int(resource_data.get("order") or index)
                    resource.is_preview = bool(resource_data.get("is_preview", instance.is_preview))
                    resource.is_published = bool(resource_data.get("is_published", True))
                    resource.text_content = text_content
                    resource.external_url = external_url
                    resource.embed_url = embed_url
                    resource.duration_seconds = int(resource_data.get("duration_seconds") or 0)

                    explicit_clear = bool(resource_data.get("clear_file")) or (
                        "file" in resource_data
                        and resource_data.get("file") in (None, "")
                        and not resource_data.get("file_url")
                    )
                    switched_to_non_file_type = content_type in (
                        LessonResourceType.TEXT,
                        LessonResourceType.MCQ,
                        LessonResourceType.EXTERNAL_LINK,
                        LessonResourceType.EMBED,
                        LessonResourceType.WEB_URL,
                    )
                    switched_to_link = bool(
                        (external_url and external_url != old_external_url)
                        or (embed_url and embed_url != old_embed_url)
                    )

                    if uploaded_file:
                        resource.file = uploaded_file
                    elif explicit_clear or switched_to_non_file_type or switched_to_link:
                        resource.file = None
                    resource.save()
                else:
                    kwargs = {
                        "lesson": instance,
                        "title": (resource_data.get("title") or "Untitled").strip() or "Untitled",
                        "content_type": content_type,
                        "order": int(resource_data.get("order") or index),
                        "is_preview": bool(resource_data.get("is_preview", instance.is_preview)),
                        "is_published": bool(resource_data.get("is_published", True)),
                        "text_content": text_content,
                        "external_url": external_url,
                        "embed_url": embed_url,
                        "duration_seconds": int(resource_data.get("duration_seconds") or 0),
                    }
                    resource = LessonResource.objects.create(**kwargs)

                    if uploaded_file:
                        resource.file = uploaded_file
                        resource.save(update_fields=["file"])

        return instance

    def to_internal_value(self, data):
        if hasattr(data, '_mutable'):
            was_mutable = data._mutable
            data._mutable = True
            if data.get("module_id") and not data.get("module"):
                data["module"] = data.get("module_id")
            data._mutable = was_mutable
            mutable_data = data
        else:
            mutable_data = dict(data)
            if mutable_data.get("module_id") and not mutable_data.get("module"):
                mutable_data["module"] = mutable_data.get("module_id")
        return super().to_internal_value(mutable_data)

from rest_framework import serializers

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

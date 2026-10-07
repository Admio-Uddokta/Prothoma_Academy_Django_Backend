import json

from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from .models import (
    Lesson,
    LessonResource,
    LessonResourceType,
    Module,
)


def _serialize_resource(resource):
    file_url = resource.file.url if resource.file else ""
    youtube_embed_url = resource.get_youtube_embed_url()
    content_type = resource.content_type
    if content_type == LessonResourceType.VIDEO and youtube_embed_url:
        content_type = "youtube"

    external_url = resource.external_url or ""

    if resource.content_type == LessonResourceType.IMAGE:
        image_url = file_url or external_url
    else:
        image_url = ""

    if resource.content_type == LessonResourceType.AUDIO:
        audio_url = file_url or external_url
    else:
        audio_url = ""

    if resource.content_type == LessonResourceType.VIDEO:
        video_url = file_url or external_url
    else:
        video_url = ""

    return {
        "ok": True,
        "id": resource.id,
        "lesson_id": resource.lesson_id,
        "module_id": resource.lesson.module_id,
        "title": resource.title,
        "content_type": content_type,
        "text_content": resource.text_content or "",
        "file_url": file_url,
        "image_url": image_url,
        "audio_url": audio_url,
        "video_url": video_url,
        "youtube_url": external_url if resource.get_youtube_embed_url() else "",
        "youtube_embed_url": youtube_embed_url,
        "external_url": external_url,
        "embed_url": resource.embed_url or "",
        "duration_seconds": resource.duration_seconds,
        "created_at": resource.created_at.isoformat(),
    }


def _parse_api_payload(request):
    if request.content_type and "multipart" in request.content_type:
        return request.POST, request.FILES, None
    try:
        data = json.loads(request.body or "{}")
        return data, {}, None
    except Exception:
        return None, None, JsonResponse({"ok": False, "error": "Invalid body"}, status=400)


def _build_resource_slug(title, lesson):
    base = (title or "resource").strip().lower().replace(" ", "-")
    base = "".join(ch for ch in base if ch.isalnum() or ch == "-").strip("-") or "resource"
    slug = base
    counter = 2
    while lesson.resources.exclude(pk=getattr(lesson, "pk", None)).filter(slug=slug).exists():
        slug = f"{base}-{counter}"
        counter += 1
    return slug


@require_http_methods(["POST"])
def api_ic_create(request, module_id):
    module = get_object_or_404(Module, id=module_id)
    from apps.content.services import ensure_primary_lesson
    lesson = ensure_primary_lesson(module)
    data, files, error = _parse_api_payload(request)
    if error:
        return error

    resource = LessonResource(
        lesson=lesson,
        title=(data.get("title") or "Untitled").strip() or "Untitled",
        content_type=data.get("content_type", LessonResourceType.TEXT),
        order=lesson.resources.count() + 1,
        is_preview=lesson.is_preview,
        is_published=True,
        text_content=data.get("text_content", ""),
        external_url=data.get("youtube_url") or data.get("external_url") or "",
        embed_url=data.get("embed_url") or "",
    )

    uploaded_file = files.get("image") or files.get("audio") or files.get("video") or files.get("file")
    if uploaded_file:
        resource.file = uploaded_file

    if resource.content_type == LessonResourceType.VIDEO and data.get("video_url"):
        resource.external_url = data.get("video_url")

    resource.slug = _build_resource_slug(resource.title, lesson)
    resource.save()
    return JsonResponse(_serialize_resource(resource), status=201)

import json

from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from .models import (
    Course,
    Lesson,
    LessonResource,
    LessonResourceType,
    Module,
)
from .services import (
    has_course_access,
)


def get_course_content(request, content_id):
    content = get_object_or_404(LessonResource.objects.select_related("lesson", "lesson__module", "lesson__module__course"), id=content_id)

    if not (
        has_course_access(request.user, content.lesson.module.course)
        or content.is_preview
        or content.lesson.is_preview
    ):
        return JsonResponse({"detail": "Access denied."}, status=403)

    return JsonResponse(_serialize_resource(content))


def get_lesson_resource(request, content_id):
    return get_course_content(request, content_id)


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
def api_subject_save(request, module_id):
    module = get_object_or_404(Module, id=module_id)
    data, _, error = _parse_api_payload(request)
    if error:
        return error

    lesson = data.get("lesson_id") and Lesson.objects.filter(id=data.get("lesson_id")).first()
    if lesson is None:
        from apps.content.services import ensure_primary_lesson
        lesson = ensure_primary_lesson(module)
    module.title = (data.get("title") or module.title).strip() or module.title
    module.body_content = data.get("body_content", module.body_content or "")
    if lesson:
        lesson.title = module.title
        lesson.body_content = module.body_content
    module.save(update_fields=["title", "body_content", "updated_at"])
    if lesson:
        lesson.save(update_fields=["title", "body_content", "updated_at"])

    return JsonResponse(
        {
            "ok": True,
            "module": {
                "id": module.id,
                "title": module.title,
                "body_content": module.body_content,
                "updated_at": module.updated_at.isoformat() if module.updated_at else "",
            },
        }
    )


@require_http_methods(["POST"])
def api_lesson_save(request, lesson_id):
    lesson = get_object_or_404(Lesson.objects.select_related("module"), id=lesson_id)
    data, _, error = _parse_api_payload(request)
    if error:
        return error

    lesson.title = (data.get("title") or lesson.title).strip() or lesson.title
    lesson.body_content = data.get("body_content", lesson.body_content or "")
    lesson.save(update_fields=["title", "body_content", "updated_at"])

    return JsonResponse(
        {
            "ok": True,
            "lesson": {
                "id": lesson.id,
                "title": lesson.title,
                "body_content": lesson.body_content,
                "updated_at": lesson.updated_at.isoformat() if lesson.updated_at else "",
            },
        }
    )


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


@require_http_methods(["POST"])
def api_lesson_ic_create(request, lesson_id):
    lesson = get_object_or_404(Lesson, id=lesson_id)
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


@require_http_methods(["POST"])
def api_ic_update(request, ic_id):
    resource = get_object_or_404(LessonResource, id=ic_id)
    data, files, error = _parse_api_payload(request)
    if error:
        return error

    if "content_type" in data:
        resource.content_type = data["content_type"]
    if "title" in data:
        resource.title = (data.get("title") or resource.title).strip() or resource.title
    if "text_content" in data:
        resource.text_content = data["text_content"]
    if "youtube_url" in data:
        resource.external_url = data["youtube_url"]
    if "external_url" in data:
        resource.external_url = data["external_url"]
    if "embed_url" in data:
        resource.embed_url = data["embed_url"]
    if "video_url" in data and data["video_url"]:
        resource.external_url = data["video_url"]

    uploaded_file = files.get("image") or files.get("audio") or files.get("video") or files.get("file")
    if uploaded_file:
        resource.file = uploaded_file

    if not resource.slug:
        resource.slug = _build_resource_slug(resource.title, resource.lesson)
    resource.save()
    return JsonResponse(_serialize_resource(resource))


@require_http_methods(["POST"])
def api_ic_delete(request, ic_id):
    resource = get_object_or_404(LessonResource, id=ic_id)
    resource.delete()
    return JsonResponse({"ok": True})

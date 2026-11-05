from django.db.models import Prefetch

from apps.lessons.models import Lesson, LessonResource, Module


def ensure_primary_lesson(module):
    lesson = module.lessons.order_by("order", "created_at").first()
    if lesson:
        return lesson

    return Lesson.objects.create(
        module=module,
        title=module.title,
        slug=module.slug,
        description=module.description or "",
        body_content=module.body_content or "",
        order=1,
        is_published=True,
        is_preview=module.course.is_free,
    )


def visible_lessons_qs():
    visible_lesson_resources = LessonResource.objects.filter(is_published=True).order_by("order", "created_at")
    return Lesson.objects.filter(is_published=True).order_by("order", "created_at").prefetch_related(
        Prefetch("resources", queryset=visible_lesson_resources),
        "mcqs",
    )


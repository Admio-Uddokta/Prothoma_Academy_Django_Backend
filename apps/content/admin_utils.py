from django.contrib import admin
from django.utils.html import format_html

from apps.courses.models import Category


def tone_badge(label, tone="slate"):
    palette = {
        "slate": ("#0f172a", "#f8fafc", "#cbd5e1"),
        "teal": ("#115e59", "#ccfbf1", "#99f6e4"),
        "emerald": ("#166534", "#dcfce7", "#86efac"),
        "amber": ("#92400e", "#fef3c7", "#fcd34d"),
        "rose": ("#9f1239", "#ffe4e6", "#fda4af"),
        "blue": ("#1d4ed8", "#dbeafe", "#93c5fd"),
        "violet": ("#6d28d9", "#ede9fe", "#c4b5fd"),
    }
    text, background, border = palette.get(tone, palette["slate"])
    return format_html(
        '<span style="display:inline-flex;align-items:center;border-radius:999px;'
        'padding:0.3rem 0.65rem;font-size:0.75rem;font-weight:700;line-height:1;'
        'color:{};background:{};border:1px solid {};">{}</span>',
        text,
        background,
        border,
        label,
    )


def object_link(url, label, new_tab=False):
    target = ' target="_blank" rel="noreferrer"' if new_tab else ""
    return format_html(
        '<a href="{}"{} style="display:inline-flex;align-items:center;border-radius:999px;'
        'padding:0.35rem 0.75rem;font-size:0.75rem;font-weight:700;text-decoration:none;'
        'border:1px solid rgba(148,163,184,.35);background:rgba(248,250,252,.92);color:#0f172a;">{}</a>',
        url,
        target,
        label,
    )


class CourseCategoryFilter(admin.SimpleListFilter):
    title = "category"
    parameter_name = "category"

    def lookups(self, request, model_admin):
        return Category.objects.values_list("id", "name")

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(subcategory__category_id=self.value())
        return queryset


class RelatedCourseCategoryFilter(admin.SimpleListFilter):
    title = "course category"
    parameter_name = "course_category"

    def lookups(self, request, model_admin):
        return Category.objects.values_list("id", "name")

    def queryset(self, request, queryset):
        if not self.value():
            return queryset

        lookup_map = {
            "module": "course__subcategory__category_id",
            "lesson": "module__course__subcategory__category_id",
            "lessonresource": "lesson__module__course__subcategory__category_id",
            "courseenrollment": "course__subcategory__category_id",
            "paymentsubmission": "course__subcategory__category_id",
            "coursemcq": "lesson__module__course__subcategory__category_id",
            "mcqattempt": "mcq__lesson__module__course__subcategory__category_id",
            "modulepurchase": "course__subcategory__category_id",
        }
        lookup = lookup_map.get(model_admin.model._meta.model_name)
        if lookup:
            return queryset.filter(**{lookup: self.value()})
        return queryset


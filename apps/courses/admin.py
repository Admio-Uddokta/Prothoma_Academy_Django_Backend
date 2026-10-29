from django.contrib import admin
from django.db.models import Count, Q
from unfold.admin import ModelAdmin, TabularInline

from apps.content.admin_utils import CourseCategoryFilter, tone_badge
from apps.courses.models import (
    Bundle,
    BundleCourse,
    Category,
    Course,
    CourseCertificate,
    CourseHighlight,
    Subcategory,
)


class CourseHighlightInline(TabularInline):
    model = CourseHighlight
    extra = 1


@admin.register(Category)
class CategoryAdmin(ModelAdmin):
    list_display = ("id", "name", "subcategory_total", "course_total", "created_at")
    search_fields = ("name", "slug", "description")
    readonly_fields = ("slug",)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            subcategory_total=Count("subcategories", distinct=True),
            course_total=Count("subcategories__courses", distinct=True),
        )

    @admin.display(description="Subcategories", ordering="subcategory_total")
    def subcategory_total(self, obj):
        return obj.subcategory_total

    @admin.display(description="Courses", ordering="course_total")
    def course_total(self, obj):
        return obj.course_total


@admin.register(Subcategory)
class SubcategoryAdmin(ModelAdmin):
    list_display = ("name", "category", "course_total", "created_at")
    list_filter = ("category",)
    search_fields = ("name", "slug", "category__name", "description")
    autocomplete_fields = ("category",)
    readonly_fields = ("slug",)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("category").annotate(course_total=Count("courses"))

    @admin.display(description="Courses", ordering="course_total")
    def course_total(self, obj):
        return obj.course_total


@admin.register(Course)
class CourseAdmin(ModelAdmin):
    list_display = (
        "id",
        "name",
        "subcategory",
        "price_display",
        "module_total",
        "lesson_total",
        "resource_total",
        "enrollment_total",
        "created_at",
    )
    list_filter = (CourseCategoryFilter, "subcategory", "created_at")
    search_fields = ("name", "slug", "description", "subcategory__name", "subcategory__category__name")
    autocomplete_fields = ("subcategory", "teacher")
    readonly_fields = ("slug", "module_total", "lesson_total", "resource_total", "enrollment_count")
    date_hierarchy = "created_at"
    inlines = [CourseHighlightInline]

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("subcategory", "subcategory__category")
            .annotate(
                module_total=Count("modules", distinct=True),
                lesson_total=Count("modules__lessons", distinct=True),
                resource_total=Count("modules__lessons__resources", filter=Q(modules__lessons__resources__is_published=True), distinct=True),
                enrollment_total=Count("enrollments", filter=Q(enrollments__status="active"), distinct=True),
            )
        )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "teacher":
            from apps.teacher_dashboard.models import TeacherProfile

            kwargs["queryset"] = TeacherProfile.objects.select_related("user").all()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    @admin.display(description="Price", ordering="price")
    def price_display(self, obj):
        return tone_badge("Free", "emerald") if obj.is_free else tone_badge(f"৳{obj.price}", "violet")

    @admin.display(description="Modules", ordering="module_total")
    def module_total(self, obj):
        return obj.module_total

    @admin.display(description="Lessons", ordering="lesson_total")
    def lesson_total(self, obj):
        return obj.lesson_total

    @admin.display(description="Resources", ordering="resource_total")
    def resource_total(self, obj):
        return obj.resource_total

    @admin.display(description="Enrollments", ordering="enrollment_total")
    def enrollment_total(self, obj):
        return obj.enrollment_total


@admin.register(CourseCertificate)
class CourseCertificateAdmin(ModelAdmin):
    list_display = ("user", "course", "certificate_code", "issued_at")
    list_filter = ("issued_at", "course")
    search_fields = ("user__email", "course__name", "certificate_code")
    autocomplete_fields = ("user", "course")


class BundleCourseInline(TabularInline):
    model = BundleCourse
    extra = 1
    autocomplete_fields = ("course",)


@admin.register(Bundle)
class BundleAdmin(ModelAdmin):
    list_display = ("id", "name", "price", "is_published")
    list_filter = ("is_published",)
    search_fields = ("name", "description")
    inlines = [BundleCourseInline]

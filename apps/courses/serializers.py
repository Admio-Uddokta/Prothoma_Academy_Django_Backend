from rest_framework import serializers
from django.db.models import Q
from apps.courses.models import Category, Subcategory, Course, Bundle, BundleCourse, CourseCertificate, CourseHighlight
from apps.mcqs.models import CourseCQ, CourseMCQ

class CategorySimpleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ("id", "name", "slug")


class SubcategorySimpleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Subcategory
        fields = ("id", "name", "slug")

class CategorySerializer(serializers.ModelSerializer):
    subcategories = SubcategorySimpleSerializer(many=True, read_only=True)

    class Meta:
        model = Category
        fields = ("id", "name", "slug", "subcategories")

class SubcategoryItemSerializer(serializers.ModelSerializer):
    """
    Subcategory representation for both flat listing and nested views.
    Includes parent category details and courses count.
    """
    category_id = serializers.IntegerField(source="category.id", read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    courses_count = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Subcategory
        fields = (
            "id",
            "name",
            "slug",
            "description",
            "category",
            "category_id",
            "category_name",
            "courses_count",
            "created_at",
        )

    def get_courses_count(self, obj):
        try:
            return obj.courses.count()
        except Exception:
            return 0


class CategorySubcategorySerializer(serializers.ModelSerializer):
    """
    Detailed Category serializer matching Figma Categories screen.
    Includes subcategory count and nested list of subcategories.
    """
    subcategories_count = serializers.SerializerMethodField(read_only=True)
    subcategories = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Category
        fields = (
            "id",
            "name",
            "slug",
            "description",
            "subcategories_count",
            "created_at",
            "subcategories",
        )

    def get_subcategories_count(self, obj):
        return obj.subcategories.count()

    def get_subcategories(self, obj):
        return SubcategoryItemSerializer(obj.subcategories.all(), many=True).data


class CategoryCreateUpdateSerializer(serializers.ModelSerializer):
    """
    Serializer for creating and updating Categories (Figma: Add Category modal).
    """
    name = serializers.CharField(max_length=255, required=True)
    description = serializers.CharField(required=False, allow_blank=True, default="")

    class Meta:
        model = Category
        fields = ("id", "name", "slug", "description", "created_at")
        read_only_fields = ("id", "slug", "created_at")

    def validate_name(self, value):
        name = value.strip()
        if not name:
            raise serializers.ValidationError("Category name cannot be empty.")
        qs = Category.objects.filter(name__iexact=name)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(f"A category named '{name}' already exists.")
        return name


class SubcategoryCreateUpdateSerializer(serializers.ModelSerializer):
    """
    Serializer for creating and updating Subcategories (Figma: Add Subcategory modal).
    """
    category = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        required=True
    )
    name = serializers.CharField(max_length=255, required=True)
    description = serializers.CharField(required=False, allow_blank=True, default="")

    class Meta:
        model = Subcategory
        fields = (
            "id",
            "name",
            "slug",
            "category",
            "description",
            "created_at",
        )
        read_only_fields = ("id", "slug", "created_at")

    def validate(self, attrs):
        category = attrs.get("category", getattr(self.instance, "category", None))
        name = attrs.get("name", getattr(self.instance, "name", None))

        if not category:
            raise serializers.ValidationError({"category": "Category is required."})

        if name:
            name = name.strip()
            attrs["name"] = name
            qs = Subcategory.objects.filter(category=category, name__iexact=name)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"name": f"A subcategory named '{name}' already exists in category '{category.name}'."}
                )
        return attrs


# Backward compatibility aliases
CategoryCreateSerializer = CategoryCreateUpdateSerializer
SubcategorySerializer = SubcategoryCreateUpdateSerializer



class CourseHighlightSerializer(serializers.ModelSerializer):
    class Meta:
        model = CourseHighlight
        fields = ("id", "text", "order")


class CourseListSerializer(serializers.ModelSerializer):
    category = serializers.SerializerMethodField(read_only=True)
    subcategory = SubcategorySimpleSerializer(read_only=True)
    cover_image_url = serializers.SerializerMethodField(read_only=True)
    is_free = serializers.BooleanField(read_only=True)
    modules_count = serializers.SerializerMethodField(read_only=True)
    mcq_count = serializers.SerializerMethodField()
    cq_count = serializers.SerializerMethodField()
    is_enrolled = serializers.SerializerMethodField(read_only=True)
    highlights = CourseHighlightSerializer(many=True, read_only=True)

    class Meta:
        model = Course
        fields = (
            "id",
            "name",
            "slug",
            "description",
            "cover_image_url",
            "price",
            "is_free",
            "enrollment_count",
            "is_published",
            "modules_count",
            "mcq_count",
            "cq_count",
            "category",
            "subcategory",
            "is_enrolled",
            "highlights",
        )

    def get_category(self, obj):
        subcategory = getattr(obj, "subcategory", None)
        category = getattr(subcategory, "category", None) if subcategory else None
        if not category:
            return None
        return {
            "id": category.id,
            "name": category.name,
            "slug": category.slug,
        }

    def get_modules_count(self, obj):
        try:
            return obj.modules.count()
        except Exception:
            return 0

    def get_mcq_count(self, obj):
        return CourseMCQ.objects.filter(
            Q(module__course_id=obj.pk) | Q(lesson__module__course_id=obj.pk)
        ).distinct().count()

    def get_cq_count(self, obj):
        return CourseCQ.objects.filter(
            Q(module__course_id=obj.pk) | Q(lesson__module__course_id=obj.pk)
        ).distinct().count()

    def get_cover_image_url(self, obj):
        if not obj.cover_image:
            return None
        request = self.context.get("request")
        url = obj.cover_image.url
        if request is not None:
            return request.build_absolute_uri(url)
        return url

    def get_is_enrolled(self, obj):
        enrolled_ids = self.context.get("enrolled_ids") or set()
        return obj.id in enrolled_ids


class CertificateSerializer(serializers.ModelSerializer):
    course_name = serializers.CharField(source="course.name", read_only=True)
    issued_at = serializers.DateTimeField(read_only=True)

    class Meta:
        model = CourseCertificate
        fields = ("id", "course", "course_name", "certificate_code", "issued_at")


class BundleCourseSimpleSerializer(serializers.ModelSerializer):
    cover_image_url = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Course
        fields = ("id", "name", "slug", "description", "price", "cover_image_url")

    def get_cover_image_url(self, obj):
        if not obj.cover_image:
            return None
        request = self.context.get("request")
        url = obj.cover_image.url
        if request is not None:
            return request.build_absolute_uri(url)
        return url


class StudentBundleSerializer(serializers.ModelSerializer):
    courses = BundleCourseSimpleSerializer(many=True, read_only=True)
    cover_image_url = serializers.SerializerMethodField(read_only=True)
    total_courses_count = serializers.IntegerField(read_only=True)
    total_module_count = serializers.IntegerField(read_only=True)
    total_lesson_count = serializers.IntegerField(read_only=True)
    total_cq_count = serializers.IntegerField(read_only=True)
    total_mcq_count = serializers.IntegerField(read_only=True)
    category = serializers.SerializerMethodField(read_only=True)
    subcategory = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Bundle
        fields = (
            "id",
            "name",
            "slug",
            "description",
            "cover_image_url",
            "price",
            "original_price",
            "is_published",
            "courses",
            "total_courses_count",
            "total_module_count",
            "total_lesson_count",
            "total_cq_count",
            "total_mcq_count",
            "category",
            "subcategory",
            "created_at",
            "updated_at",
        )
    
    def get_category(self, obj):
        first_course = obj.courses.first()
        if not first_course:
            return None
        subcategory = first_course.subcategory
        category = getattr(subcategory, "category", None) if subcategory else None
        if not category:
            return None
        return {
            "id": category.id,
            "name": category.name,
            "slug": category.slug,
        }

    def get_subcategory(self, obj):
        first_course = obj.courses.first()
        if not first_course:
            return None
        subcategory = first_course.subcategory
        if not subcategory:
            return None
        return {
            "id": subcategory.id,
            "name": subcategory.name,
            "slug": subcategory.slug,
        }

    def get_cover_image_url(self, obj):
        if not obj.cover_image:
            return None
        request = self.context.get("request")
        url = obj.cover_image.url
        if request is not None:
            return request.build_absolute_uri(url)
        return url

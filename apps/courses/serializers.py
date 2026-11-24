
from django.utils.text import slugify
from django.db import transaction
from apps.teacher_dashboard.models import TeacherProfile
from apps.lessons.models import Lesson, Module, ModuleVideoLecture
from apps.lessons.serializers import LessonResourceSerializer, ModuleVideoLectureSerializer
from apps.mcqs.models import CourseCQ, CourseMCQ
from apps.mcqs.serializers import CourseCQSerializer, CourseMCQListSerializer
from django.db.models import Count, Q
from django.db.models.functions import Coalesce
from rest_framework import serializers

from apps.access_management.common import HybridImageField
from apps.courses.models import Category, Subcategory, Course, Bundle, BundleCourse, CourseHighlight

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
    effective_price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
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
            "regular_price",
            "discounted_price",
            "effective_price",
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

    def _extract_course_ids(self):
        parent = self.parent
        if parent is not None and hasattr(parent, "instance") and parent.instance is not None:
            instances = parent.instance
            if hasattr(instances, "_result_cache") and instances._result_cache is not None:
                return [c.pk for c in instances._result_cache if hasattr(c, "pk")]
            if isinstance(instances, (list, tuple)):
                return [c.pk for c in instances if hasattr(c, "pk")]
            if hasattr(instances, "values_list"):
                return list(instances.values_list("pk", flat=True))
        if hasattr(self, "instance") and self.instance is not None:
            if hasattr(self.instance, "_result_cache") and self.instance._result_cache is not None:
                return [c.pk for c in self.instance._result_cache if hasattr(c, "pk")]
            if isinstance(self.instance, (list, tuple)):
                return [c.pk for c in self.instance if hasattr(c, "pk")]
            if hasattr(self.instance, "pk"):
                return [self.instance.pk]
        return []

    def _get_mcq_counts_map(self):
        if "mcq_counts_map" in self.context:
            return self.context["mcq_counts_map"]
        course_ids = self._extract_course_ids()
        if not course_ids:
            return {}
        mcq_counts = (
            CourseMCQ.objects.filter(
                Q(module__course_id__in=course_ids) | Q(lesson__module__course_id__in=course_ids)
            )
            .annotate(cid=Coalesce("module__course_id", "lesson__module__course_id"))
            .values("cid")
            .annotate(total=Count("id", distinct=True))
        )
        counts_map = {row["cid"]: row["total"] for row in mcq_counts}
        self.context["mcq_counts_map"] = counts_map
        return counts_map

    def _get_cq_counts_map(self):
        if "cq_counts_map" in self.context:
            return self.context["cq_counts_map"]
        course_ids = self._extract_course_ids()
        if not course_ids:
            return {}
        cq_counts = (
            CourseCQ.objects.filter(module__course_id__in=course_ids)
            .values("module__course_id")
            .annotate(total=Count("id", distinct=True))
        )
        counts_map = {row["module__course_id"]: row["total"] for row in cq_counts}
        self.context["cq_counts_map"] = counts_map
        return counts_map

    def get_modules_count(self, obj):
        if hasattr(obj, "modules_count_annotated"):
            return obj.modules_count_annotated
        if hasattr(obj, "_prefetched_objects_cache") and "modules" in obj._prefetched_objects_cache:
            return len(obj.modules.all())
        try:
            return obj.modules.count()
        except Exception:
            return 0

    def get_mcq_count(self, obj):
        if hasattr(obj, "mcq_count_annotated"):
            return obj.mcq_count_annotated
        counts_map = self._get_mcq_counts_map()
        if counts_map is not None and obj.pk in counts_map:
            return counts_map[obj.pk]
        if counts_map:
            return 0
        return CourseMCQ.objects.filter(
            Q(module__course_id=obj.pk) | Q(lesson__module__course_id=obj.pk)
        ).distinct().count()

    def get_cq_count(self, obj):
        if hasattr(obj, "cq_count_annotated"):
            return obj.cq_count_annotated
        counts_map = self._get_cq_counts_map()
        if counts_map is not None and obj.pk in counts_map:
            return counts_map[obj.pk]
        if counts_map:
            return 0
        return CourseCQ.objects.filter(module__course_id=obj.pk).distinct().count()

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



class BundleCourseSimpleSerializer(serializers.ModelSerializer):
    cover_image_url = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Course
        fields = ("id", "name", "slug", "description", "price", "regular_price", "discounted_price", "cover_image_url")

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
    price = serializers.DecimalField(source="discounted_price", max_digits=10, decimal_places=2, read_only=True)
    original_price = serializers.DecimalField(source="regular_price", max_digits=10, decimal_places=2, read_only=True)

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
            "regular_price",
            "discounted_price",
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
        if obj.category_id:
            category = getattr(obj, "category", None)
            if category:
                return {"id": category.id, "name": category.name, "slug": category.slug}
            return None
        if hasattr(obj, "_prefetched_objects_cache") and "courses" in obj._prefetched_objects_cache:
            courses = list(obj.courses.all())
            first_course = courses[0] if courses else None
        else:
            first_course = obj.courses.first()
        if not first_course:
            return None
        subcategory = getattr(first_course, "subcategory", None)
        category = getattr(subcategory, "category", None) if subcategory else None
        if not category:
            return None
        return {
            "id": category.id,
            "name": category.name,
            "slug": category.slug,
        }

    def get_subcategory(self, obj):
        if obj.subcategory_id:
            subcategory = getattr(obj, "subcategory", None)
            if subcategory:
                return {"id": subcategory.id, "name": subcategory.name, "slug": subcategory.slug}
            return None
        if hasattr(obj, "_prefetched_objects_cache") and "courses" in obj._prefetched_objects_cache:
            courses = list(obj.courses.all())
            first_course = courses[0] if courses else None
        else:
            first_course = obj.courses.first()
        if not first_course:
            return None
        subcategory = getattr(first_course, "subcategory", None)
        if not subcategory:
            return None
        return {
            "id": subcategory.id,
            "name": subcategory.name,
            "slug": subcategory.slug,
        }

    def get_cover_image_url(self, obj):
        if not obj.cover_image:
            return obj.cover_image_url or None
        request = self.context.get("request")
        url = obj.cover_image.url
        if request is not None:
            return request.build_absolute_uri(url)
        return url


class BundleCourseAdminSerializer(serializers.ModelSerializer):
    category = serializers.SerializerMethodField()
    subcategory = serializers.SerializerMethodField()
    cover_image_url = serializers.SerializerMethodField()
    effective_price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Course
        fields = (
            "id", "name", "slug", "description", "cover_image_url", "price",
            "regular_price", "discounted_price", "effective_price", "is_published",
            "category", "subcategory",
        )

    def get_category(self, obj):
        category = obj.subcategory.category
        return {"id": category.id, "name": category.name, "slug": category.slug}

    def get_subcategory(self, obj):
        subcategory = obj.subcategory
        return {"id": subcategory.id, "name": subcategory.name, "slug": subcategory.slug}

    def get_cover_image_url(self, obj):
        if not obj.cover_image:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(obj.cover_image.url) if request else obj.cover_image.url


class BundleAdminSerializer(serializers.ModelSerializer):
    courses = BundleCourseAdminSerializer(many=True, read_only=True)
    course_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), write_only=True, required=False)
    regular_price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    discounted_price = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True, min_value=0)
    category_id = serializers.PrimaryKeyRelatedField(source="category", queryset=Category.objects.all(), write_only=True, required=False, allow_null=True)
    subcategory_id = serializers.PrimaryKeyRelatedField(source="subcategory", queryset=Subcategory.objects.select_related("category"), write_only=True, required=False, allow_null=True)
    category = serializers.SerializerMethodField(read_only=True)
    subcategory = serializers.SerializerMethodField(read_only=True)
    cover_image = HybridImageField(required=False, allow_null=True)
    cover_image_url = serializers.URLField(required=False, allow_blank=True, max_length=1000)

    class Meta:
        model = Bundle
        fields = (
            "id", "name", "slug", "description", "cover_image", "cover_image_url",
            "category", "category_id", "subcategory", "subcategory_id", "regular_price",
            "discounted_price", "is_published", "courses", "course_ids", "created_at", "updated_at",
        )
        read_only_fields = ("id", "slug", "created_at", "updated_at")

    def get_category(self, obj):
        category = obj.category if obj.category_id else (obj.courses.select_related("subcategory__category").first().subcategory.category if obj.courses.exists() else None)
        if not category:
            return None
        return {"id": category.id, "name": category.name, "slug": category.slug}

    def get_subcategory(self, obj):
        subcategory = obj.subcategory if obj.subcategory_id else (obj.courses.select_related("subcategory").first().subcategory if obj.courses.exists() else None)
        if not subcategory:
            return None
        return {"id": subcategory.id, "name": subcategory.name, "slug": subcategory.slug}

    def validate(self, attrs):
        if "cover_image" in attrs and "cover_image_url" not in attrs:
            attrs["cover_image_url"] = ""
        elif attrs.get("cover_image_url"):
            attrs["cover_image"] = None

        category = attrs.get("category", getattr(self.instance, "category", None))
        subcategory = attrs.get("subcategory", getattr(self.instance, "subcategory", None))
        if subcategory and not category:
            raise serializers.ValidationError({"message": "Select a category before selecting a subcategory."})
        if subcategory and category and subcategory.category_id != category.id:
            raise serializers.ValidationError({"message": "Please choose a subcategory that belongs to the selected category."})

        course_ids = attrs.get("course_ids")
        selected_courses = None
        if course_ids is not None:
            if len(course_ids) != len(set(course_ids)):
                raise serializers.ValidationError({"message": "Each course can only be selected once. Please remove duplicates."})
            courses = Course.objects.filter(id__in=course_ids).select_related("subcategory__category")
            found_ids = set(courses.values_list("id", flat=True))
            missing_ids = sorted(set(course_ids) - found_ids)
            if missing_ids:
                raise serializers.ValidationError({"message": "Some selected courses could not be found. Please check your selections and try again."})
            for course in courses:
                if category and course.subcategory.category_id != category.id:
                    raise serializers.ValidationError({"message": f"Course {course.name} is outside the selected category."})
            selected_courses = list(courses)
            draft_course_ids = [course.id for course in selected_courses if not course.is_published]
            draft_course_names = [course.name for course in selected_courses if not course.is_published]
            if draft_course_ids:
                raise serializers.ValidationError({
                    "message": f"Draft courses cannot be added to a bundle: {draft_course_names}."
                })
            user = self.context.get("request").user if self.context.get("request") else None
            profile = getattr(user, "teacher_profile", None) if user else None
            if user and not (user.is_staff or user.is_superuser or getattr(user, "role", "") in ("admin", "super_admin")):
                if not profile:
                    raise serializers.ValidationError({"message": "Teacher profile not found."})
                owned_ids = set(Course.objects.filter(id__in=course_ids).filter(
                    Q(teacher=profile) | Q(teachers=profile)
                ).values_list("id", flat=True).distinct())
                if owned_ids != set(course_ids):
                    raise serializers.ValidationError({"message": "You can only add your assigned courses to a bundle."})
        elif self.instance:
            selected_courses = list(self.instance.courses.select_related("subcategory__category"))
            if category and any(c.subcategory.category_id != category.id for c in selected_courses):
                raise serializers.ValidationError({"category_id": "The selected category must match all included courses."})
            if subcategory and any(c.subcategory_id != subcategory.id for c in selected_courses):
                raise serializers.ValidationError({"subcategory_id": "The selected subcategory must match all included courses."})
        is_published = attrs.get("is_published", getattr(self.instance, "is_published", False))
        if is_published and selected_courses is not None:
            draft_course_ids = [course.id for course in selected_courses if not course.is_published]
            if draft_course_ids:
                raise serializers.ValidationError({
                    "message": "A bundle cannot be published while it contains draft courses."
                })
        discount = attrs.get("discounted_price", getattr(self.instance, "discounted_price", None))
        if selected_courses is not None:
            calculated_regular_price = sum((course.effective_price or 0 for course in selected_courses), start=0)
        else:
            calculated_regular_price = getattr(self.instance, "regular_price", 0)
        if discount is not None and discount > calculated_regular_price:
            raise serializers.ValidationError({"message": "Discounted price must be less than or equal to the regular price."})
        return attrs

    def _save_bundle(self, instance, validated_data, creating=False):
        course_ids = validated_data.pop("course_ids", None)
        with transaction.atomic():
            bundle = instance or Bundle()
            for field, value in validated_data.items():
                setattr(bundle, field, value)
            if creating:
                selected_courses = Course.objects.filter(id__in=course_ids or []).only(
                    "id", "regular_price", "discounted_price"
                )
                bundle.regular_price = sum(
                    (course.effective_price or 0 for course in selected_courses),
                    start=0,
                )
                if bundle.discounted_price is None:
                    # Without a bundle discount, charge the total effective price of its courses.
                    bundle.discounted_price = bundle.regular_price
            bundle.save()
            if course_ids is not None:
                bundle.bundle_courses.all().delete()
                BundleCourse.objects.bulk_create([
                    BundleCourse(bundle=bundle, course_id=course_id, order=index)
                    for index, course_id in enumerate(course_ids)
                ])
            bundle.regular_price = sum(
                (course.effective_price or 0 for course in bundle.courses.only("id", "regular_price", "discounted_price")),
                start=0,
            )
            if bundle.discounted_price is not None and bundle.discounted_price > bundle.regular_price:
                raise serializers.ValidationError({"message": "Discounted price must be less than or equal to the regular price."})
            bundle.save(update_fields=["regular_price", "discounted_price", "updated_at"])
            return bundle

    def create(self, validated_data):
        return self._save_bundle(None, validated_data, creating=True)

    def update(self, instance, validated_data):
        return self._save_bundle(instance, validated_data)


class CourseBundleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bundle
        fields = ("id", "name", "slug")
        read_only_fields = fields


class CourseSerializer(serializers.ModelSerializer):
    bundles = CourseBundleSerializer(many=True, read_only=True)

    class Meta:
        model = Course
        fields = ("id", "name", "slug", "bundles")
        read_only_fields = fields


class CourseWriteSerializer(serializers.ModelSerializer):
    # --- write fields (accept IDs on POST/PATCH) ---
    category = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        write_only=True,
        required=False,
        allow_null=True,
    )
    subcategory = serializers.PrimaryKeyRelatedField(
        queryset=Subcategory.objects.all(),
        required=False,
        allow_null=True,
    )
    teachers = serializers.PrimaryKeyRelatedField(
        queryset=TeacherProfile.objects.select_related("user").all(),
        many=True,
        required=False,
    )
    cover_image = HybridImageField(required=False, allow_null=True)

    slug = serializers.SlugField(read_only=True)
    modules_count = serializers.IntegerField(source="modules.count", read_only=True)

    class Meta:
        model = Course
        fields = (
            "id",
            "name",
            "slug",
            "category",
            "subcategory",
            "description",
            "cover_image",
            "price",
            "regular_price",
            "discounted_price",
            "teachers",
            "enrollment_count",
            "is_published",
            "created_at",
            "modules_count",
        )

    def to_representation(self, instance):
        """Return nested objects on read instead of plain IDs."""
        data = super().to_representation(instance)
        request = (self.context or {}).get("request")
        # subcategory → nested object
        if instance.subcategory:
            data["subcategory"] = SubcategorySimpleSerializer(instance.subcategory).data
        else:
            data["subcategory"] = None
        # category → derived from subcategory
        if instance.subcategory and instance.subcategory.category_id:
            cat = instance.subcategory.category
            data["category"] = {"id": cat.id, "name": cat.name}
        else:
            data["category"] = None
        # teachers → nested teacher summaries
        profiles = list(instance.teachers.select_related("user").all()) if hasattr(instance, "teachers") else []
        if not profiles and instance.teacher_id:
            try:
                profiles = [instance.teacher]
            except Exception:
                profiles = []
        data["teachers"] = [serialize_teacher_summary(p, request) for p in profiles]
        return data

    def _get_teacher_profile(self):
        request = self.context.get("request")
        return getattr(getattr(request, "user", None), "teacher_profile", None)

    def _is_admin_user(self):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        return bool(user and (getattr(user, "is_staff", False) or getattr(user, "is_superuser", False)))

    def validate(self, attrs):
        is_admin_user = self._is_admin_user()
        teacher_profile = self._get_teacher_profile()
        category = attrs.get("category")
        subcategory = attrs.get("subcategory")
        selected_teachers = attrs.get("teachers")

        if self.instance is None and is_admin_user and not teacher_profile:
            if not selected_teachers:
                raise serializers.ValidationError({"teachers": "Please select at least one teacher for this course."})

        if selected_teachers is not None and teacher_profile and not is_admin_user:
            if any(profile.pk != teacher_profile.pk for profile in selected_teachers):
                raise serializers.ValidationError({"teachers": "Teachers can only manage courses assigned to them."})

        regular_price = attrs.get("regular_price", getattr(self.instance, "regular_price", None))
        discounted_price = attrs.get("discounted_price", getattr(self.instance, "discounted_price", None))
        legacy_price = attrs.get("price")
        if self.instance is None and legacy_price is not None and "regular_price" not in self.initial_data:
            regular_price = legacy_price
        if regular_price is None and legacy_price is not None:
            regular_price = legacy_price
        if regular_price is not None and discounted_price is not None and discounted_price > regular_price:
            raise serializers.ValidationError({"discounted_price": "Discounted price cannot exceed regular price."})

        if subcategory and not category:
            category = subcategory.category
            attrs["category"] = category

        if category and teacher_profile and not is_admin_user:
            if not teacher_profile.assigned_categories.filter(pk=category.pk).exists():
                raise serializers.ValidationError({"category": "Selected category is not assigned to this teacher."})

        if subcategory:
            if category and subcategory.category_id != category.pk:
                raise serializers.ValidationError({"subcategory": "Selected subcategory must belong to the selected category."})

            if teacher_profile and not is_admin_user and not teacher_profile.assigned_categories.filter(pk=subcategory.category_id).exists():
                raise serializers.ValidationError({"subcategory": "Selected subcategory is not assigned to this teacher."})

        if not category:
            if teacher_profile and not is_admin_user:
                category = teacher_profile.assigned_categories.order_by("name").first()
                if not category:
                    raise serializers.ValidationError({"category": "At least one assigned category is required."})
                attrs["category"] = category
            else:
                raise serializers.ValidationError({"category": "Category is required."})

        if not subcategory:
            subcategory = category.subcategories.filter(slug="all").first()
            if subcategory is None:
                subcategory = category.ensure_default_subcategory()
            attrs["subcategory"] = subcategory

        return attrs

    def _generate_unique_slug(self, name, instance_pk=None):
        base_slug = slugify(name, allow_unicode=True) or "course"
        slug = base_slug
        counter = 2
        qs = Course.objects.filter(slug=slug)
        if instance_pk:
            qs = qs.exclude(pk=instance_pk)
        while qs.exists():
            slug = f"{base_slug}-{counter}"
            counter += 1
            qs = Course.objects.filter(slug=slug)
            if instance_pk:
                qs = qs.exclude(pk=instance_pk)
        return slug

    def create(self, validated_data):
        req = self.context.get("request") if self.context else None
        user = getattr(req, "user", None)
        teacher_profile = getattr(user, "teacher_profile", None) if user else None
        selected_teachers = validated_data.pop("teachers", None)
        if selected_teachers is None:
            selected_teachers = [teacher_profile] if teacher_profile else []
        if not selected_teachers:
            raise serializers.ValidationError({"teachers": "Please select at least one teacher for this course."})
        if teacher_profile is None and selected_teachers:
            teacher_profile = selected_teachers[0]
        if teacher_profile is None:
            raise serializers.ValidationError({"teacher": "A teacher profile is required to create a course."})
        validated_data.pop("category", None)
        subcategory = validated_data.pop("subcategory")
        validated_data["slug"] = self._generate_unique_slug(validated_data["name"])
        legacy_price = validated_data.pop("price", None)
        if "regular_price" in self.initial_data:
            regular_price = validated_data.pop("regular_price", 0)
        else:
            validated_data.pop("regular_price", None)
            regular_price = legacy_price if legacy_price is not None else 0
        discounted_price = validated_data.get("discounted_price")
        validated_data["regular_price"] = regular_price
        effective_price = discounted_price if discounted_price is not None else regular_price

        cover_image = validated_data.get("cover_image")
        remote_url = None
        if isinstance(cover_image, str) and (cover_image.startswith("http://") or cover_image.startswith("https://")):
            remote_url = cover_image
            validated_data["cover_image"] = None

        course = Course.objects.create(
            teacher=teacher_profile,
            subcategory=subcategory,
            price=effective_price,
            **validated_data
        )
        if remote_url:
            from apps.authentication.google import save_remote_image_to_field
            save_remote_image_to_field(course.cover_image, remote_url, f"course_{course.pk}")
            course.save(update_fields=["cover_image"])
        course.teachers.set(selected_teachers)
        return course

    def update(self, instance, validated_data):
        validated_data.pop("category", None)
        selected_teachers = validated_data.pop("teachers", None)
        if "name" in validated_data:
            new_name = validated_data.get("name")
            if new_name and new_name.strip() != instance.name.strip():
                instance.slug = self._generate_unique_slug(new_name, instance_pk=instance.pk)
            elif not instance.slug:
                instance.slug = self._generate_unique_slug(instance.name, instance_pk=instance.pk)
        elif not instance.slug:
            instance.slug = self._generate_unique_slug(instance.name, instance_pk=instance.pk)
        legacy_price = validated_data.pop("price", None)
        regular_price = validated_data.get("regular_price", instance.regular_price)
        discounted_price = validated_data.get("discounted_price", instance.discounted_price)
        if legacy_price is not None and "regular_price" not in validated_data and "discounted_price" not in validated_data:
            if instance.discounted_price is not None and legacy_price <= instance.regular_price:
                discounted_price = legacy_price
                validated_data["discounted_price"] = legacy_price
            else:
                regular_price = legacy_price
                validated_data["regular_price"] = legacy_price
                discounted_price = None
                validated_data["discounted_price"] = None
        validated_data["price"] = discounted_price if discounted_price is not None else regular_price

        cover_image = validated_data.get("cover_image")
        remote_url = None
        if isinstance(cover_image, str) and (cover_image.startswith("http://") or cover_image.startswith("https://")):
            remote_url = cover_image
            validated_data["cover_image"] = None

        course = super().update(instance, validated_data)
        if remote_url:
            from apps.authentication.google import save_remote_image_to_field
            save_remote_image_to_field(course.cover_image, remote_url, f"course_{course.pk}")
            course.save(update_fields=["cover_image"])
        if selected_teachers is not None:
            if not selected_teachers:
                raise serializers.ValidationError({"teachers": "At least one teacher must be assigned."})
            course.teacher = selected_teachers[0]
            course.save(update_fields=["teacher"])
            course.teachers.set(selected_teachers)
        return course


class CourseLessonDetailSerializer(serializers.ModelSerializer):
    resources = LessonResourceSerializer(many=True, read_only=True)
    mcqs = CourseMCQListSerializer(many=True, read_only=True)

    class Meta:
        model = Lesson
        fields = (
            "id", "title", "description", "body_content", "order",
            "is_preview", "is_published", "resources", "mcqs",
        )


class CourseModuleDetailSerializer(serializers.ModelSerializer):
    lessons = CourseLessonDetailSerializer(many=True, read_only=True)
    videos = ModuleVideoLectureSerializer(source="video_lectures", many=True, read_only=True)
    mcqs = CourseMCQListSerializer(source="course_mcqs", many=True, read_only=True)
    cqs = CourseCQSerializer(many=True, read_only=True)

    class Meta:
        model = Module
        fields = (
            "id", "title", "description", "body_content", "order", "is_published", "slug",
            "lessons", "videos", "mcqs", "cqs",
        )


class CourseDetailSerializer(serializers.ModelSerializer):
    category = serializers.SerializerMethodField()
    subcategory = SubcategorySimpleSerializer(read_only=True)
    cover_image_url = serializers.SerializerMethodField()
    teachers = serializers.SerializerMethodField()
    modules = CourseModuleDetailSerializer(many=True, read_only=True)
    bundles = CourseBundleSerializer(many=True, read_only=True)
    modules_count = serializers.IntegerField(source="modules.count", read_only=True)

    class Meta:
        model = Course
        fields = (
            "id", "name", "slug", "category", "subcategory", "description",
            "cover_image_url", "price", "regular_price", "discounted_price",
            "teachers", "is_published", "enrollment_count", "modules_count",
            "modules", "bundles", "created_at",
        )

    def get_category(self, obj):
        category = getattr(obj.subcategory, "category", None)
        if not category:
            return None
        return {"id": category.id, "name": category.name, "slug": category.slug}

    def get_cover_image_url(self, obj):
        if not obj.cover_image:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(obj.cover_image.url) if request else obj.cover_image.url

    def get_teachers(self, obj):
            request = self.context.get("request")
            profiles = list(obj.teachers.select_related("user").all())
            if not profiles and obj.teacher_id:
                profiles = [obj.teacher]
            return [
                {
                    "id": profile.id,
                    "full_name": profile.full_name,
                    "bio": profile.bio,
                    "qualification": profile.teacher_qualification,
                    "institution": profile.teacher_institution,
                    "subjects": profile.teacher_subject,
                    "experience_years": profile.teacher_experience_years,
                    "profile_picture_url": (
                        request.build_absolute_uri(profile.profile_picture.url)
                        if request and profile.profile_picture else None
                    ),
                }
                for profile in profiles
            ]


def serialize_public_teacher(teacher, request=None):
    if not teacher:
        return None
    profile_picture_url = None
    if teacher.profile_picture and request is not None:
        profile_picture_url = request.build_absolute_uri(teacher.profile_picture.url)
    return {
        "id": teacher.id,
        "full_name": teacher.full_name,
        "bio": teacher.bio,
        "qualification": teacher.teacher_qualification,
        "institution": teacher.teacher_institution,
        "subjects": teacher.teacher_subject,
        "experience_years": teacher.teacher_experience_years,
        "profile_picture_url": profile_picture_url,
    }


def serialize_teacher_summary(teacher, request=None):
    """Rich teacher chip for admin/ops views: id, name, email, avatar/profile_image."""
    if not teacher:
        return None
    user = getattr(teacher, "user", None)
    pic = getattr(teacher, "profile_picture", None)
    profile_image = None
    if pic:
        if request is not None:
            profile_image = request.build_absolute_uri(pic.url)
        else:
            profile_image = pic.url
    full_name = teacher.full_name or (user.email if user else "")
    return {
        "id": teacher.id,
        "name": full_name,
        "full_name": full_name,
        "email": user.email if user else "",
        "qualification": teacher.teacher_qualification,
        "institution": teacher.teacher_institution,
        "subjects": teacher.teacher_subject,
        "experience_years": teacher.teacher_experience_years,
        "avatar": profile_image,
        "profile_image": profile_image,
        "profile_picture_url": profile_image,
    }


def build_public_modules_data(course):
    """Return a list of module dicts for one course (public/safe fields only)."""
    modules_data = []
    for index, module in enumerate(course.modules.all()):
        lessons = list(module.lessons.all())
        videos = list(module.video_lectures.all())

        cqs_by_id = {cq.id: cq for cq in module.cqs.all()}
        mcqs_by_id = {mcq.id: mcq for mcq in module.course_mcqs.all()}
        for lesson in lessons:
            mcqs_by_id.update({mcq.id: mcq for mcq in lesson.mcqs.all()})

        cqs = sorted(cqs_by_id.values(), key=lambda cq: (cq.order, -cq.id))
        mcqs = sorted(mcqs_by_id.values(), key=lambda mcq: (mcq.order, -mcq.id))

        modules_data.append(
            {
                "id": module.id,
                "title": module.title,
                "slug": module.slug,
                "description": module.description,
                "order": module.order,
                "is_free_preview": index == 0,
                "stats": {
                    "lesson_count": len(lessons),
                    "video_count": len(videos),
                    "cq_count": len(cqs),
                    "mcq_count": len(mcqs),
                },
                "items": [
                    {
                        "type": "lesson",
                        "id": lesson.id,
                        "title": lesson.title,
                    }
                    for lesson in lessons
                ]
                + [
                    {
                        "type": "video",
                        "id": video.id,
                        "title": video.title,
                        "duration_seconds": video.duration_seconds,
                    }
                    for video in videos
                ]
                + [
                    {
                        "type": "cq_exam" if cq.is_duration_enabled else "cq_practice",
                        "id": cq.id,
                        "title": cq.title,
                    }
                    for cq in cqs
                ]
                + [
                    {
                        "type": "mcq_exam" if mcq.is_duration_enabled else "mcq_practice",
                        "id": mcq.id,
                        "title": mcq.title,
                    }
                    for mcq in mcqs
                ],
            }
        )
    return modules_data


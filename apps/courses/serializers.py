
from django.utils.text import slugify
from apps.teacher_dashboard.models import TeacherProfile
from apps.lessons.models import Lesson, Module, ModuleVideoLecture
from apps.lessons.serializers import LessonResourceSerializer, ModuleVideoLectureSerializer
from apps.mcqs.models import CourseCQ, CourseMCQ
from apps.mcqs.serializers import CourseCQSerializer, CourseMCQListSerializer
from rest_framework import serializers
from django.db.models import Q
from apps.courses.models import Category, Subcategory, Course, Bundle, CourseHighlight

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
            "regular_price",
            "discounted_price",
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

    def _generate_unique_slug(self, name):
        base_slug = slugify(name) or "course"
        slug = base_slug
        counter = 2
        while Course.objects.filter(slug=slug).exists():
            slug = f"{base_slug}-{counter}"
            counter += 1
        return slug

    def create(self, validated_data):
        user = self.context["request"].user
        teacher_profile = getattr(user, "teacher_profile", None)
        selected_teachers = validated_data.pop("teachers", None)
        if selected_teachers is None:
            selected_teachers = [teacher_profile] if teacher_profile else []
        if not selected_teachers and (user.is_staff or user.is_superuser):
            fallback = TeacherProfile.objects.order_by("id").first()
            selected_teachers = [fallback] if fallback else []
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
        course = Course.objects.create(
            teacher=teacher_profile,
            subcategory=subcategory,
            price=effective_price,
            **validated_data
        )
        course.teachers.set(selected_teachers)
        return course

    def update(self, instance, validated_data):
        validated_data.pop("category", None)
        selected_teachers = validated_data.pop("teachers", None)
        if "name" in validated_data:
            instance.slug = self._generate_unique_slug(validated_data["name"])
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
        course = super().update(instance, validated_data)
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
    cqs = CourseCQSerializer(many=True, read_only=True)

    class Meta:
        model = Lesson
        fields = (
            "id", "title", "description", "body_content", "order",
            "is_preview", "is_published", "resources", "mcqs", "cqs",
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


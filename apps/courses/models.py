from django.db import models
from django.utils.text import slugify

from apps.authentication.models import UserRole

class Category(models.Model):
    name = models.CharField(max_length=255)
    slug = models.SlugField(unique=True, blank=True, allow_unicode=True)
    description = models.TextField(default="", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "content_category"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def ensure_default_subcategory(self):
        return Subcategory.objects.get_or_create(
            category=self, slug="common", defaults={"name": "Common", "description": ""}
        )[0]

    def save(self, *args, **kwargs):
        is_new = self._state.adding or not self.pk
        if not self.slug:
            base_slug = slugify(self.name, allow_unicode=True) or "category"
            slug = base_slug
            counter = 2
            while Category.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)
        if is_new:
            self.ensure_default_subcategory()

class Subcategory(models.Model):
    category = models.ForeignKey("Category", on_delete=models.CASCADE, related_name="subcategories")
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, blank=True, allow_unicode=True)
    description = models.TextField(default="", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "content_subcategory"
        ordering = ["name"]
        unique_together = ("category", "name")

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name, allow_unicode=True) or "subcategory"
            slug = base_slug
            counter = 2
            while Subcategory.objects.filter(category=self.category, slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.category.name} -> {self.name}"

class Course(models.Model):
    subcategory = models.ForeignKey("Subcategory", on_delete=models.CASCADE, related_name="courses")
    teacher = models.ForeignKey(
        "teacher_dashboard.TeacherProfile",
        on_delete=models.SET_NULL,
        related_name="teacher_courses",
        blank=True,
        null=True,
        limit_choices_to={"user__role": UserRole.TEACHER},
    )
    teachers = models.ManyToManyField(
        "teacher_dashboard.TeacherProfile",
        blank=True,
        related_name="assigned_courses",
        limit_choices_to={"user__role": UserRole.TEACHER},
    )
    name = models.CharField(max_length=255)
    slug = models.SlugField(unique=True, blank=True, allow_unicode=True)
    description = models.TextField(blank=True)
    cover_image = models.ImageField(upload_to="course_covers/", blank=True, null=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    regular_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discounted_price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    enrollment_count = models.PositiveIntegerField(default=0, blank=True, null=True)
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "content_course"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name, allow_unicode=True) or "course"
            slug = base_slug
            counter = 2
            while Course.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug

        # Keep price synchronized with discounted_price / regular_price
        self.price = self.discounted_price if self.discounted_price is not None else self.regular_price

        super().save(*args, **kwargs)
        # Keep bundle regular prices aligned when an included course is repriced.
        bundles = Bundle.objects.filter(bundle_courses__course=self).distinct()
        for bundle in bundles:
            bundle.recalculate_regular_price()

    def sync_enrollment_count(self):
        count = self.enrollments.filter(status="active").count()
        Course.objects.filter(pk=self.pk).update(enrollment_count=count)
        self.enrollment_count = count
        return count

    def delete(self, *args, **kwargs):
        bundle_ids = list(self.bundle_courses.values_list("bundle_id", flat=True).distinct())
        result = super().delete(*args, **kwargs)
        for bundle in Bundle.objects.filter(pk__in=bundle_ids):
            bundle.recalculate_regular_price()
        return result

    @property
    def is_free(self):
        return (self.effective_price or 0) == 0 or (self.price or 0) == 0

    @property
    def effective_price(self):
        return self.discounted_price if self.discounted_price is not None else self.regular_price

class CourseHighlight(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="highlights")
    text = models.CharField(max_length=255)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]



class Bundle(models.Model):
    name = models.CharField(max_length=255)
    slug = models.SlugField(unique=True, blank=True, allow_unicode=True)
    description = models.TextField(blank=True, default="")
    cover_image = models.ImageField(upload_to="bundle_covers/", blank=True, null=True)
    cover_image_url = models.URLField(max_length=1000, blank=True, default="")
    regular_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discounted_price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    category = models.ForeignKey("Category", on_delete=models.SET_NULL, blank=True, null=True, related_name="bundles")
    subcategory = models.ForeignKey("Subcategory", on_delete=models.SET_NULL, blank=True, null=True, related_name="bundles")
    is_published = models.BooleanField(default=False)
    courses = models.ManyToManyField(Course, through="BundleCourse", related_name="bundles")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "content_bundle"
        ordering = ["-created_at"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name, allow_unicode=True) or "bundle"
            slug = base_slug
            counter = 2
            while Bundle.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def total_courses_count(self):
        if hasattr(self, "_total_courses_count"):
            return self._total_courses_count
        if hasattr(self, "_prefetched_objects_cache") and "courses" in self._prefetched_objects_cache:
            return len(self.courses.all())
        return self.courses.count()

    @total_courses_count.setter
    def total_courses_count(self, value):
        self._total_courses_count = value

    @property
    def effective_price(self):
        return self.discounted_price if self.discounted_price is not None else self.regular_price

    @property
    def is_free(self):
        return (self.effective_price or 0) == 0

    def recalculate_regular_price(self):
        total = sum(
            (course.effective_price or 0 for course in self.courses.only("id", "regular_price", "discounted_price")),
            start=0,
        )
        bundle_db = Bundle.objects.filter(pk=self.pk).values("discounted_price").first()
        current_discount = bundle_db["discounted_price"] if bundle_db else self.discounted_price

        update_fields = {"regular_price": total}
        self.regular_price = total

        if current_discount is not None and current_discount > total:
            self.discounted_price = total
            update_fields["discounted_price"] = total
        else:
            self.discounted_price = current_discount

        Bundle.objects.filter(pk=self.pk).update(**update_fields)
        return total


class BundleCourse(models.Model):
    bundle = models.ForeignKey(Bundle, on_delete=models.CASCADE, related_name="bundle_courses")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="bundle_courses")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "content_bundlecourse"
        ordering = ["order", "id"]
        constraints = [models.UniqueConstraint(fields=["bundle", "course"], name="uniq_bundle_course")]

    def __str__(self):
        return f"{self.bundle.name} -> {self.course.name}"

    def save(self, *args, **kwargs):
        old_bundle_id = None
        if self.pk:
            old_bundle_id = BundleCourse.objects.filter(pk=self.pk).values_list("bundle_id", flat=True).first()
        super().save(*args, **kwargs)
        affected_ids = {self.bundle_id}
        if old_bundle_id:
            affected_ids.add(old_bundle_id)
        for bundle in Bundle.objects.filter(pk__in=affected_ids):
            bundle.recalculate_regular_price()

    def delete(self, *args, **kwargs):
        bundle_id = self.bundle_id
        result = super().delete(*args, **kwargs)
        bundle = Bundle.objects.filter(pk=bundle_id).first()
        if bundle:
            bundle.recalculate_regular_price()
        return result


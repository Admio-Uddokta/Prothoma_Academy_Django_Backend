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
        on_delete=models.CASCADE,
        related_name="teacher_courses",
        limit_choices_to={"user__role": UserRole.TEACHER},
    )
    name = models.CharField(max_length=255)
    slug = models.SlugField(unique=True, blank=True, allow_unicode=True)
    description = models.TextField(blank=True)
    cover_image = models.ImageField(upload_to="course_covers/", blank=True, null=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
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
        super().save(*args, **kwargs)

    @property
    def is_free(self):
        return (self.price or 0) == 0

class CourseHighlight(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="highlights")
    text = models.CharField(max_length=255)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]


class CourseCertificate(models.Model):
    user = models.ForeignKey("authentication.User", on_delete=models.CASCADE, related_name="course_certificates")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="certificates")
    certificate_code = models.CharField(max_length=40, unique=True)
    issued_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "content_coursecertificate"
        ordering = ["-issued_at"]
        unique_together = [("user", "course")]

class Bundle(models.Model):
    name = models.CharField(max_length=255)
    slug = models.SlugField(unique=True, blank=True, allow_unicode=True)
    description = models.TextField(blank=True, default="")
    cover_image = models.ImageField(upload_to="bundle_covers/", blank=True, null=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    original_price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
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
        return self.courses.count()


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


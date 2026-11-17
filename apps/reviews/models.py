from django.db import models

# Create your models here.
class Review(models.Model):
    CHOICES = [
        ("student", "Student"),
        ("teacher", "Teacher"),
    ]
    name = models.CharField(max_length=100)
    institute = models.CharField(max_length=100, blank=True, null=True)
    academic_class = models.CharField(max_length=100, blank=True, null=True)
    academic_group = models.CharField(max_length=100, blank=True, null=True)
    review = models.TextField(blank=True, blank=True, null=True)
    video_url = models.URLField(blank=True, null=True)
    image = models.ImageField(upload_to="reviews", blank=True, null=True)
    is_published = models.BooleanField(default=False)
    role = models.CharField(choices=CHOICES, max_length=10, default="student")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "content_review"
        ordering = ["-created_at"]

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class CourseMCQ(models.Model):
    module = models.ForeignKey("lessons.Module", on_delete=models.CASCADE, related_name="course_mcqs", blank=True, null=True)
    lesson = models.ForeignKey("lessons.Lesson", on_delete=models.SET_NULL, related_name="mcqs", blank=True, null=True)
    title = models.CharField(max_length=255)
    pass_score = models.PositiveSmallIntegerField(default=50, validators=[MinValueValidator(0), MaxValueValidator(100)])
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    duration_minutes = models.PositiveIntegerField(default=0)
    is_duration_enabled = models.BooleanField(default=False)
    is_submitted = models.BooleanField(default=False)

    class Meta:
        db_table = "content_coursemcq"
        ordering = ["order", "-created_at"]
        indexes = [models.Index(fields=["lesson", "is_active"]), models.Index(fields=["module", "is_active"])]

    def __str__(self):
        source = self.lesson.title if self.lesson_id else self.module.title if self.module_id else "MCQ"
        return f"{source} - {self.title}"


class CourseMCQQuestion(models.Model):
    mcq = models.ForeignKey(CourseMCQ, on_delete=models.CASCADE, related_name="questions")
    question = models.TextField()
    option_a = models.CharField(max_length=255)
    option_b = models.CharField(max_length=255)
    option_c = models.CharField(max_length=255)
    option_d = models.CharField(max_length=255)
    correct_option = models.CharField(max_length=1, choices=[("A", "A"), ("B", "B"), ("C", "C"), ("D", "D")])
    order = models.PositiveIntegerField(default=0)
    image = models.ImageField(upload_to="mcq_questions/", blank=True, null=True)
    explanation = models.TextField(blank=True, default="")
    explanation_image = models.ImageField(upload_to="mcq_explanations/", blank=True, null=True)
    explanation_note = models.TextField(blank=True, default="")
    explanation_video_url = models.URLField(blank=True, default="")

    class Meta:
        db_table = "content_coursemcqquestion"
        ordering = ["order", "id"]


class MCQAttempt(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mcq_attempts")
    mcq = models.ForeignKey(CourseMCQ, on_delete=models.CASCADE, related_name="attempts")
    score = models.PositiveSmallIntegerField(default=0, validators=[MinValueValidator(0), MaxValueValidator(100)])
    submitted_at = models.DateTimeField(auto_now_add=True)
    is_retake = models.BooleanField(default=False)

    class Meta:
        db_table = "content_mcqattempt"
        ordering = ["-submitted_at"]
        indexes = [models.Index(fields=["user", "submitted_at"])]


class CourseCQ(models.Model):
    module = models.ForeignKey("lessons.Module", on_delete=models.CASCADE, related_name="cqs", blank=True, null=True)
    lesson = models.ForeignKey("lessons.Lesson", on_delete=models.SET_NULL, related_name="cqs", blank=True, null=True)
    title = models.CharField(max_length=255)
    header_text = models.TextField(blank=True, default="")
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    duration_minutes = models.PositiveIntegerField(default=0)
    is_duration_enabled = models.BooleanField(default=False)
    is_submitted = models.BooleanField(default=False)

    class Meta:
        db_table = "content_coursecq"
        ordering = ["order", "-created_at"]
        indexes = [models.Index(fields=["lesson", "is_active"]), models.Index(fields=["module", "is_active"])]


class CourseCQQuestion(models.Model):
    cq = models.ForeignKey(CourseCQ, on_delete=models.CASCADE, related_name="questions")
    question = models.TextField()
    answer = models.TextField(blank=True, null=True)
    submitted_answer_file = models.FileField(upload_to="cq_answers/", blank=True, null=True)
    order = models.PositiveIntegerField(default=0)
    image = models.ImageField(upload_to="cq_questions/", blank=True, null=True)

    class Meta:
        db_table = "content_coursecqquestion"
        ordering = ["order", "id"]


class CQAttempt(models.Model):
    class StatusChoices(models.TextChoices):
        PENDING = "pending", "Pending"
        GRADED = "graded", "Graded"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cq_attempts")
    cq = models.ForeignKey(CourseCQ, on_delete=models.CASCADE, related_name="attempts")
    submitted_answer = models.TextField(blank=True, default="")
    submitted_file = models.FileField(upload_to="cq_attachments/", blank=True, null=True)
    score = models.PositiveSmallIntegerField(blank=True, null=True, validators=[MinValueValidator(0), MaxValueValidator(100)])
    feedback = models.TextField(blank=True, default="")
    status = models.CharField(max_length=15, choices=StatusChoices.choices, default=StatusChoices.PENDING)
    submitted_at = models.DateTimeField(auto_now_add=True)
    is_retake = models.BooleanField(default=False)

    class Meta:
        db_table = "content_cqattempt"
        ordering = ["-submitted_at"]
        indexes = [models.Index(fields=["user", "submitted_at"])]


class CQAttemptAttachment(models.Model):
    attempt = models.ForeignKey(CQAttempt, on_delete=models.CASCADE, related_name="attachments")
    question = models.ForeignKey(CourseCQQuestion, on_delete=models.CASCADE, null=True, blank=True, related_name="attachments")
    file = models.FileField(upload_to="cq_attachments/")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "content_cqattemptattachment"
        app_label = "content"


class CQQuestionAnswer(models.Model):
    attempt = models.ForeignKey(CQAttempt, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(CourseCQQuestion, on_delete=models.CASCADE, related_name="submitted_answers")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cq_question_answers")
    submitted_answer = models.TextField(blank=True, default="")

    class Meta:
        db_table = "content_cqquestionanswer"
        app_label = "content"
        ordering = ["question__order", "id"]

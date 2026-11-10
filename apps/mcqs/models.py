from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class CourseMCQ(models.Model):
    class Mode(models.TextChoices):
        PRACTICE = "practice", "Practice"
        QUIZ = "quiz", "Quiz"

    module = models.ForeignKey("lessons.Module", on_delete=models.CASCADE, related_name="course_mcqs", blank=True, null=True)
    lesson = models.ForeignKey("lessons.Lesson", on_delete=models.SET_NULL, related_name="mcqs", blank=True, null=True)
    title = models.CharField(max_length=255)
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.PRACTICE)
    pass_score = models.PositiveSmallIntegerField(default=50, validators=[MinValueValidator(0), MaxValueValidator(100)])
    order = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    duration_minutes = models.PositiveIntegerField(default=0)
    is_duration_enabled = models.BooleanField(default=False)
    is_submitted = models.BooleanField(default=False)

    class Meta:
        db_table = "content_coursemcq"
        ordering = ["order", "-created_at"]
        indexes = [models.Index(fields=["lesson", "is_published"]), models.Index(fields=["module", "is_published"])]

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
    explanation_audio = models.FileField(upload_to="mcq_explanations/audio/", blank=True, null=True)
    explanation_video = models.FileField(upload_to="mcq_explanations/video/", blank=True, null=True)
    explanation_image_url = models.URLField(blank=True, default="")
    explanation_audio_url = models.URLField(blank=True, default="")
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
    class Mode(models.TextChoices):
        PRACTICE = "practice", "Practice"
        EXAM = "exam", "Exam"

    module = models.ForeignKey("lessons.Module", on_delete=models.CASCADE, related_name="cqs", blank=True, null=True)
    lesson = models.ForeignKey("lessons.Lesson", on_delete=models.SET_NULL, related_name="cqs", blank=True, null=True)
    title = models.CharField(max_length=255)
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.PRACTICE)
    pass_score = models.PositiveSmallIntegerField(default=50, validators=[MinValueValidator(0), MaxValueValidator(100)])
    header_text = models.TextField(blank=True, default="")
    order = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    duration_minutes = models.PositiveIntegerField(default=0)
    is_duration_enabled = models.BooleanField(default=False)

    class Meta:
        db_table = "content_coursecq"
        ordering = ["order", "-created_at"]
        indexes = [models.Index(fields=["lesson", "is_published"]), models.Index(fields=["module", "is_published"])]

    def __str__(self):
        source = self.lesson.title if self.lesson_id else self.module.title if self.module_id else "CQ"
        return f"{source} - {self.title}"


class CourseCQQuestion(models.Model):
    cq = models.ForeignKey(CourseCQ, on_delete=models.CASCADE, related_name="questions")
    question = models.TextField()
    order = models.PositiveIntegerField(default=0)
    marks = models.PositiveSmallIntegerField(default=1)
    question_image = models.ImageField(upload_to="cq_questions/", blank=True, null=True)
    question_image_url = models.URLField(blank=True, default="")
    # Teacher's model answer (text + optional attachment)
    answer_text = models.TextField(blank=True, default="")
    answer_attachment = models.FileField(upload_to="cq_answers/", blank=True, null=True)
    answer_attachment_url = models.URLField(blank=True, default="")

    class Meta:
        db_table = "content_coursecqquestion"
        ordering = ["order", "id"]

    def __str__(self):
        return f"Q{self.order} - {self.cq.title}"


class CQAttempt(models.Model):
    class StatusChoices(models.TextChoices):
        PENDING = "pending", "Pending"
        GRADED = "graded", "Graded"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cq_attempts")
    cq = models.ForeignKey(CourseCQ, on_delete=models.CASCADE, related_name="attempts")
    total_marks = models.PositiveSmallIntegerField(default=0)
    feedback = models.TextField(blank=True, default="")
    status = models.CharField(max_length=15, choices=StatusChoices.choices, default=StatusChoices.PENDING)
    submitted_at = models.DateTimeField(auto_now_add=True)
    is_retake = models.BooleanField(default=False)

    class Meta:
        db_table = "content_cqattempt"
        ordering = ["-submitted_at"]
        indexes = [models.Index(fields=["user", "submitted_at"])]

    def __str__(self):
        return f"{self.user} - {self.cq.title}"

    @property
    def score(self):
        return self.total_marks

    @score.setter
    def score(self, value):
        self.total_marks = value

    def calculate_total_marks(self):
        """Sum marks from graded question answers and save."""
        self.total_marks = self.answers.filter(is_graded=True).aggregate(
            total=models.Sum("marks_obtained")
        )["total"] or 0
        self.save(update_fields=["total_marks"])


class CQQuestionAnswer(models.Model):
    attempt = models.ForeignKey(CQAttempt, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(CourseCQQuestion, on_delete=models.CASCADE, related_name="submitted_answers")
    # Student's answer (text + optional attachment)
    submitted_text = models.TextField(blank=True, default="")
    submitted_file = models.FileField(upload_to="cq_attachments/", blank=True, null=True)
    # Teacher grading per question
    marks_obtained = models.PositiveSmallIntegerField(default=0)
    feedback = models.TextField(blank=True, default="")
    is_graded = models.BooleanField(default=False)

    class Meta:
        db_table = "content_cqquestionanswer"
        ordering = ["question__order", "id"]
        unique_together = [("attempt", "question")]

    def __str__(self):
        return f"{self.attempt.user} - Q{self.question.order}"

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from apps.teacher_dashboard.models import TeacherProfile
from apps.teacher_dashboard.serializers import CourseSerializer

from .models import (
    Category,
    Course,
    Subcategory,
)

User = get_user_model()


class StaffCourseTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.staff = User.objects.create_user(
            email='admin@example.com',
            password='adminpass123',
            is_staff=True,
        )
        self.teacher_user = User.objects.create_user(email='teacher-staff@example.com', password='testpass123')
        self.teacher_profile = TeacherProfile.objects.create(
            user=self.teacher_user,
            full_name='Teacher',
            phone_number='01234567890'
        )
        self.category = Category.objects.create(name="Programming", slug="programming-staff")
        self.subcategory = Subcategory.objects.create(category=self.category, name="Python", slug="python-staff")

    def test_staff_user_can_create_course_in_unassigned_category(self):
        extra_category = Category.objects.create(name="Design", slug="design")
        extra_subcategory = Subcategory.objects.create(category=extra_category, name="UI", slug="ui")

        self.teacher_profile.assigned_categories.set([self.category])

        request = self.factory.post("/api/create-course/")
        request.user = self.staff

        serializer = CourseSerializer(
            data={
                "name": "Design Thinking",
                "subcategory": extra_subcategory.id,
                "description": "Admin-created course",
                "price": "0.00",
                "is_published": True,
            },
            context={"request": request},
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)

        course = serializer.save()

        self.assertEqual(course.subcategory_id, extra_subcategory.id)
        self.assertEqual(course.teacher_id, self.teacher_profile.id)
        self.assertEqual(course.name, "Design Thinking")

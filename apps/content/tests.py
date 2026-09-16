from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from apps.teacher_dashboard.models import TeacherProfile
from apps.teacher_dashboard.serializers import CourseSerializer

from .models import (
    Course,
    CourseEnrollment,
    CourseMCQ,
    CourseMCQQuestion,
    Category,
    Subcategory,
    Lesson,
    LessonResource,
    Module,
)
from .admin import LessonAdmin, ModuleAdmin
from .templatetags.content_render import render_stored_content


User = get_user_model()


class PurchaseAccessTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='student@example.com', password='testpass123')
        self.teacher_user = User.objects.create_user(email='teacher@example.com', password='testpass123')
        self.teacher_profile = TeacherProfile.objects.create(user=self.teacher_user, full_name='Teacher', phone_number='01234567890')
        self.category = Category.objects.create(name="Programming", slug="programming")
        self.subcategory = Subcategory.objects.create(category=self.category, name="Python", slug="python")
        self.course = Course.objects.create(
            subcategory=self.subcategory,
            teacher=self.teacher_profile,
            name='Python Basics',
            slug='python-basics',
            price=999,
        )
        self.module = Module.objects.create(course=self.course, title='Module 1', slug='module-1')
        self.lesson = Lesson.objects.create(
            module=self.module,
            title='Lesson 1',
            slug='lesson-1',
            body_content='<p>Lesson body</p>',
            is_preview=True,
        )
        self.mcq = CourseMCQ.objects.create(lesson=self.lesson, module=self.module, title='MCQ 1', pass_score=50)
        CourseMCQQuestion.objects.create(
            mcq=self.mcq,
            question='What is Python?',
            option_a='A snake',
            option_b='A programming language',
            option_c='A car',
            option_d='A game',
            correct_option='B',
        )

    def test_render_stored_content_supports_legacy_media_id_markup(self):
        item = LessonResource.objects.create(
            lesson=self.lesson,
            title='Legacy item',
            content_type='image',
            file='lesson_resources/example.png',
        )

        html = f'<p>Click <span data-media-id="{item.id}">this word</span></p>'
        rendered = render_stored_content(html)

        self.assertIn('data-media-id', rendered)
        self.assertIn('highlight-link', rendered)
        self.assertIn(f'data-media-id="{item.id}"', rendered)


class StaffEditorTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.staff = User.objects.create_user(
            email='admin@example.com',
            password='adminpass123',
            is_staff=True,
        )
        self.teacher_user = User.objects.create_user(email='teacher-staff@example.com', password='testpass123')
        self.teacher_profile = TeacherProfile.objects.create(user=self.teacher_user, full_name='Teacher', phone_number='01234567890')
        self.category = Category.objects.create(name="Programming", slug="programming-staff")
        self.subcategory = Subcategory.objects.create(category=self.category, name="Python", slug="python-staff")
        self.course = Course.objects.create(
            subcategory=self.subcategory,
            teacher=self.teacher_profile,
            name='Python Advanced',
            slug='python-advanced',
            price=999,
        )
        self.module = Module.objects.create(course=self.course, title='Module 1', slug='module-1')
        self.lesson = Lesson.objects.create(
            module=self.module,
            title='Lesson 1',
            slug='lesson-1',
            body_content='<p>Lesson body</p>',
            is_preview=True,
        )

    def test_lesson_editor_save_updates_lesson_only(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            '/api/module/{}/save/'.format(self.module.id),
            data='{"title":"Module 1 Updated","body_content":"<p>Updated module</p>"}',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.lesson.refresh_from_db()
        self.module.refresh_from_db()
        self.assertEqual(self.module.title, 'Module 1 Updated')
        self.assertEqual(self.module.body_content, '<p>Updated module</p>')

    def test_lesson_admin_frontend_link_returns_removed(self):
        admin_view = LessonAdmin(Lesson, admin.site)

        self.assertIn('Removed', str(admin_view.frontend_editor_link(self.lesson)))

    def test_module_admin_frontend_link_returns_removed(self):
        admin_view = ModuleAdmin(Module, admin.site)

        self.assertIn('Removed', str(admin_view.frontend_editor_link(self.module)))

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


class ContentRenderTests(TestCase):
    def test_plain_text_preserves_line_breaks(self):
        rendered = str(render_stored_content('Line one\nLine two'))

        self.assertIn('Line one<br>Line two', rendered)

    def test_html_content_is_preserved(self):
        html = '<p><strong>Target Persona</strong></p>'

        self.assertEqual(str(render_stored_content(html)), html)

    def test_highlight_link_gets_variant_class_from_multimedia_content(self):
        teacher_user = User.objects.create_user(email='teacher-render@example.com', password='testpass123')
        teacher_profile = TeacherProfile.objects.create(user=teacher_user, full_name='Teacher', phone_number='01234567890')
        category = Category.objects.create(name="Media", slug="media")
        subcategory = Subcategory.objects.create(category=category, name="Audio", slug="audio")
        course = Course.objects.create(subcategory=subcategory, teacher=teacher_profile, name='Media Course', slug='media-course')
        module = Module.objects.create(course=course, title='Lesson 1', slug='lesson-1', body_content='')
        lesson = Lesson.objects.create(module=module, title="Intro Lesson", slug="intro-lesson", body_content="")
        item = LessonResource.objects.create(
            lesson=lesson,
            title='Sample Audio',
            slug="sample-audio",
            content_type='audio',
        )
        html = f'<p>Click <span data-content-id="{item.id}">this word</span></p>'

        rendered = str(render_stored_content(html))

        self.assertIn('class="highlight-link highlight-link--audio"', rendered)
        self.assertIn(f'data-content-id="{item.id}"', rendered)

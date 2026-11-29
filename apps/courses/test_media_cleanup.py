import json
import shutil
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.access_management.approval_views import apply_approval_request
from apps.access_management.models import ManagerProfile
from apps.authentication.models import User, UserRole
from apps.courses.models import Bundle, Category, Course, Subcategory
from apps.lessons.models import Lesson, LessonResource, LessonResourceType, Module, ModuleVideoLecture
from apps.mcqs.models import (
    CQAttempt,
    CQQuestionAnswer,
    CourseCQ,
    CourseCQQuestion,
    CourseMCQ,
    CourseMCQQuestion,
)
from apps.operations.models import ApprovalRequest
from apps.reviews.models import Review
from apps.student_dashboard.models import StudentProfile
from apps.teacher_dashboard.models import TeacherProfile

GIF_BYTES = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff"
    b"!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


class MediaCleanupTests(TestCase):
    def setUp(self):
        self.temp_media_dir = tempfile.mkdtemp(prefix="prothoma_media_test_")
        self._override = override_settings(MEDIA_ROOT=self.temp_media_dir)
        self._override.enable()
        self.addCleanup(self._cleanup_temp_media)

        self.client = APIClient()
        self.admin = User.objects.create_user(
            email="media_admin@example.com",
            password="Password123!",
            role=UserRole.SUPER_ADMIN,
            full_name="Media Admin",
            is_staff=True,
            is_superuser=True,
            is_active=True,
            is_verified=True,
        )
        self.teacher = User.objects.create_user(
            email="media_teacher@example.com",
            password="Password123!",
            role=UserRole.TEACHER,
            full_name="Media Teacher",
            is_active=True,
            is_verified=True,
        )
        self.teacher_profile, _ = TeacherProfile.objects.update_or_create(
            user=self.teacher,
            defaults={"full_name": "Media Teacher"},
        )
        self.student = User.objects.create_user(
            email="media_student@example.com",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="Media Student",
            is_active=True,
            is_verified=True,
        )
        self.student_profile, _ = StudentProfile.objects.update_or_create(
            user=self.student,
            defaults={"full_name": "Media Student"},
        )
        self.category = Category.objects.create(name="Bangla", slug="bangla")
        self.subcategory = Subcategory.objects.create(
            category=self.category, name="HSC Bangla", slug="hsc-bangla"
        )
        self.teacher_profile.assigned_categories.add(self.category)

    def _cleanup_temp_media(self):
        self._override.disable()
        shutil.rmtree(self.temp_media_dir, ignore_errors=True)

    def _disk_path(self, relative_path: str) -> Path:
        return Path(self.temp_media_dir) / relative_path

    def _img(self, name="image.gif"):
        return SimpleUploadedFile(name, GIF_BYTES, content_type="image/gif")

    def _file(self, name, content=b"sample-binary-bytes", content_type="application/octet-stream"):
        return SimpleUploadedFile(name, content, content_type=content_type)

    # ------------------------------------------------------------------
    # 1. Course Cover Image (upload replace, remote link, clear, delete, rollback)
    # ------------------------------------------------------------------
    def test_course_cover_replace_remote_url_clear_delete_and_rollback(self):
        self.client.force_authenticate(self.admin)

        with self.captureOnCommitCallbacks(execute=True):
            create_resp = self.client.post(
                "/api/teacher/courses/list/",
                {
                    "name": "Bangla 1st Paper",
                    "category": self.category.id,
                    "subcategory": self.subcategory.id,
                    "teachers": [self.teacher_profile.id],
                    "price": "500",
                    "cover_image": self._img("bangla_old.gif"),
                },
                format="multipart",
            )
        self.assertEqual(create_resp.status_code, 201)
        course = Course.objects.get(pk=create_resp.data["data"]["id"])
        old_cover = course.cover_image.name
        self.assertTrue(self._disk_path(old_cover).exists())

        # Replace with new uploaded cover -> old deleted
        with self.captureOnCommitCallbacks(execute=True):
            patch_resp = self.client.patch(
                f"/api/teacher/courses/{course.id}/",
                {"category": self.category.id, "cover_image": self._img("bangla_new.gif")},
                format="multipart",
            )
        self.assertEqual(patch_resp.status_code, 200)
        course.refresh_from_db()
        new_cover = course.cover_image.name
        self.assertNotEqual(old_cover, new_cover)
        self.assertFalse(self._disk_path(old_cover).exists())
        self.assertTrue(self._disk_path(new_cover).exists())

        # Replace with remote image URL -> previous downloaded/uploaded cover deleted
        mock_resp = MagicMock()
        mock_resp.read.return_value = GIF_BYTES
        mock_resp.headers = {"Content-Type": "image/gif"}
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False

        with patch("apps.authentication.google.urlopen", return_value=mock_resp):
            with self.captureOnCommitCallbacks(execute=True):
                url_resp = self.client.patch(
                    f"/api/teacher/courses/{course.id}/",
                    {
                        "category": self.category.id,
                        "cover_image": "https://cdn.example.com/bangla_remote.gif",
                    },
                    format="json",
                )
        self.assertEqual(url_resp.status_code, 200)
        course.refresh_from_db()
        remote_saved_cover = course.cover_image.name
        self.assertTrue(bool(remote_saved_cover))
        self.assertFalse(self._disk_path(new_cover).exists())
        self.assertTrue(self._disk_path(remote_saved_cover).exists())

        # Rolled-back save must NOT delete active cover
        try:
            with transaction.atomic():
                course.cover_image = self._img("bangla_rolled_back.gif")
                course.save()
                raise RuntimeError("force rollback")
        except RuntimeError:
            pass
        course.refresh_from_db()
        self.assertEqual(course.cover_image.name, remote_saved_cover)
        self.assertTrue(self._disk_path(remote_saved_cover).exists())

        # Delete course -> cover deleted
        with self.captureOnCommitCallbacks(execute=True):
            del_resp = self.client.delete(f"/api/teacher/courses/{course.id}/")
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(self._disk_path(remote_saved_cover).exists())

    def test_teacher_course_approval_approve_and_reject_cleanup(self):
        course = Course.objects.create(
            name="Bangla Staged Course",
            subcategory=self.subcategory,
            price=100,
            cover_image=self._img("initial_cover.gif"),
        )
        course.teachers.add(self.teacher_profile)
        initial_cover = course.cover_image.name
        self.assertTrue(self._disk_path(initial_cover).exists())

        # Teacher submits update with new cover -> staged; initial cover remains
        self.client.force_authenticate(self.teacher)
        with self.captureOnCommitCallbacks(execute=True):
            resp1 = self.client.patch(
                f"/api/teacher/courses/{course.id}/",
                {
                    "category": self.category.id,
                    "subcategory": self.subcategory.id,
                    "cover_image": self._img("approved_cover.gif"),
                },
                format="multipart",
            )
        self.assertEqual(resp1.status_code, 202)
        approval1 = ApprovalRequest.objects.get(pk=resp1.data["approval_id"])
        staged1 = approval1.content_payload["payload"]["cover_image"]
        self.assertTrue(self._disk_path(initial_cover).exists())
        self.assertTrue(self._disk_path(staged1).exists())

        # Super Admin approves -> initial cover deleted, staged1 becomes active cover
        with self.captureOnCommitCallbacks(execute=True):
            apply_approval_request(approval1, None)
            approval1.status = ApprovalRequest.ApprovalStatus.APPROVED
            approval1.save()
        course.refresh_from_db()
        self.assertEqual(course.cover_image.name, staged1)
        self.assertFalse(self._disk_path(initial_cover).exists())
        self.assertTrue(self._disk_path(staged1).exists())

        # Teacher submits another update -> Super Admin REJECTS -> staged2 deleted, staged1 stays
        with self.captureOnCommitCallbacks(execute=True):
            resp2 = self.client.patch(
                f"/api/teacher/courses/{course.id}/",
                {
                    "category": self.category.id,
                    "subcategory": self.subcategory.id,
                    "cover_image": self._img("rejected_cover.gif"),
                },
                format="multipart",
            )
        self.assertEqual(resp2.status_code, 202)
        approval2 = ApprovalRequest.objects.get(pk=resp2.data["approval_id"])
        staged2 = approval2.content_payload["payload"]["cover_image"]
        self.assertTrue(self._disk_path(staged2).exists())

        with self.captureOnCommitCallbacks(execute=True):
            approval2.status = ApprovalRequest.ApprovalStatus.REJECTED
            approval2.rejection_reason = "Cover does not fit"
            approval2.save()
        course.refresh_from_db()
        self.assertEqual(course.cover_image.name, staged1)
        self.assertTrue(self._disk_path(staged1).exists())
        self.assertFalse(self._disk_path(staged2).exists())

    # ------------------------------------------------------------------
    # 2. Bundle Cover Image & Link Switching
    # ------------------------------------------------------------------
    def test_bundle_cover_replace_switch_to_link_and_delete(self):
        course = Course.objects.create(
            name="Bundle Course",
            subcategory=self.subcategory,
            price=200,
            is_published=True,
        )
        self.client.force_authenticate(self.admin)

        with self.captureOnCommitCallbacks(execute=True):
            create_resp = self.client.post(
                "/api/teacher/courses/bundles/",
                {
                    "name": "Bangla Bundle",
                    "category_id": self.category.id,
                    "course_ids": [course.id],
                    "cover_image": self._img("bundle_1.gif"),
                },
                format="multipart",
            )
        self.assertEqual(create_resp.status_code, 201)
        bundle = Bundle.objects.get(pk=create_resp.data["data"]["id"])
        cover1 = bundle.cover_image.name
        self.assertTrue(self._disk_path(cover1).exists())

        # Replace with another cover image -> cover1 deleted
        with self.captureOnCommitCallbacks(execute=True):
            patch_resp = self.client.patch(
                f"/api/teacher/courses/bundles/{bundle.id}/",
                {"cover_image": self._img("bundle_2.gif")},
                format="multipart",
            )
        self.assertEqual(patch_resp.status_code, 200)
        bundle.refresh_from_db()
        cover2 = bundle.cover_image.name
        self.assertFalse(self._disk_path(cover1).exists())
        self.assertTrue(self._disk_path(cover2).exists())

        # Switch to cover_image_url link -> cover2 deleted
        with self.captureOnCommitCallbacks(execute=True):
            link_resp = self.client.patch(
                f"/api/teacher/courses/bundles/{bundle.id}/",
                {"cover_image_url": "https://cdn.example.com/bundle_link.png"},
                format="json",
            )
        self.assertEqual(link_resp.status_code, 200)
        bundle.refresh_from_db()
        self.assertFalse(bool(bundle.cover_image))
        self.assertFalse(self._disk_path(cover2).exists())

    # ------------------------------------------------------------------
    # 3. Profile Pictures (Student, Manager/Staff, Teacher Approval Flow)
    # ------------------------------------------------------------------
    def test_student_and_manager_profile_picture_replace_and_user_delete(self):
        # Student replaces profile picture, then deletes account
        self.client.force_authenticate(self.student)
        with self.captureOnCommitCallbacks(execute=True):
            r1 = self.client.put(
                "/api/student/authentication/profile/",
                {"profile_picture": self._img("student_1.gif")},
                format="multipart",
            )
        self.assertEqual(r1.status_code, 200)
        self.student_profile.refresh_from_db()
        pic1 = self.student_profile.profile_picture.name
        self.assertTrue(self._disk_path(pic1).exists())

        with self.captureOnCommitCallbacks(execute=True):
            r2 = self.client.put(
                "/api/student/authentication/profile/",
                {"profile_picture": self._img("student_2.gif")},
                format="multipart",
            )
        self.assertEqual(r2.status_code, 200)
        self.student_profile.refresh_from_db()
        pic2 = self.student_profile.profile_picture.name
        self.assertFalse(self._disk_path(pic1).exists())
        self.assertTrue(self._disk_path(pic2).exists())

        with self.captureOnCommitCallbacks(execute=True):
            self.student.delete()
        self.assertFalse(self._disk_path(pic2).exists())

        # Manager via StaffProfileSerializer & AdminUserManagement
        self.client.force_authenticate(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            m_create = self.client.post(
                "/api/teacher/access-management/users/",
                {
                    "email": "mgr_cleanup@example.com",
                    "phone_number": "01712340099",
                    "password": "Password123!",
                    "confirm_password": "Password123!",
                    "full_name": "Cleanup Manager",
                    "role": "manager",
                    "profile_picture": self._img("mgr_1.gif"),
                },
                format="multipart",
            )
        self.assertEqual(m_create.status_code, 201)
        mgr_user = User.objects.get(pk=m_create.data["data"]["id"])
        mp = ManagerProfile.objects.get(user=mgr_user)
        m_pic1 = mp.profile_picture.name
        self.assertTrue(self._disk_path(m_pic1).exists())

        self.client.force_authenticate(mgr_user)
        with self.captureOnCommitCallbacks(execute=True):
            m_update = self.client.patch(
                "/api/teacher/authentication/settings/profile/",
                {"profile_picture": self._img("mgr_2.gif")},
                format="multipart",
            )
        self.assertEqual(m_update.status_code, 200)
        mp.refresh_from_db()
        m_pic2 = mp.profile_picture.name
        self.assertFalse(self._disk_path(m_pic1).exists())
        self.assertTrue(self._disk_path(m_pic2).exists())

        with self.captureOnCommitCallbacks(execute=True):
            mgr_user.delete()
        self.assertFalse(self._disk_path(m_pic2).exists())

    def test_teacher_profile_picture_staged_approval_approve_and_reject(self):
        self.teacher_profile.profile_picture = self._img("teacher_initial.gif")
        self.teacher_profile.save()
        initial_pic = self.teacher_profile.profile_picture.name
        self.assertTrue(self._disk_path(initial_pic).exists())

        self.client.force_authenticate(self.teacher)
        with self.captureOnCommitCallbacks(execute=True):
            resp1 = self.client.patch(
                "/api/teacher/authentication/settings/profile/",
                {"profile_picture": self._img("teacher_approved.gif")},
                format="multipart",
            )
        self.assertEqual(resp1.status_code, 200)
        approval1 = ApprovalRequest.objects.get(pk=resp1.data["data"]["approval_id"])
        staged1 = approval1.content_payload["payload"]["profile_picture"]
        self.assertTrue(self._disk_path(initial_pic).exists())
        self.assertTrue(self._disk_path(staged1).exists())

        # Approve -> profile gets new file in profile_pictures/, initial & staged1 deleted
        with self.captureOnCommitCallbacks(execute=True):
            apply_approval_request(approval1, None)
            approval1.status = ApprovalRequest.ApprovalStatus.APPROVED
            approval1.save()
        self.teacher_profile.refresh_from_db()
        approved_pic = self.teacher_profile.profile_picture.name
        self.assertTrue(approved_pic.startswith("profile_pictures/"))
        self.assertTrue(self._disk_path(approved_pic).exists())
        self.assertFalse(self._disk_path(initial_pic).exists())
        self.assertFalse(self._disk_path(staged1).exists())

        # Submit second picture and reject -> staged2 deleted, approved_pic stays
        with self.captureOnCommitCallbacks(execute=True):
            resp2 = self.client.patch(
                "/api/teacher/authentication/settings/profile/",
                {"profile_picture": self._img("teacher_rejected.gif")},
                format="multipart",
            )
        self.assertEqual(resp2.status_code, 200)
        approval2 = ApprovalRequest.objects.get(pk=resp2.data["data"]["approval_id"])
        staged2 = approval2.content_payload["payload"]["profile_picture"]
        self.assertTrue(self._disk_path(staged2).exists())

        with self.captureOnCommitCallbacks(execute=True):
            approval2.status = ApprovalRequest.ApprovalStatus.REJECTED
            approval2.rejection_reason = "Blurry photo"
            approval2.save()
        self.assertTrue(self._disk_path(approved_pic).exists())
        self.assertFalse(self._disk_path(staged2).exists())

    # ------------------------------------------------------------------
    # 4. Lesson & Module Video Lecture Media (Video, Audio, Image, Link)
    # ------------------------------------------------------------------
    def test_module_video_lecture_replace_link_and_delete(self):
        course = Course.objects.create(name="Video Course", subcategory=self.subcategory)
        course.teachers.add(self.teacher_profile)
        module = Module.objects.create(course=course, title="Module 1")

        self.client.force_authenticate(self.teacher)
        with self.captureOnCommitCallbacks(execute=True):
            create_resp = self.client.post(
                f"/api/teacher/lessons/module-video-lectures/?module_id={module.id}",
                {"title": "Lecture 1", "file": self._file("video1.mp4", b"video1", "video/mp4")},
                format="multipart",
            )
        self.assertEqual(create_resp.status_code, 201)
        lecture = ModuleVideoLecture.objects.get(pk=create_resp.data["data"]["id"])
        vid1 = lecture.file.name
        self.assertTrue(self._disk_path(vid1).exists())

        # Replace with new video file -> vid1 deleted
        with self.captureOnCommitCallbacks(execute=True):
            patch_resp = self.client.patch(
                f"/api/teacher/lessons/module-video-lectures/?module_id={module.id}&module_video_id={lecture.id}",
                {"file": self._file("video2.mp4", b"video2", "video/mp4")},
                format="multipart",
            )
        self.assertEqual(patch_resp.status_code, 200)
        lecture.refresh_from_db()
        vid2 = lecture.file.name
        self.assertFalse(self._disk_path(vid1).exists())
        self.assertTrue(self._disk_path(vid2).exists())

        # Switch to YouTube link -> vid2 deleted
        with self.captureOnCommitCallbacks(execute=True):
            link_resp = self.client.patch(
                f"/api/teacher/lessons/module-video-lectures/?module_id={module.id}&module_video_id={lecture.id}",
                {"external_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
                format="json",
            )
        self.assertEqual(link_resp.status_code, 200)
        lecture.refresh_from_db()
        self.assertFalse(bool(lecture.file))
        self.assertFalse(self._disk_path(vid2).exists())

    def test_lesson_resource_audio_image_video_replace_link_and_delete(self):
        course = Course.objects.create(name="Lesson Course", subcategory=self.subcategory)
        course.teachers.add(self.teacher_profile)
        module = Module.objects.create(course=course, title="Module 1")

        self.client.force_authenticate(self.teacher)
        resources_create = [
            {"title": "Audio 1", "content_type": "audio", "file_key": "audio_0"},
            {"title": "Image 1", "content_type": "image", "file_key": "img_0"},
        ]
        with self.captureOnCommitCallbacks(execute=True):
            create_resp = self.client.post(
                f"/api/teacher/lessons/?module_id={module.id}",
                {
                    "title": "Lesson 1",
                    "resources": json.dumps(resources_create),
                    "audio_0": self._file("audio1.mp3", b"a1", "audio/mpeg"),
                    "img_0": self._img("res_img1.gif"),
                },
                format="multipart",
            )
        self.assertEqual(create_resp.status_code, 201)
        lesson = Lesson.objects.get(pk=create_resp.data["data"]["id"])
        audio_res = lesson.resources.get(content_type=LessonResourceType.AUDIO)
        img_res = lesson.resources.get(content_type=LessonResourceType.IMAGE)
        audio1_path = audio_res.file.name
        img1_path = img_res.file.name
        self.assertTrue(self._disk_path(audio1_path).exists())
        self.assertTrue(self._disk_path(img1_path).exists())

        # Replace audio with new audio, and switch image resource to external_link
        resources_update = [
            {"id": audio_res.id, "title": "Audio 2", "content_type": "audio", "file_key": "audio_new"},
            {
                "id": img_res.id,
                "title": "External Link",
                "content_type": "external_link",
                "external_url": "https://example.com/resource",
            },
        ]
        with self.captureOnCommitCallbacks(execute=True):
            patch_resp = self.client.patch(
                f"/api/teacher/lessons/?lesson_id={lesson.id}",
                {
                    "resources": json.dumps(resources_update),
                    "audio_new": self._file("audio2.mp3", b"a2", "audio/mpeg"),
                },
                format="multipart",
            )
        self.assertEqual(patch_resp.status_code, 200)
        audio_res.refresh_from_db()
        img_res.refresh_from_db()
        audio2_path = audio_res.file.name
        self.assertFalse(self._disk_path(audio1_path).exists())
        self.assertTrue(self._disk_path(audio2_path).exists())
        self.assertFalse(bool(img_res.file))
        self.assertFalse(self._disk_path(img1_path).exists())

        # Delete lesson -> audio2_path deleted via cascade
        with self.captureOnCommitCallbacks(execute=True):
            del_resp = self.client.delete(f"/api/teacher/lessons/?lesson_id={lesson.id}")
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(self._disk_path(audio2_path).exists())

    # ------------------------------------------------------------------
    # 5. MCQ & CQ Media (Image, Audio, Video, Attachments, Links)
    # ------------------------------------------------------------------
    def test_mcq_question_media_replace_switch_to_link_and_delete(self):
        course = Course.objects.create(name="MCQ Course", subcategory=self.subcategory)
        course.teachers.add(self.teacher_profile)
        module = Module.objects.create(course=course, title="Module 1")

        self.client.force_authenticate(self.teacher)
        questions_create = [
            {
                "question": "Q1",
                "option_a": "A",
                "option_b": "B",
                "option_c": "C",
                "option_d": "D",
                "correct_option": "A",
                "image_key": "q_img",
                "explanation_image_key": "exp_img",
                "explanation_audio_key": "exp_aud",
                "explanation_video_key": "exp_vid",
            }
        ]
        with self.captureOnCommitCallbacks(execute=True):
            create_resp = self.client.post(
                f"/api/teacher/mcqs/?module_id={module.id}",
                {
                    "title": "MCQ 1",
                    "questions": json.dumps(questions_create),
                    "q_img": self._img("q1.gif"),
                    "exp_img": self._img("exp1.gif"),
                    "exp_aud": self._file("exp1.mp3", b"aud1", "audio/mpeg"),
                    "exp_vid": self._file("exp1.mp4", b"vid1", "video/mp4"),
                },
                format="multipart",
            )
        self.assertEqual(create_resp.status_code, 201)
        mcq = CourseMCQ.objects.get(pk=create_resp.data["data"]["id"])
        q = mcq.questions.first()
        paths_v1 = [
            q.image.name,
            q.explanation_image.name,
            q.explanation_audio.name,
            q.explanation_video.name,
        ]
        for p in paths_v1:
            self.assertTrue(self._disk_path(p).exists())

        # Replace q_img & exp_aud with new files, switch exp_vid to URL link, clear exp_img
        questions_update = [
            {
                "id": q.id,
                "question": "Q1 Updated",
                "option_a": "A",
                "option_b": "B",
                "option_c": "C",
                "option_d": "D",
                "correct_option": "B",
                "image_key": "q_img_2",
                "clear_explanation_image": True,
                "explanation_audio_key": "exp_aud_2",
                "explanation_video_url": "https://youtube.com/watch?v=123",
            }
        ]
        with self.captureOnCommitCallbacks(execute=True):
            patch_resp = self.client.patch(
                f"/api/teacher/mcqs/?mcq_id={mcq.id}",
                {
                    "questions": json.dumps(questions_update),
                    "q_img_2": self._img("q2.gif"),
                    "exp_aud_2": self._file("exp2.mp3", b"aud2", "audio/mpeg"),
                },
                format="multipart",
            )
        self.assertEqual(patch_resp.status_code, 200)
        q.refresh_from_db()
        for old_p in paths_v1:
            self.assertFalse(self._disk_path(old_p).exists(), f"{old_p} should be deleted")
        self.assertTrue(self._disk_path(q.image.name).exists())
        self.assertFalse(bool(q.explanation_image))
        self.assertTrue(self._disk_path(q.explanation_audio.name).exists())
        self.assertFalse(bool(q.explanation_video))

        q_img2 = q.image.name
        exp_aud2 = q.explanation_audio.name

        # Delete MCQ -> remaining files deleted
        with self.captureOnCommitCallbacks(execute=True):
            del_resp = self.client.delete(f"/api/teacher/mcqs/?mcq_id={mcq.id}")
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(self._disk_path(q_img2).exists())
        self.assertFalse(self._disk_path(exp_aud2).exists())

    def test_cq_question_and_student_answer_attachment_cleanup(self):
        course = Course.objects.create(name="CQ Course", subcategory=self.subcategory)
        course.teachers.add(self.teacher_profile)
        module = Module.objects.create(course=course, title="Module 1")
        cq = CourseCQ.objects.create(module=module, title="CQ 1", is_published=True)

        self.client.force_authenticate(self.teacher)
        with self.captureOnCommitCallbacks(execute=True):
            q_resp = self.client.post(
                f"/api/teacher/mcqs/cqs-questions/?cq_id={cq.id}",
                {
                    "question": "Explain gravity",
                    "order": 1,
                    "marks": 5,
                    "question_image": self._img("cq_q1.gif"),
                    "answer_attachment": self._file("cq_ans1.pdf", b"%PDF", "application/pdf"),
                },
                format="multipart",
            )
        self.assertEqual(q_resp.status_code, 201)
        cq_q = CourseCQQuestion.objects.get(pk=q_resp.data["data"]["id"])
        q_img1 = cq_q.question_image.name
        ans_att1 = cq_q.answer_attachment.name
        self.assertTrue(self._disk_path(q_img1).exists())
        self.assertTrue(self._disk_path(ans_att1).exists())

        # Switch question_image to URL and replace answer_attachment
        with self.captureOnCommitCallbacks(execute=True):
            p_resp = self.client.patch(
                f"/api/teacher/mcqs/cqs-questions/?question_id={cq_q.id}",
                {
                    "question_image_url": "https://cdn.example.com/cq_q_link.png",
                    "answer_attachment": self._file("cq_ans2.pdf", b"%PDF2", "application/pdf"),
                },
                format="multipart",
            )
        self.assertEqual(p_resp.status_code, 200)
        cq_q.refresh_from_db()
        ans_att2 = cq_q.answer_attachment.name
        self.assertFalse(bool(cq_q.question_image))
        self.assertFalse(self._disk_path(q_img1).exists())
        self.assertFalse(self._disk_path(ans_att1).exists())
        self.assertTrue(self._disk_path(ans_att2).exists())

        # Student submits an answer with attachment, then attempt is deleted
        attempt = CQAttempt.objects.create(user=self.student, cq=cq, is_submitted=True)
        with self.captureOnCommitCallbacks(execute=True):
            ans = CQQuestionAnswer.objects.create(
                attempt=attempt,
                question=cq_q,
                submitted_file=self._file("student_ans.pdf", b"%PDF3", "application/pdf"),
            )
        student_file = ans.submitted_file.name
        self.assertTrue(self._disk_path(student_file).exists())

        with self.captureOnCommitCallbacks(execute=True):
            cq.delete()
        self.assertFalse(self._disk_path(ans_att2).exists())
        self.assertFalse(self._disk_path(student_file).exists())

    # ------------------------------------------------------------------
    # 6. Review Image & Shared Reference Protection
    # ------------------------------------------------------------------
    def test_review_image_replace_and_delete(self):
        self.client.force_authenticate(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            create_resp = self.client.post(
                "/api/teacher/reviews/",
                {"name": "Student A", "review": "Great!", "image": self._img("rev1.gif")},
                format="multipart",
            )
        self.assertEqual(create_resp.status_code, 201)
        review = Review.objects.get(pk=create_resp.data["data"]["id"])
        rev1 = review.image.name
        self.assertTrue(self._disk_path(rev1).exists())

        with self.captureOnCommitCallbacks(execute=True):
            patch_resp = self.client.patch(
                f"/api/teacher/reviews/{review.id}/",
                {"image": self._img("rev2.gif")},
                format="multipart",
            )
        self.assertEqual(patch_resp.status_code, 200)
        review.refresh_from_db()
        rev2 = review.image.name
        self.assertFalse(self._disk_path(rev1).exists())
        self.assertTrue(self._disk_path(rev2).exists())

        with self.captureOnCommitCallbacks(execute=True):
            del_resp = self.client.delete(f"/api/teacher/reviews/{review.id}/")
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(self._disk_path(rev2).exists())

    def test_shared_storage_path_not_deleted_while_still_referenced(self):
        shared_path = default_storage.save("course_covers/shared.gif", self._img("shared.gif"))
        c1 = Course.objects.create(name="Course 1", subcategory=self.subcategory, cover_image=shared_path)
        c2 = Course.objects.create(name="Course 2", subcategory=self.subcategory, cover_image=shared_path)

        with self.captureOnCommitCallbacks(execute=True):
            c1.delete()
        # Still referenced by c2 -> must stay on disk
        self.assertTrue(self._disk_path(shared_path).exists())

        with self.captureOnCommitCallbacks(execute=True):
            c2.delete()
        # No references left -> now deleted
        self.assertFalse(self._disk_path(shared_path).exists())

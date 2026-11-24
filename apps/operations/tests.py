from apps.operations.services import create_approval_request
from apps.operations.models import ApprovalRequest
from apps.monitor.models import ActivityLog
from decimal import Decimal
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.authentication.models import User, UserRole
from apps.courses.models import Category, Course, Subcategory
from apps.payments.models import (
    CourseEnrollment,
    EnrollmentStatus,
    PaymentSubmission,
    PaymentSubmissionStatus,
)
from apps.teacher_dashboard.models import TeacherProfile


class OperationsEndpointsTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin_user = User.objects.create_user(
            email="operations_admin@prothoma.com",
            phone_number="01799990002",
            password="Password123!",
            role=UserRole.SUPER_ADMIN,
            is_staff=True,
            is_superuser=True,
            is_active=True,
        )
        self.client.force_authenticate(user=self.admin_user)

        self.student_user = User.objects.create_user(
            email="student_test@prothoma.com",
            phone_number="01320392023",
            password="Password123!",
            role=UserRole.STUDENT,
            is_active=True,
        )

        self.teacher_user = User.objects.create_user(
            email="teacher_test@prothoma.com",
            phone_number="01711112222",
            password="Password123!",
            role=UserRole.TEACHER,
            is_active=True,
        )
        self.teacher_profile = (
            getattr(self.teacher_user, "teacher_profile", None)
            or TeacherProfile.objects.filter(user=self.teacher_user).first()
            or TeacherProfile.objects.create(user=self.teacher_user, full_name="Test Teacher")
        )

        self.category = Category.objects.create(name="HSC", slug="hsc")
        self.subcategory = Subcategory.objects.create(category=self.category, name="HSC 2027", slug="hsc-2027")
        self.course = Course.objects.create(
            name="Bangla 1st Paper",
            slug="bangla-1st-paper",
            subcategory=self.subcategory,
            price=Decimal("2400.00"),
            is_published=True,
        )
        self.course.teachers.add(self.teacher_profile)

        self.submission = PaymentSubmission.objects.create(
            user=self.student_user,
            course=self.course,
            payment_method="bkash",
            transaction_id="ahdnsll3r3rn",
            bkash_phone_number="01320392023",
            amount=Decimal("2400.00"),
            status=PaymentSubmissionStatus.PENDING,
        )

    def test_operations_payments_list_endpoint(self):
        response = self.client.get("/api/teacher/payments/list/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
        self.assertIn("pagination", response.data)
        self.assertEqual(len(response.data["data"]), 1)
        item = response.data["data"][0]
        self.assertEqual(item["id"], self.submission.id)
        self.assertEqual(item["course_name"], "Bangla 1st Paper")
        self.assertEqual(item["category_name"], "HSC")
        self.assertEqual(item["subcategory_name"], "HSC 2027")
        self.assertEqual(item["payment_method"], "bkash")
        self.assertEqual(item["payment_from"], "01320392023")
        self.assertEqual(item["transaction_id"], "ahdnsll3r3rn")
        self.assertEqual(item["status"], PaymentSubmissionStatus.PENDING)

    def test_operations_payments_stats_endpoint(self):
        response = self.client.get("/api/teacher/payments/stats/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        stats = response.data.get("data", response.data)
        self.assertIn("total_payments", stats)
        self.assertIn("pending_payments", stats)
        self.assertIn("approved_payments", stats)
        self.assertIn("rejected_payments", stats)
        self.assertEqual(stats["total_payments"]["count"], 1)
        self.assertEqual(stats["pending_payments"]["count"], 1)
        self.assertEqual(stats["approved_payments"]["count"], 0)
        self.assertEqual(stats["rejected_payments"]["count"], 0)

    def test_operations_payment_detail_view(self):
        response = self.client.get(f"/api/teacher/payments/{self.submission.id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["data"]["id"], self.submission.id)
        self.assertEqual(response.data["data"]["transaction_id"], "ahdnsll3r3rn")

    def test_operations_payment_approve_flow(self):
        # Test direct approve endpoint
        response = self.client.post(f"/api/teacher/payments/{self.submission.id}/approve/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, PaymentSubmissionStatus.APPROVED)
        self.assertEqual(self.submission.reviewed_by, self.admin_user)
        self.assertIsNotNone(self.submission.reviewed_at)

        # Verify CourseEnrollment is automatically created and ACTIVE
        enrollment = CourseEnrollment.objects.get(user=self.student_user, course=self.course)
        self.assertEqual(enrollment.status, EnrollmentStatus.ACTIVE)

    def test_operations_payment_reject_flow(self):
        # Test direct reject endpoint with reason
        reason = "Transaction ID did not match bank record."
        response = self.client.post(
            f"/api/teacher/payments/{self.submission.id}/reject/",
            {"rejection_reason": reason},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, PaymentSubmissionStatus.REJECTED)
        self.assertEqual(self.submission.rejection_reason, reason)
        self.assertEqual(self.submission.reviewed_by, self.admin_user)

    def test_cannot_modify_already_reviewed_submission(self):
        # 1. Approve first
        res = self.client.post(f"/api/teacher/payments/{self.submission.id}/approve/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        # 2. Try to re-approve -> Should fail (400)
        re_approve_res = self.client.post(f"/api/teacher/payments/{self.submission.id}/approve/")
        self.assertEqual(re_approve_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Try to reject an already approved submission -> Should fail (400)
        reject_res = self.client.post(
            f"/api/teacher/payments/{self.submission.id}/reject/",
            {"rejection_reason": "Change my mind"},
        )
        self.assertEqual(reject_res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_reject_without_reason_fails(self):
        # Rejection reason is required
        response = self.client.post(
            f"/api/teacher/payments/{self.submission.id}/reject/",
            {"rejection_reason": ""},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_operations_payment_search_and_filter(self):
        # Filter by status
        res = self.client.get("/api/teacher/payments/list/?status=pending")
        self.assertEqual(len(res.data["data"]), 1)

        res_approved = self.client.get("/api/teacher/payments/list/?status=approved")
        self.assertEqual(len(res_approved.data["data"]), 0)

        # Search by transaction ID
        res_search = self.client.get("/api/teacher/payments/list/?search=ahdnsll3r3rn")
        self.assertEqual(len(res_search.data["data"]), 1)

        # Search by nonexistent
        res_none = self.client.get("/api/teacher/payments/list/?search=nonexistent_trx")
        self.assertEqual(len(res_none.data["data"]), 0)

    def test_operations_enrollments_list_and_create(self):
        # Create manual enrollment
        response = self.client.post("/api/teacher/payments/enrollments/", {
            "user_id": self.student_user.id,
            "course_id": self.course.id,
            "enrollment_reason": "Special scholarship enrollment",
            "payment_method": "cash",
            "payment_amount": "2400.00",
        })
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn("data", response.data)
        enrollment_id = response.data["data"]["id"]
        self.assertEqual(response.data["data"]["user"], self.student_user.id)
        self.assertEqual(response.data["data"]["status"], EnrollmentStatus.ACTIVE)
        self.assertEqual(response.data["data"]["course_name"], "Bangla 1st Paper")
        self.assertEqual(response.data["data"]["category_name"], "HSC")

        # List enrollments
        list_res = self.client.get("/api/teacher/payments/enrollments/")
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(list_res.data["data"]), 1)

        # Filter by status
        list_active = self.client.get("/api/teacher/payments/enrollments/?status=active")
        self.assertEqual(list_active.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_active.data["data"]), 1)

        # Search by student email
        search_res = self.client.get(f"/api/teacher/payments/enrollments/?search={self.student_user.email}")
        self.assertEqual(search_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(search_res.data["data"]), 1)

    def test_operations_enrollment_stats(self):
        # Create an enrollment
        CourseEnrollment.objects.create(
            user=self.student_user,
            course=self.course,
            status=EnrollmentStatus.ACTIVE,
            granted_by=self.admin_user,
        )
        response = self.client.get("/api/teacher/payments/enrollments/stats/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        stats = response.data.get("data", response.data)
        self.assertIn("total_enrollments", stats)
        self.assertIn("active_enrollments", stats)
        self.assertIn("pending_enrollments", stats)
        self.assertIn("revoked_enrollments", stats)
        self.assertEqual(stats["total_enrollments"]["count"], 1)
        self.assertEqual(stats["active_enrollments"]["count"], 1)

    def test_operations_enrollment_activate_and_revoke(self):
        enrollment = CourseEnrollment.objects.create(
            user=self.student_user,
            course=self.course,
            status=EnrollmentStatus.PENDING,
            granted_by=self.admin_user,
        )

        # Direct Activate
        act_res = self.client.post(f"/api/teacher/payments/enrollments/{enrollment.id}/activate/")
        self.assertEqual(act_res.status_code, status.HTTP_200_OK)
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, EnrollmentStatus.ACTIVE)

        # Direct Revoke
        rev_res = self.client.post(f"/api/teacher/payments/enrollments/{enrollment.id}/revoke/")
        self.assertEqual(rev_res.status_code, status.HTTP_200_OK)
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, EnrollmentStatus.REVOKED)

        # PATCH endpoint
        patch_res = self.client.patch(
            f"/api/teacher/payments/enrollments/{enrollment.id}/",
            {"status": "active"},
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, EnrollmentStatus.ACTIVE)

    def test_operations_student_search(self):
        response = self.client.get("/api/teacher/payments/students/search/?search=student_test")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
        self.assertEqual(len(response.data["data"]), 1)
        student_data = response.data["data"][0]
        self.assertEqual(student_data["email"], "student_test@prothoma.com")
        self.assertEqual(student_data["user_id"], self.student_user.id)

    def test_operations_course_lookup(self):
        response = self.client.get(f"/api/teacher/payments/courses/?category_id={self.category.id}")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
        data = response.data["data"]
        courses_list = data["courses"] if isinstance(data, dict) and "courses" in data else data
        self.assertEqual(len(courses_list), 1)
        course_data = courses_list[0]
        self.assertEqual(course_data["name"], "Bangla 1st Paper")
        category_name = course_data.get("category_name") or (course_data.get("category") or {}).get("name")
        self.assertEqual(category_name, "HSC")



class ApprovalsEndpointsTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            email="approvals_admin@prothoma.com",
            phone_number="01799990005",
            password="Password123!",
            role=UserRole.SUPER_ADMIN,
            is_staff=True,
            is_superuser=True,
            is_active=True,
        )
        self.client.force_authenticate(user=self.admin)

        self.teacher_submitter = User.objects.create_user(
            email="sarah_jia@prothoma.com",
            phone_number="01811114444",
            password="Password123!",
            role=UserRole.TEACHER,
            is_active=True,
        )

        self.teacher_reviewer = User.objects.create_user(
            email="khan_hasin@prothoma.com",
            phone_number="01911115555",
            password="Password123!",
            role=UserRole.TEACHER,
            is_active=True,
        )

        # 1. Row 1: Module pending (Figma: Chapter 2 — Organic Chemistry)
        self.req_module = ApprovalRequest.objects.create(
            title="Chapter 2 — Organic Chemistry",
            subtitle="HSC Chemistry — Paper 2",
            request_type=ApprovalRequest.RequestType.MODULE,
            course_name="HSC Chemistry — Paper 2",
            category_name="HSC",
            submitted_by=self.teacher_submitter,
            reviewer=self.teacher_reviewer,
            reviewer_role="Teacher",
            status=ApprovalRequest.ApprovalStatus.PENDING,
            content_payload={"module_title": "Chapter 2 — Organic Chemistry", "total_lessons": 5},
        )

        # 2. Row 2: Lesson pending (Figma: Carbon Bonds and Functional Groups)
        self.req_lesson = ApprovalRequest.objects.create(
            title="Carbon Bonds and Functional Groups",
            subtitle="HSC Chemistry — Paper 2",
            request_type=ApprovalRequest.RequestType.LESSON,
            course_name="HSC Chemistry — Paper 2",
            category_name="HSC",
            submitted_by=self.teacher_submitter,
            reviewer=self.teacher_reviewer,
            reviewer_role="Teacher",
            status=ApprovalRequest.ApprovalStatus.PENDING,
            content_payload={"lesson_title": "Carbon Bonds", "content_html": "<p>Content</p>"},
        )

        # 3. Row 3: MCQ pending (Figma: Organic Chemistry: MCQ Set 1 - used in Review Approval Modal)
        self.req_mcq = ApprovalRequest.objects.create(
            title="Organic Chemistry: MCQ Set 1",
            subtitle="HSC Chemistry — Paper 2",
            request_type=ApprovalRequest.RequestType.MCQ,
            course_name="HSC Chemistry — Paper 2",
            category_name="HSC",
            submitted_by=self.teacher_submitter,
            reviewer=self.teacher_reviewer,
            reviewer_role="Teacher",
            status=ApprovalRequest.ApprovalStatus.PENDING,
            content_payload={
                "mcq_title": "Organic Chemistry: MCQ Set 1",
                "pass_score": 70,
                "mode": "quiz",
                "duration_minutes": 15,
                "questions": [
                    {
                        "id": 1,
                        "question": "Which of the following is an alkane?",
                        "options": ["Methane", "Ethene", "Ethyne", "Benzene"],
                        "correct_option_index": 0,
                    }
                ],
            },
        )

        # 4. Row 5: Course rejected (Figma: HSC Chemistry Full Course)
        self.req_course_rejected = ApprovalRequest.objects.create(
            title="HSC Chemistry Full Course",
            subtitle="Hsc 2027 • Complete course",
            request_type=ApprovalRequest.RequestType.COURSE,
            course_name="HSC Chemistry Full Course",
            category_name="HSC 2027",
            submitted_by=self.teacher_submitter,
            reviewer=self.admin,
            reviewer_role="Admin",
            status=ApprovalRequest.ApprovalStatus.REJECTED,
            rejection_reason="Questions 4 and 7 have ambiguous answer choices. Please revise them and explain each correct answer.",
            content_payload={"course_title": "HSC Chemistry Full Course", "price": 2400},
        )

        # 5. Row 6: Profile approved (Figma: Nadia Islam — Profile Update)
        self.req_profile_approved = ApprovalRequest.objects.create(
            title="Nadia Islam — Profile Update",
            subtitle="Teacher profile",
            request_type=ApprovalRequest.RequestType.PROFILE,
            course_name="",
            category_name="",
            submitted_by=self.teacher_submitter,
            reviewer=self.admin,
            reviewer_role="Admin",
            status=ApprovalRequest.ApprovalStatus.APPROVED,
            content_payload={"teacher_name": "Nadia Islam", "bio": "Updated bio"},
        )

    def test_approvals_list_endpoint(self):
        response = self.client.get("/api/teacher/operations/approvals/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
        data = response.data["data"]
        self.assertGreaterEqual(len(data), 5)

        # Verify Pending items have action 'ReView' and Rejected/Approved have 'View'
        mcq_row = next((item for item in data if item["id"] == self.req_mcq.id), None)
        self.assertIsNotNone(mcq_row)
        self.assertEqual(mcq_row["action"], "ReView")
        self.assertEqual(mcq_row["type"], "mcq")
        self.assertEqual(mcq_row["reviewer"]["role"], "Teacher")

        rejected_row = next((item for item in data if item["id"] == self.req_course_rejected.id), None)
        self.assertIsNotNone(rejected_row)
        self.assertEqual(rejected_row["action"], "View")
        self.assertEqual(rejected_row["status"], "rejected")

    def test_approvals_filtering_by_status_and_type(self):
        # Filter by pending status
        resp_pending = self.client.get("/api/teacher/operations/approvals/?status=pending")
        self.assertEqual(resp_pending.status_code, status.HTTP_200_OK)
        for row in resp_pending.data["data"]:
            self.assertEqual(row["status"], "pending")

        # Filter by type
        resp_mcq = self.client.get("/api/teacher/operations/approvals/?type=mcq")
        self.assertEqual(resp_mcq.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp_mcq.data["data"]), 1)
        self.assertEqual(resp_mcq.data["data"][0]["type"], "mcq")

    def test_approvals_filtering_by_course_and_search(self):
        # course/category filters use case-insensitive exact match (like status/type)
        resp_course = self.client.get("/api/teacher/operations/approvals/?course=HSC Chemistry — Paper 2")
        self.assertEqual(resp_course.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(resp_course.data["data"]), 3)

        resp_course_partial = self.client.get("/api/teacher/operations/approvals/?course=Chemistry")
        self.assertEqual(resp_course_partial.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp_course_partial.data["data"]), 0)

        resp_search = self.client.get("/api/teacher/operations/approvals/?search=Nadia")
        self.assertEqual(resp_search.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp_search.data["data"]), 1)
        self.assertEqual(resp_search.data["data"][0]["request"]["title"], "Nadia Islam — Profile Update")

    def test_approvals_stats_kpi_cards(self):
        response = self.client.get("/api/teacher/operations/approvals/stats/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        stats = response.data["data"]

        self.assertIn("pending_approvals", stats)
        self.assertIn("approved_approvals", stats)
        self.assertIn("rejected_approvals", stats)

        self.assertGreaterEqual(stats["pending_approvals"]["value"], 3)
        self.assertGreaterEqual(stats["approved_approvals"]["value"], 1)
        self.assertGreaterEqual(stats["rejected_approvals"]["value"], 1)

    def test_review_approval_detail_modal(self):
        response = self.client.get(f"/api/teacher/operations/approvals/{self.req_mcq.id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        item = response.data["data"]

        # Content payload delivered for Review Approval modal
        self.assertIn("content_payload", item)
        self.assertEqual(item["content_payload"]["mcq_title"], "Organic Chemistry: MCQ Set 1")
        self.assertEqual(len(item["content_payload"]["questions"]), 1)

    def test_view_approval_detail_with_review_feedback(self):
        response = self.client.get(f"/api/teacher/operations/approvals/{self.req_course_rejected.id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        item = response.data["data"]

        # Rejection reason present for 'Review Feedback' banner in View Approval modal
        self.assertIn("rejection_reason", item)
        self.assertIn("Questions 4 and 7 have ambiguous answer choices", item["rejection_reason"])

    def test_approval_approve_action(self):
        response = self.client.post(
            f"/api/teacher/operations/approvals/{self.req_mcq.id}/action/",
            data={"action": "approve"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.req_mcq.refresh_from_db()
        self.assertEqual(self.req_mcq.status, ApprovalRequest.ApprovalStatus.APPROVED)
        self.assertIsNotNone(self.req_mcq.reviewed_at)

        # Verify activity was logged in apps.monitor ActivityLog!
        log_entry = ActivityLog.objects.filter(action="approval.approved").first()
        self.assertIsNotNone(log_entry)
        self.assertIn("Approved", log_entry.title)

    def test_approval_reject_action_with_reason(self):
        # 1. Missing rejection reason should fail
        resp_fail = self.client.post(
            f"/api/teacher/operations/approvals/{self.req_lesson.id}/action/",
            data={"action": "reject", "rejection_reason": ""},
            format="json",
        )
        self.assertEqual(resp_fail.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Valid rejection reason succeeds
        feedback_text = "The article needs clearer examples in section 3."
        resp_ok = self.client.post(
            f"/api/teacher/operations/approvals/{self.req_lesson.id}/action/",
            data={"action": "reject", "rejection_reason": feedback_text},
            format="json",
        )
        self.assertEqual(resp_ok.status_code, status.HTTP_200_OK)
        self.req_lesson.refresh_from_db()
        self.assertEqual(self.req_lesson.status, ApprovalRequest.ApprovalStatus.REJECTED)
        self.assertEqual(self.req_lesson.rejection_reason, feedback_text)

        # Verify activity was logged in apps.monitor ActivityLog!
        log_entry = ActivityLog.objects.filter(action="approval.rejected").first()
        self.assertIsNotNone(log_entry)
        self.assertIn("Rejected", log_entry.title)

    def test_automatic_approval_request_creation(self):
        # Automatically triggered when teacher/manager saves content in their workspace
        req = create_approval_request(
            title="Naming Alkanes Video",
            subtitle="HSC Chemistry — Paper 2",
            request_type=ApprovalRequest.RequestType.VIDEO,
            course_name="HSC Chemistry — Paper 2",
            category_name="HSC",
            submitted_by=self.teacher_submitter,
            content_payload={
                "video_url": "https://cdn.prothoma.academy/v/alkanes.mp4",
                "duration": 1800,
            },
        )
        self.assertIsNotNone(req.id)
        self.assertEqual(req.status, ApprovalRequest.ApprovalStatus.PENDING)
        self.assertEqual(req.submitted_by, self.teacher_submitter)

        # Verify activity was automatically logged in apps.monitor ActivityLog!
        log_entry = ActivityLog.objects.filter(action="approval.submitted").first()
        self.assertIsNotNone(log_entry)
        self.assertIn("Submitted", log_entry.title)

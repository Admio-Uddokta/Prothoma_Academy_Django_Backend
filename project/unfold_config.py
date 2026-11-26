from django.urls import reverse_lazy


UNFOLD = {
    "SITE_TITLE": "Teaching Platform Admin",
    "SITE_HEADER": "Teaching Platform",
    "SITE_SYMBOL": "auto_stories",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": True,
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": [
            {
                "title": "Dashboard",
                "separator": False,
                "collapsible": False,
                "items": [
                    {
                        "title": "Overview",
                        "icon": "dashboard",
                        "link": reverse_lazy("admin:index"),
                    },
                ],
            },
            {
                "title": "People",
                "separator": True,
                "collapsible": False,
                "items": [
                    {"title": "Users", "icon": "person", "link": reverse_lazy("admin:authentication_user_changelist")},
                    {"title": "Teachers", "icon": "school", "link": reverse_lazy("admin:teacher_dashboard_teacherprofile_changelist")},
                    {"title": "Students", "icon": "groups", "link": reverse_lazy("admin:student_dashboard_studentprofile_changelist")},
                    {"title": "Device Sessions", "icon": "devices", "link": reverse_lazy("admin:student_dashboard_studentdevicesession_changelist")},
                    {"title": "Email OTPs", "icon": "mark_email_read", "link": reverse_lazy("admin:authentication_otp_changelist")},
                ],
            },
            {
                "title": "Curriculum",
                "separator": True,
                "collapsible": False,
                "items": [
                    {"title": "Categories", "icon": "category", "link": reverse_lazy("admin:courses_category_changelist")},
                    {"title": "Subcategories", "icon": "segment", "link": reverse_lazy("admin:courses_subcategory_changelist")},
                    {"title": "Courses", "icon": "school", "link": reverse_lazy("admin:courses_course_changelist")},
                    {"title": "Modules", "icon": "menu_book", "link": reverse_lazy("admin:lessons_module_changelist")},
                    {"title": "Lessons", "icon": "library_books", "link": reverse_lazy("admin:lessons_lesson_changelist")},
                    {"title": "Lesson Resources", "icon": "video_library", "link": reverse_lazy("admin:lessons_lessonresource_changelist")},
                    {"title": "Module Video Lectures", "icon": "play_circle", "link": reverse_lazy("admin:lessons_modulevideolecture_changelist")},
                    {"title": "MCQs", "icon": "library_books", "link": reverse_lazy("admin:mcqs_coursemcq_changelist")},
                    {"title": "MCQ Questions", "icon": "quiz", "link": reverse_lazy("admin:mcqs_coursemcqquestion_changelist")},
                    {"title": "MCQ Attempts", "icon": "fact_check", "link": reverse_lazy("admin:mcqs_mcqattempt_changelist")},
                    {"title": "CQs", "icon": "help_outline", "link": reverse_lazy("admin:mcqs_coursecq_changelist")},
                    {"title": "CQ Questions", "icon": "edit_note", "link": reverse_lazy("admin:mcqs_coursecqquestion_changelist")},
                    {"title": "CQ Attempts", "icon": "help_center", "link": reverse_lazy("admin:mcqs_cqattempt_changelist")},
                    {"title": "CQ Answers", "icon": "grading", "link": reverse_lazy("admin:mcqs_cqquestionanswer_changelist")},
                ],
            },
            {
                "title": "Commerce",
                "separator": True,
                "collapsible": False,
                "items": [
                    {"title": "Payment Submissions", "icon": "shopping_cart", "link": reverse_lazy("admin:payments_paymentsubmission_changelist")},
                    {"title": "Enrollments", "icon": "how_to_reg", "link": reverse_lazy("admin:payments_courseenrollment_changelist")},
                ],
            },
            {
                "title": "Operations",
                "separator": True,
                "collapsible": False,
                "items": [
                    {"title": "Approval Requests", "icon": "approval", "link": reverse_lazy("admin:operations_approvalrequest_changelist")},
                ],
            },
            {
                "title": "Reviews",
                "separator": True,
                "collapsible": False,
                "items": [
                    {"title": "Reviews", "icon": "reviews", "link": reverse_lazy("admin:reviews_review_changelist")},
                ],
            },
            {
                "title": "Support",
                "separator": True,
                "collapsible": False,
                "items": [
                    {"title": "Support Tickets", "icon": "support_agent", "link": reverse_lazy("admin:support_supportticket_changelist")},
                ],
            },
        ],
    },
}

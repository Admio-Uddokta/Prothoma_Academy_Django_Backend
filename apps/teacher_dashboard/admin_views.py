from decimal import Decimal

from django.db.models import Q
from django.db import IntegrityError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.db.models import Sum

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated

from apps.authentication.models import OTP, User
from apps.student_dashboard.models import StudentDeviceSession, StudentProfile
from apps.teacher_dashboard.models import TeacherProfile
from apps.courses.models import Category, Course, CourseCertificate, Subcategory, Bundle
from apps.lessons.models import Lesson, Module
from apps.payments.models import (
    CourseEnrollment,
    EnrollmentStatus,
    PaymentInstruction,
    PaymentSubmission,
    PaymentSubmissionStatus,
)
from apps.mcqs.models import CourseCQ, CourseMCQ
from .admin_serializers import (
    AdminBundleSerializer,
    AdminCertificateSerializer,
    AdminDeviceSessionSerializer,
    AdminEnrollmentSerializer,
    AdminOTPSerializer,
    AdminPaymentInstructionSerializer,
    AdminPaymentSubmissionSerializer,
    AdminStudentProfileSerializer,
    AdminTeacherProfileSerializer,
    UserSerializer,
)


def _forbidden_response():
    return Response(
        {"message": "Admin access required."},
        status=status.HTTP_403_FORBIDDEN,
    )


class AdminDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return _forbidden_response()

        total_users = User.objects.count()
        total_admins = User.objects.filter(is_staff=True).count()
        total_teachers = TeacherProfile.objects.count()
        total_students = StudentProfile.objects.count()
        total_categories = Category.objects.count()
        total_subcategories = Subcategory.objects.count()
        total_courses = Course.objects.count()
        published_courses = Course.objects.filter(is_published=True).count()
        total_modules = Module.objects.count()
        total_lessons = Lesson.objects.count()
        total_cqs = CourseCQ.objects.count()
        total_mcqs = CourseMCQ.objects.count()
        total_enrollments = CourseEnrollment.objects.count()
        active_enrollments = CourseEnrollment.objects.filter(status=EnrollmentStatus.ACTIVE).count()
        pending_payment_submissions = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.PENDING).count()
        approved_payment_submissions = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.APPROVED).count()
        rejected_payment_submissions = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.REJECTED).count()
        total_certificates = CourseCertificate.objects.count()
        total_otps = OTP.objects.count()
        active_device_sessions = StudentDeviceSession.objects.count()
        payment_instructions = PaymentInstruction.objects.count()
        confirmed_revenue = (
            CourseEnrollment.objects.filter(status=EnrollmentStatus.ACTIVE)
            .aggregate(total=Sum("course__price"))
            .get("total")
            or Decimal("0")
        )

        recent_users = User.objects.order_by("-date_joined")[:5]
        recent_teachers = TeacherProfile.objects.select_related("user").prefetch_related("assigned_categories").order_by("-created_at")[:5]
        recent_payments = PaymentSubmission.objects.select_related("user", "course", "reviewed_by").order_by("-submitted_at")[:5]
        recent_enrollments = CourseEnrollment.objects.select_related("user", "course", "granted_by").order_by("-granted_at")[:5]

        return Response(
            {
                "message": "Admin dashboard retrieved successfully",
                "data": {
                    "summary": {
                        "total_users": total_users,
                        "total_admins": total_admins,
                        "total_teachers": total_teachers,
                        "total_students": total_students,
                        "total_categories": total_categories,
                        "total_subcategories": total_subcategories,
                        "total_courses": total_courses,
                        "published_courses": published_courses,
                        "total_modules": total_modules,
                        "total_lessons": total_lessons,
                        "total_cqs": total_cqs,
                        "total_mcqs": total_mcqs,
                        "total_enrollments": total_enrollments,
                        "active_enrollments": active_enrollments,
                        "pending_payment_submissions": pending_payment_submissions,
                        "approved_payment_submissions": approved_payment_submissions,
                        "rejected_payment_submissions": rejected_payment_submissions,
                        "total_certificates": total_certificates,
                        "total_otps": total_otps,
                        "active_device_sessions": active_device_sessions,
                        "payment_instructions": payment_instructions,
                        "confirmed_revenue": f"{confirmed_revenue:.2f}",
                    },
                    "recent_users": UserSerializer(recent_users, many=True).data,
                    "recent_teachers": AdminTeacherProfileSerializer(recent_teachers, many=True, context={"request": request}).data,
                    "recent_payments": AdminPaymentSubmissionSerializer(recent_payments, many=True, context={"request": request}).data,
                    "recent_enrollments": AdminEnrollmentSerializer(recent_enrollments, many=True, context={"request": request}).data,
                },
            },
            status=status.HTTP_200_OK,
        )


def _paginate(request, queryset):
    try:
        page = int(request.query_params.get("page", 1))
    except (TypeError, ValueError):
        page = 1
    if page < 1:
        page = 1

    try:
        limit = int(request.query_params.get("limit", 20))
    except (TypeError, ValueError):
        limit = 20
    if limit < 1:
        limit = 20

    total = queryset.count()
    start = (page - 1) * limit
    end = start + limit
    items = queryset[start:end]
    return items, total, page, limit


class AdminUserListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return _forbidden_response()

        queryset = User.objects.all()

        user_id = request.query_params.get("id") or request.query_params.get("user_id")
        if user_id and str(user_id).isdigit():
            queryset = queryset.filter(id=int(user_id))

        search = request.query_params.get("search")
        if search:
            search = search.strip()
            search_q = (
                Q(email__icontains=search)
                | Q(phone_number__icontains=search)
                | Q(student_profile__full_name__icontains=search)
                | Q(teacher_profile__full_name__icontains=search)
                | Q(manager_profile__full_name__icontains=search)
            )
            if search.isdigit():
                search_q |= Q(id=int(search))
            queryset = queryset.filter(search_q)

        role = request.query_params.get("role")
        if role:
            queryset = queryset.filter(role=role)

        is_staff = request.query_params.get("is_staff")
        if is_staff is not None:
            is_staff_value = is_staff.lower() == "true"
            queryset = queryset.filter(is_staff=is_staff_value)

        queryset = queryset.order_by("-date_joined")

        items, total, page, limit = _paginate(request, queryset)
        serializer = UserSerializer(items, many=True)

        return Response(
            {
                "message": "User list retrieved successfully",
                "data": serializer.data,
                "pagination": {
                    "total": total,
                    "page": page,
                    "limit": limit,
                    "pages": (total + limit - 1) // limit if limit else 1,
                },
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        if not request.user.is_staff:
            return _forbidden_response()

        email = request.data.get("email")
        password = request.data.get("password")
        full_name = request.data.get("full_name", "")
        phone_number = request.data.get("phone_number", "")
        role = request.data.get("role", "student")
        is_staff = bool(request.data.get("is_staff", False))
        is_active = bool(request.data.get("is_active", True))

        if not email and not phone_number:
            return Response(
                {"message": "Either email or phone_number is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not password:
            return Response(
                {"message": "Password is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if email and User.objects.filter(email=email.lower()).exists():
            return Response(
                {"message": "Email is already in use."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if phone_number and User.objects.filter(phone_number=phone_number).exists():
            return Response(
                {"message": "Phone number is already in use."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.create_user(
            email=email,
            password=password,
            full_name=full_name,
            phone_number=phone_number,
            role=role,
            is_staff=is_staff,
            is_active=is_active,
        )

        if role == "teacher":
            try:
                TeacherProfile.objects.update_or_create(user=user)
            except IntegrityError:
                pass
        elif role == "student":
            try:
                StudentProfile.objects.update_or_create(user=user)
            except IntegrityError:
                pass

        serializer = UserSerializer(user)

        return Response(
            {
                "message": "User created successfully",
                "data": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )


class AdminUserDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not request.user.is_staff:
            return _forbidden_response()

        user = get_object_or_404(User, pk=pk)
        serializer = UserSerializer(user)

        return Response(
            {
                "message": "User retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request, pk):
        if not request.user.is_staff:
            return _forbidden_response()

        user = get_object_or_404(User, pk=pk)

        email = request.data.get("email")
        if email is not None:
            email = email.lower()
            if User.objects.filter(email=email).exclude(pk=user.pk).exists():
                return Response(
                    {"message": "Email is already in use."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user.email = email

        full_name = request.data.get("full_name")
        if full_name is not None:
            user.full_name = full_name

        phone_number = request.data.get("phone_number")
        if phone_number is not None:
            if phone_number and User.objects.filter(phone_number=phone_number).exclude(pk=user.pk).exists():
                return Response(
                    {"message": "Phone number is already in use."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user.phone_number = phone_number

        role = request.data.get("role")
        if role is not None:
            user.role = role

        is_staff = request.data.get("is_staff")
        if is_staff is not None:
            user.is_staff = bool(is_staff)

        is_active = request.data.get("is_active")
        if is_active is not None:
            user.is_active = bool(is_active)

        password = request.data.get("password")
        if password:
            user.set_password(password)

        user.save()

        serializer = UserSerializer(user)

        return Response(
            {
                "message": "User updated successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request, pk):
        if not request.user.is_staff:
            return _forbidden_response()

        user = get_object_or_404(User, pk=pk)

        if user.pk == request.user.pk:
            return Response(
                {"message": "You cannot delete your own account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        hard_delete = request.query_params.get("hard_delete", "false").lower() == "true"

        if hard_delete:
            user.delete()
            return Response(
                {
                    "message": "User deleted successfully",
                },
                status=status.HTTP_200_OK,
            )
        else:
            user.is_staff = False
            user.save(update_fields=["is_staff"])
            return Response(
                {
                    "message": "User admin rights revoked successfully",
                },
                status=status.HTTP_200_OK,
            )


class AdminTeacherListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return _forbidden_response()

        queryset = TeacherProfile.objects.select_related("user").all()
        serializer = AdminTeacherProfileSerializer(queryset, many=True, context={"request": request})

        return Response(
            {
                "message": "Teacher list retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )


class AdminStudentListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return _forbidden_response()

        queryset = StudentProfile.objects.select_related("user").all()
        serializer = AdminStudentProfileSerializer(queryset, many=True, context={"request": request})

        return Response(
            {
                "message": "Student list retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )


class AdminDeviceSessionListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return _forbidden_response()

        queryset = StudentDeviceSession.objects.select_related("user").all()

        session_id = request.query_params.get("id") or request.query_params.get("session_id")
        if session_id and str(session_id).isdigit():
            queryset = queryset.filter(id=int(session_id))

        user_id = request.query_params.get("user_id")
        if user_id and str(user_id).isdigit():
            queryset = queryset.filter(user_id=int(user_id))

        search = request.query_params.get("search")
        if search:
            search = search.strip()
            search_q = (
                Q(user__email__icontains=search)
                | Q(user__student_profile__full_name__icontains=search)
                | Q(user__teacher_profile__full_name__icontains=search)
                | Q(jti__icontains=search)
                | Q(ip_address__icontains=search)
            )
            if search.isdigit():
                s_id = int(search)
                search_q |= Q(id=s_id) | Q(user_id=s_id)
            queryset = queryset.filter(search_q)

        items, total, page, limit = _paginate(request, queryset)
        serializer = AdminDeviceSessionSerializer(items, many=True)

        return Response(
            {
                "message": "Device session list retrieved successfully",
                "data": serializer.data,
                "pagination": {
                    "total": total,
                    "page": page,
                    "limit": limit,
                    "pages": (total + limit - 1) // limit if limit else 1,
                },
            },
            status=status.HTTP_200_OK,
        )


class AdminOTPListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return _forbidden_response()

        queryset = OTP.objects.select_related("user").all()

        otp_id = request.query_params.get("id") or request.query_params.get("otp_id")
        if otp_id and str(otp_id).isdigit():
            queryset = queryset.filter(id=int(otp_id))

        user_id = request.query_params.get("user_id")
        if user_id and str(user_id).isdigit():
            queryset = queryset.filter(user_id=int(user_id))

        search = request.query_params.get("search")
        if search:
            search = search.strip()
            search_q = (
                Q(user__email__icontains=search)
                | Q(user__student_profile__full_name__icontains=search)
                | Q(user__teacher_profile__full_name__icontains=search)
                | Q(code__icontains=search)
            )
            if search.isdigit():
                s_id = int(search)
                search_q |= Q(id=s_id) | Q(user_id=s_id)
            queryset = queryset.filter(search_q)

        channel = request.query_params.get("channel")
        if channel:
            queryset = queryset.filter(channel=channel)

        is_used = request.query_params.get("is_used")
        if is_used is not None:
            is_used_value = is_used.lower() == "true"
            queryset = queryset.filter(is_used=is_used_value)

        queryset = queryset.order_by("-created_at")

        items, total, page, limit = _paginate(request, queryset)
        serializer = AdminOTPSerializer(items, many=True)

        return Response(
            {
                "message": "OTP list retrieved successfully",
                "data": serializer.data,
                "pagination": {
                    "total": total,
                    "page": page,
                    "limit": limit,
                    "pages": (total + limit - 1) // limit if limit else 1,
                },
            },
            status=status.HTTP_200_OK,
        )


class AdminPaymentSubmissionListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return _forbidden_response()

        queryset = PaymentSubmission.objects.select_related(
            "user", "course", "reviewed_by"
        ).all()

        status_filter = request.query_params.get("status")
        if status_filter:
            queryset = queryset.filter(status=status_filter)

        user_id = request.query_params.get("user_id")
        if user_id:
            queryset = queryset.filter(user_id=user_id)

        course_id = request.query_params.get("course_id")
        if course_id:
            queryset = queryset.filter(course_id=course_id)

        queryset = queryset.order_by("-submitted_at")

        items, total, page, limit = _paginate(request, queryset)
        serializer = AdminPaymentSubmissionSerializer(items, many=True)

        return Response(
            {
                "message": "Payment submission list retrieved successfully",
                "data": serializer.data,
                "pagination": {
                    "total": total,
                    "page": page,
                    "limit": limit,
                    "pages": (total + limit - 1) // limit if limit else 1,
                },
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request, pk):
        if not request.user.is_staff:
            return _forbidden_response()

        submission = get_object_or_404(PaymentSubmission, pk=pk)

        new_status = request.data.get("status")
        print(f"[DEBUG] Approval patch for submission {pk}, received status: {new_status!r}, user: {request.user}")
        if new_status not in (
            PaymentSubmissionStatus.PENDING,
            PaymentSubmissionStatus.APPROVED,
            PaymentSubmissionStatus.REJECTED,
        ):
            return Response(
                {"message": "Valid status (pending/approved/rejected) is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        rejection_reason = request.data.get("rejection_reason", "")
        if new_status == PaymentSubmissionStatus.REJECTED and not rejection_reason:
            return Response(
                {"message": "Rejection reason is required when rejecting."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if new_status == PaymentSubmissionStatus.PENDING:
            submission.status = PaymentSubmissionStatus.PENDING
            submission.reviewed_by = None
            submission.reviewed_at = None
            submission.rejection_reason = ""
        else:
            submission.status = new_status
            submission.reviewed_by = request.user
            submission.reviewed_at = timezone.now()
            if new_status == PaymentSubmissionStatus.REJECTED:
                submission.rejection_reason = rejection_reason
            else:
                submission.rejection_reason = ""

        submission.save(
            update_fields=[
                "status",
                "reviewed_by",
                "reviewed_at",
                "rejection_reason",
            ]
        )

        if new_status == PaymentSubmissionStatus.APPROVED:
            print(f"[DEBUG] Creating/updating enrollment for user {submission.user_id}, course {submission.course_id}")
            CourseEnrollment.objects.update_or_create(
                user=submission.user,
                course=submission.course,
                defaults={
                    "status": EnrollmentStatus.ACTIVE,
                    "granted_by": request.user,
                },
            )
            print(f"[DEBUG] Enrollment created/updated successfully")
        elif new_status == PaymentSubmissionStatus.REJECTED:
            CourseEnrollment.objects.filter(
                user=submission.user,
                course=submission.course,
                status=EnrollmentStatus.PENDING,
            ).update(status=EnrollmentStatus.REVOKED)
        elif new_status == PaymentSubmissionStatus.PENDING:
            CourseEnrollment.objects.filter(
                user=submission.user,
                course=submission.course,
                status=EnrollmentStatus.REVOKED,
            ).update(status=EnrollmentStatus.PENDING)

        serializer = AdminPaymentSubmissionSerializer(submission)

        return Response(
            {
                "message": f"Payment submission {new_status} successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )


class AdminEnrollmentListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return _forbidden_response()

        queryset = CourseEnrollment.objects.select_related(
            "user", "course", "granted_by"
        ).all()

        status_filter = request.query_params.get("status")
        if status_filter:
            queryset = queryset.filter(status=status_filter)

        user_id = request.query_params.get("user_id")
        if user_id:
            queryset = queryset.filter(user_id=user_id)

        course_id = request.query_params.get("course_id")
        if course_id:
            queryset = queryset.filter(course_id=course_id)

        items, total, page, limit = _paginate(request, queryset)
        serializer = AdminEnrollmentSerializer(items, many=True)

        return Response(
            {
                "message": "Enrollment list retrieved successfully",
                "data": serializer.data,
                "pagination": {
                    "total": total,
                    "page": page,
                    "limit": limit,
                    "pages": (total + limit - 1) // limit if limit else 1,
                },
            },
            status=status.HTTP_200_OK,
        )


class AdminEnrollmentDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        if not request.user.is_staff:
            return _forbidden_response()

        try:
            enrollment = CourseEnrollment.objects.get(pk=pk)
            enrollment.delete()
            return Response({"message": "Enrollment deleted successfully"}, status=status.HTTP_200_OK)
        except CourseEnrollment.DoesNotExist:
            return Response({"error": "Enrollment not found"}, status=status.HTTP_404_NOT_FOUND)

    def patch(self, request, pk):
        if not request.user.is_staff:
            return _forbidden_response()
            
        try:
            enrollment = CourseEnrollment.objects.get(pk=pk)
            new_status = request.data.get("status")
            if new_status:
                enrollment.status = new_status
                enrollment.save()
            return Response({"message": "Enrollment updated successfully"}, status=status.HTTP_200_OK)
        except CourseEnrollment.DoesNotExist:
            return Response({"error": "Enrollment not found"}, status=status.HTTP_404_NOT_FOUND)


class AdminCertificateListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return _forbidden_response()

        queryset = CourseCertificate.objects.select_related("user", "course").all()

        user_id = request.query_params.get("user_id")
        if user_id:
            queryset = queryset.filter(user_id=user_id)

        course_id = request.query_params.get("course_id")
        if course_id:
            queryset = queryset.filter(course_id=course_id)

        items, total, page, limit = _paginate(request, queryset)
        serializer = AdminCertificateSerializer(items, many=True)

        return Response(
            {
                "message": "Certificate list retrieved successfully",
                "data": serializer.data,
                "pagination": {
                    "total": total,
                    "page": page,
                    "limit": limit,
                    "pages": (total + limit - 1) // limit if limit else 1,
                },
            },
            status=status.HTTP_200_OK,
        )


class AdminPaymentInstructionListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            return _forbidden_response()

        queryset = PaymentInstruction.objects.all().order_by(
            "payment_method_name", "-created_at"
        )
        serializer = AdminPaymentInstructionSerializer(queryset, many=True, context={"request": request})

        return Response(
            {
                "message": "Payment instruction list retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        if not request.user.is_staff:
            return _forbidden_response()

        payment_method_name = request.data.get("payment_method_name")
        details = request.data.get("details", "")
        image = request.FILES.get("image") if hasattr(request, "FILES") else None

        if not payment_method_name:
            return Response(
                {"message": "payment_method_name is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        instruction = PaymentInstruction.objects.create(
            payment_method_name=payment_method_name,
            instruction=details,
        )
        if image:
            instruction.image = image
            instruction.save(update_fields=["image"])

        serializer = AdminPaymentInstructionSerializer(instruction, context={"request": request})

        return Response(
            {
                "message": "Payment instruction created successfully",
                "data": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )


class AdminPaymentInstructionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        if not request.user.is_staff:
            return _forbidden_response()

        instruction = get_object_or_404(PaymentInstruction, pk=pk)

        payment_method_name = request.data.get("payment_method_name")
        if payment_method_name is not None:
            instruction.payment_method_name = payment_method_name

        details = request.data.get("details")
        if details is not None:
            instruction.instruction = details

        image = request.FILES.get("image") if hasattr(request, "FILES") else None
        if image:
            instruction.image = image

        instruction.save()

        serializer = AdminPaymentInstructionSerializer(instruction, context={"request": request})

        return Response(
            {
                "message": "Payment instruction updated successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request, pk):
        if not request.user.is_staff:
            return _forbidden_response()

        instruction = get_object_or_404(PaymentInstruction, pk=pk)
        instruction.delete()

        return Response(
            {
                "message": "Payment instruction deleted successfully",
            },
            status=status.HTTP_200_OK,
        )


class AdminTeacherCategoryUpdateView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        if not request.user.is_staff:
            return _forbidden_response()

        teacher = get_object_or_404(TeacherProfile, pk=pk)

        category_ids = request.data.get("category_ids", [])
        if not isinstance(category_ids, list):
            return Response(
                {"message": "category_ids must be a list."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        categories = Category.objects.filter(pk__in=category_ids)
        if categories.count() != len(category_ids):
            return Response(
                {"message": "One or more invalid category IDs."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        teacher.assigned_categories.set(categories)

        serializer = AdminTeacherProfileSerializer(teacher, context={"request": request})

        return Response(
            {
                "message": "Categories updated successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )


def _is_teacher_or_staff(user):
    if not user or not user.is_authenticated:
        return False
    return user.is_staff or getattr(user, "role", "") in ("teacher", "admin") or hasattr(user, "teacher_profile")


class AdminBundleListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_teacher_or_staff(request.user):
            return _forbidden_response()

        bundles = Bundle.objects.all().prefetch_related("courses")
        serializer = AdminBundleSerializer(bundles, many=True, context={"request": request})
        return Response(
            {
                "message": "Bundles retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        if not _is_teacher_or_staff(request.user):
            return _forbidden_response()

        serializer = AdminBundleSerializer(data=request.data, context={"request": request})
        if serializer.is_valid():
            serializer.save()
            return Response(
                {
                    "message": "Bundle created successfully",
                    "data": serializer.data,
                },
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class AdminBundleDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not _is_teacher_or_staff(request.user):
            return _forbidden_response()

        bundle = get_object_or_404(Bundle.objects.prefetch_related("courses"), pk=pk)
        serializer = AdminBundleSerializer(bundle, context={"request": request})
        return Response(
            {
                "message": "Bundle details retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request, pk):
        if not _is_teacher_or_staff(request.user):
            return _forbidden_response()

        bundle = get_object_or_404(Bundle, pk=pk)
        serializer = AdminBundleSerializer(bundle, data=request.data, partial=True, context={"request": request})
        if serializer.is_valid():
            serializer.save()
            return Response(
                {
                    "message": "Bundle updated successfully",
                    "data": serializer.data,
                },
                status=status.HTTP_200_OK,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def put(self, request, pk):
        return self.patch(request, pk)

    def delete(self, request, pk):
        if not _is_teacher_or_staff(request.user):
            return _forbidden_response()

        bundle = get_object_or_404(Bundle, pk=pk)
        bundle.delete()
        return Response(
            {
                "message": "Bundle deleted successfully",
            },
            status=status.HTTP_200_OK,
        )



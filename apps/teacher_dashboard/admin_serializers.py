from rest_framework import serializers

from apps.authentication.models import OTP, User
from apps.student_dashboard.models import StudentDeviceSession, StudentProfile
from apps.teacher_dashboard.models import TeacherProfile
from apps.courses.models import Category, Course, CourseCertificate, Bundle, BundleCourse
from apps.payments.models import CourseEnrollment, PaymentInstruction, PaymentSubmission


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "full_name",
            "phone_number",
            "role",
            "is_active",
            "is_staff",
            "is_verified",
            "date_joined",
        )
        read_only_fields = fields


class UserNestedSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    email = serializers.EmailField()
    full_name = serializers.CharField()


class CourseNestedSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class AdminTeacherProfileSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    profile_picture = serializers.SerializerMethodField()
    assigned_categories = serializers.PrimaryKeyRelatedField(many=True, read_only=True)

    class Meta:
        model = TeacherProfile
        fields = (
            "id",
            "user",
            "profile_picture",
            "full_name",
            "phone_number",
            "address",
            "bio",
            "teacher_institution",
            "teacher_subject",
            "teacher_experience_years",
            "assigned_categories",
            "created_at",
        )
        read_only_fields = fields

    def get_profile_picture(self, obj):
        request = self.context.get("request")
        picture = getattr(obj, "profile_picture", None)
        if picture:
            return request.build_absolute_uri(picture.url) if request else picture.url
        return None


class AdminStudentProfileSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    profile_picture = serializers.SerializerMethodField()

    class Meta:
        model = StudentProfile
        fields = (
            "id",
            "user",
            "profile_picture",
            "full_name",
            "phone_number",
            "student_institution",
            "student_level",
            "student_group",
            "created_at",
        )
        read_only_fields = fields

    def get_profile_picture(self, obj):
        request = self.context.get("request")
        picture = getattr(obj, "profile_picture", None)
        if picture:
            return request.build_absolute_uri(picture.url) if request else picture.url
        return None


class AdminDeviceSessionUserSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    email = serializers.EmailField()
    full_name = serializers.CharField()


class AdminDeviceSessionSerializer(serializers.ModelSerializer):
    user = AdminDeviceSessionUserSerializer(read_only=True)

    class Meta:
        model = StudentDeviceSession
        fields = (
            "id",
            "user",
            "jti",
            "user_agent",
            "ip_address",
            "created_at",
            "last_seen",
            "expires_at",
        )
        read_only_fields = fields


class AdminOTPSerializer(serializers.ModelSerializer):
    user = UserNestedSerializer(read_only=True)

    class Meta:
        model = OTP
        fields = (
            "id",
            "user",
            "code",
            "channel",
            "is_used",
            "created_at",
            "expires_at",
        )
        read_only_fields = fields


class AdminPaymentSubmissionCourseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class AdminPaymentSubmissionReviewerSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    email = serializers.EmailField()


class AdminPaymentSubmissionSerializer(serializers.ModelSerializer):
    user = UserNestedSerializer(read_only=True)
    course = AdminPaymentSubmissionCourseSerializer(read_only=True)
    reviewed_by = AdminPaymentSubmissionReviewerSerializer(read_only=True)

    class Meta:
        model = PaymentSubmission
        fields = (
            "id",
            "user",
            "course",
            "payment_method",
            "transaction_id",
            "bkash_phone_number",
            "note",
            "status",
            "reviewed_by",
            "reviewed_at",
            "rejection_reason",
            "submitted_at",
            "updated_at",
        )
        read_only_fields = fields


class AdminEnrollmentCourseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    slug = serializers.CharField()


class AdminEnrollmentGrantedBySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    email = serializers.EmailField()


class AdminEnrollmentSerializer(serializers.ModelSerializer):
    user = UserNestedSerializer(read_only=True)
    course = AdminEnrollmentCourseSerializer(read_only=True)
    granted_by = AdminEnrollmentGrantedBySerializer(read_only=True)

    class Meta:
        model = CourseEnrollment
        fields = (
            "id",
            "user",
            "course",
            "status",
            "granted_by",
            "granted_at",
            "updated_at",
        )
        read_only_fields = fields


class AdminCertificateSerializer(serializers.ModelSerializer):
    user = UserNestedSerializer(read_only=True)
    course = CourseNestedSerializer(read_only=True)

    class Meta:
        model = CourseCertificate
        fields = (
            "id",
            "user",
            "course",
            "certificate_code",
            "issued_at",
        )
        read_only_fields = fields


class AdminPaymentInstructionSerializer(serializers.ModelSerializer):
    details = serializers.SerializerMethodField()
    image = serializers.SerializerMethodField()

    class Meta:
        model = PaymentInstruction
        fields = (
            "id",
            "payment_method_name",
            "details",
            "image",
            "created_at",
        )
        read_only_fields = fields

    def get_details(self, obj):
        return getattr(obj, "instruction", "")

    def get_image(self, obj):
        request = self.context.get("request")
        picture = getattr(obj, "image", None)
        if picture:
            return request.build_absolute_uri(picture.url) if request else picture.url
        return None


class CourseSimpleSerializer(serializers.ModelSerializer):
    cover_image = serializers.SerializerMethodField()

    class Meta:
        model = Course
        fields = ("id", "name", "slug", "price", "cover_image")

    def get_cover_image(self, obj):
        request = self.context.get("request")
        picture = getattr(obj, "cover_image", None)
        if picture:
            return request.build_absolute_uri(picture.url) if request else picture.url
        return None


class AdminBundleSerializer(serializers.ModelSerializer):
    courses = CourseSimpleSerializer(many=True, read_only=True)
    course_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
        help_text="IDs of courses to include in the bundle"
    )
    cover_image = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model = Bundle
        fields = (
            "id",
            "name",
            "slug",
            "description",
            "cover_image",
            "price",
            "original_price",
            "is_published",
            "courses",
            "course_ids",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "slug", "created_at", "updated_at")

    def create(self, validated_data):
        course_ids = validated_data.pop("course_ids", [])
        bundle = Bundle.objects.create(**validated_data)

        if course_ids:
            bundle_courses = [
                BundleCourse(bundle=bundle, course_id=c_id, order=idx)
                for idx, c_id in enumerate(course_ids, start=1)
            ]
            BundleCourse.objects.bulk_create(bundle_courses)

        return bundle

    def update(self, instance, validated_data):
        course_ids = validated_data.pop("course_ids", None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if course_ids is not None:
            instance.bundle_courses.all().delete()
            bundle_courses = [
                BundleCourse(bundle=instance, course_id=c_id, order=idx)
                for idx, c_id in enumerate(course_ids, start=1)
            ]
            BundleCourse.objects.bulk_create(bundle_courses)

        return instance


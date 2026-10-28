from collections import defaultdict

from django.db import transaction
from django.db.models import Q, Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.models import User, OTP, UserRole
from apps.student_dashboard.models import StudentDeviceSession, StudentProfile
from apps.teacher_dashboard.models import TeacherProfile, TeacherAccess
from apps.courses.models import Course, Bundle
from apps.payments.models import (
    CourseEnrollment,
    PaymentSubmission,
    EnrollmentStatus,
    PaymentSubmissionStatus,
)
from django.core.cache import cache
from apps.access_management.models import (
    AdminActivityLog,
    SystemPermission,
    UserSystemPermission,
    RoleSystemPermission,
)
from apps.access_management.default_permissions import (
    DEFAULT_PERMISSIONS,
    FIGMA_RESOURCE_MATRIX,
    ROLE_DEFAULT_PERMISSIONS,
    get_role_permission_matrix,
    get_role_permissions_by_resource,
    get_effective_role_permissions,
)
from apps.access_management.permissions import (
    HasCustomPermission,
    IsAdmin,
    IsSuperAdmin,
    clear_user_permission_cache,
    has_custom_permission,
    is_super_admin,
)
from apps.access_management.utils import log_admin_activity
from apps.access_management.navigation import build_user_navigation
from apps.access_management.serializers import (
    AdminActivityLogSerializer,
    AdminCreateManualEnrollmentSerializer,
    AdminDeviceSessionSerializer,
    AdminManualEnrollmentSerializer,
    AdminOTPLogSerializer,
    AdminPaymentReviewActionSerializer,
    AdminPaymentSubmissionSerializer,
    AdminUserManagementSerializer,
    SystemPermissionSerializer,
    UserPermissionMatrixResponseSerializer,
    UserPermissionMatrixSaveSerializer,
    UserSummarySerializer,
)
from apps.authentication.utils.common import api_error, api_response
from apps.access_management.common import (
    _build_page_link,
    _paginate,
    get_user_management_stats,
    ROLES_STATS_CONFIG,
)


# ==============================================================================
# 1. PERMISSION MATRIX VIEWS (Figma: Roles & Permissions)
# ==============================================================================

class SystemPermissionListView(APIView):
    """List all registered system permissions."""
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request):
        permissions = SystemPermission.objects.filter(is_active=True).order_by("module", "codename")
        serializer = SystemPermissionSerializer(permissions, many=True)
        return api_response(
            message="System permissions retrieved successfully",
            status_code=status.HTTP_200_OK,
            total_permissions=permissions.count(),
            permissions=serializer.data,
        )


class RoleDefaultPermissionsView(APIView):
    """
    GET: List default preset permissions for each role or retrieve a single role.
    POST: Save modified default permissions for a role (Figma: Modify Default Permission [Save Permission]).
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request, role_name=None):
        target_role = (role_name or request.query_params.get("role") or "").strip().lower()

        if target_role:
            if target_role not in ROLE_DEFAULT_PERMISSIONS:
                return Response(
                    {"message": f"Role '{target_role}' not found. Available roles: {list(ROLE_DEFAULT_PERMISSIONS.keys())}"},
                    status=status.HTTP_404_NOT_FOUND,
                )
            role_data = ROLE_DEFAULT_PERMISSIONS[target_role]
            effective_perms = get_effective_role_permissions(target_role)
            is_super = "*" in effective_perms
            total_count = len(DEFAULT_PERMISSIONS) if is_super else len(effective_perms)
            matrix = get_role_permission_matrix(target_role)

            data = {
                "role": target_role,
                "name": role_data["name"],
                "description": role_data["description"],
                "is_super_admin": is_super,
                "total_assigned": total_count,
                "matrix": matrix,
            }
            return api_response(
                message="Role default permissions retrieved successfully",
                status_code=status.HTTP_200_OK,
                data=data,
            )

        data = {}
        for r_key, r_val in ROLE_DEFAULT_PERMISSIONS.items():
            effective_perms = get_effective_role_permissions(r_key)
            is_super = "*" in effective_perms
            total_count = len(DEFAULT_PERMISSIONS) if is_super else len(effective_perms)
            data[r_key] = {
                "name": r_val["name"],
                "description": r_val["description"],
                "total_assigned": total_count,
            }

        return api_response(
            message="Role default permissions retrieved successfully",
            status_code=status.HTTP_200_OK,
            data={"roles": data},
        )

    def post(self, request, role_name=None):
        # Superadmin or Admin with permission.edit
        if not (is_super_admin(request.user) or has_custom_permission(request.user, "permission.edit")):
            return api_error(
                message="Super Admin access or 'permission.edit' required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        target_role = (role_name or request.data.get("role") or request.query_params.get("role") or "").strip().lower()
        if not target_role or target_role not in ROLE_DEFAULT_PERMISSIONS:
            return api_error(
                message=f"Valid role required. Available: {list(ROLE_DEFAULT_PERMISSIONS.keys())}",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        if target_role == "super_admin":
            return api_error(
                message="Super Admin role permissions are absolute and cannot be modified.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        serializer = UserPermissionMatrixSaveSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(
                message="Invalid data provided.",
                status_code=status.HTTP_400_BAD_REQUEST,
                errors=serializer.errors,
            )

        target_codenames = set()
        if "permission_codenames" in serializer.validated_data and serializer.validated_data["permission_codenames"] is not None:
            target_codenames.update(c.strip().lower() for c in serializer.validated_data["permission_codenames"] if c)

        if "matrix" in serializer.validated_data and serializer.validated_data["matrix"]:
            for row in serializer.validated_data["matrix"]:
                r_slug = row.get("resource_slug", "").strip().lower()
                if not r_slug:
                    continue
                if row.get("view"):
                    target_codenames.add(f"{r_slug}.view")
                if row.get("edit"):
                    target_codenames.add(f"{r_slug}.edit")
                if row.get("delete"):
                    target_codenames.add(f"{r_slug}.delete")
                if row.get("publish"):
                    target_codenames.add(f"{r_slug}.publish")

        valid_perms = {
            p.codename: p
            for p in SystemPermission.objects.filter(codename__in=target_codenames, is_active=True)
        }

        with transaction.atomic():
            RoleSystemPermission.objects.filter(role=target_role).delete()
            new_objs = [
                RoleSystemPermission(
                    role=target_role,
                    permission=perm,
                    updated_by=request.user,
                )
                for perm in valid_perms.values()
            ]
            RoleSystemPermission.objects.bulk_create(new_objs, ignore_conflicts=True)
            cache.delete(f"system_perms:role:{target_role}")

            log_admin_activity(
                request=request,
                action="role_permission.updated",
                resource="Roles & Permissions",
                description=f"Updated default permissions for role '{target_role}' ({len(new_objs)} granted).",
                details={
                    "role": target_role,
                    "granted_codenames": sorted(list(valid_perms.keys())),
                },
            )

        role_data = ROLE_DEFAULT_PERMISSIONS[target_role]
        effective_perms = set(valid_perms.keys())
        matrix = get_role_permission_matrix(target_role, granted_override=effective_perms)
        data = {
            "role": target_role,
            "name": role_data["name"],
            "description": role_data["description"],
            "is_super_admin": False,
            "total_assigned": len(effective_perms),
            "matrix": matrix,
        }
        return api_response(
            message=f"Default permissions for role '{target_role}' updated successfully",
            status_code=status.HTTP_200_OK,
            data=data,
        )


class UserPermissionMatrixView(APIView):
    """
    GET: Retrieve user's permission matrix matching Figma table.
    POST/PUT: Update user's permissions via matrix checkboxes or flat codenames.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):
        # Admin with permission.view or Superadmin
        if not (is_super_admin(request.user) or has_custom_permission(request.user, "permission.view")):
            return Response({"message": "Permission denied. 'permission.view' required."}, status=status.HTTP_403_FORBIDDEN)

        target_user = get_object_or_404(User, pk=user_id)
        is_super = bool(target_user.is_superuser or target_user.role == "super_admin")

        assigned_codenames = set(
            UserSystemPermission.objects.filter(
                user=target_user,
                permission__is_active=True,
            ).values_list("permission__codename", flat=True)
        )

        matrix = get_role_permission_matrix(
            role_name=target_user.role,
            granted_override=None if is_super else assigned_codenames,
        )
        total_assigned = len(DEFAULT_PERMISSIONS) if is_super else len(assigned_codenames)

        data = {
            "user": UserSummarySerializer(target_user, context={"request": request}).data,
            "role": target_user.role,
            "is_super_admin": is_super,
            "total_assigned": total_assigned,
            "matrix": matrix,
        }
        return api_response(
            message="User permission matrix retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=data,
        )

    def post(self, request, user_id):
        # Superadmin or Admin with permission.edit
        if not (is_super_admin(request.user) or has_custom_permission(request.user, "permission.edit")):
            return api_error(
                message="Super Admin access or 'permission.edit' required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        target_user = get_object_or_404(User, pk=user_id)
        serializer = UserPermissionMatrixSaveSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(
                message="Invalid data provided.",
                status_code=status.HTTP_400_BAD_REQUEST,
                errors=serializer.errors,
            )

        # Collect target codenames either from flat codenames or matrix checkboxes
        target_codenames = set()
        if "permission_codenames" in serializer.validated_data and serializer.validated_data["permission_codenames"] is not None:
            target_codenames.update(c.strip().lower() for c in serializer.validated_data["permission_codenames"] if c)

        if "matrix" in serializer.validated_data and serializer.validated_data["matrix"]:
            for row in serializer.validated_data["matrix"]:
                r_slug = row.get("resource_slug", "").strip().lower()
                if not r_slug:
                    continue
                if row.get("view"):
                    target_codenames.add(f"{r_slug}.view")
                if row.get("edit"):
                    target_codenames.add(f"{r_slug}.edit")
                if row.get("delete"):
                    target_codenames.add(f"{r_slug}.delete")
                if row.get("publish"):
                    target_codenames.add(f"{r_slug}.publish")

        # Resolve valid SystemPermission objects
        valid_perms = {
            p.codename: p
            for p in SystemPermission.objects.filter(codename__in=target_codenames, is_active=True)
        }

        with transaction.atomic():
            UserSystemPermission.objects.filter(user=target_user).delete()
            new_objs = [
                UserSystemPermission(
                    user=target_user,
                    permission=perm,
                    granted_by=request.user,
                )
                for perm in valid_perms.values()
            ]
            UserSystemPermission.objects.bulk_create(new_objs, ignore_conflicts=True)
            clear_user_permission_cache(target_user.pk)

            # Audit Activity Log
            log_admin_activity(
                request=request,
                action="permission.matrix_updated",
                resource="Roles & Permissions",
                description=f"Updated permissions matrix for user '{target_user.get_full_name() or target_user.email}' ({len(new_objs)} granted).",
                details={
                    "target_user_id": target_user.pk,
                    "target_email": target_user.email,
                    "granted_codenames": sorted(list(valid_perms.keys())),
                },
            )

        return self.get(request, user_id)


# ==============================================================================
# 2. ACTIVITY LOG VIEW (Figma: Access Management -> Activity log)
# ==============================================================================

class AdminActivityLogListView(APIView):
    """List administrative audit logs with filters."""
    permission_classes = [IsAuthenticated, HasCustomPermission("activity_log.view")]

    def get(self, request):
        logs = AdminActivityLog.objects.select_related("actor").order_by("-created_at")

        resource = request.query_params.get("resource")
        if resource:
            logs = logs.filter(resource__icontains=resource)

        action = request.query_params.get("action")
        if action:
            logs = logs.filter(action__icontains=action)

        actor_id = request.query_params.get("actor_id")
        if actor_id:
            logs = logs.filter(actor_id=actor_id)

        search = request.query_params.get("search")
        if search:
            logs = logs.filter(
                Q(description__icontains=search)
                | Q(action__icontains=search)
                | Q(resource__icontains=search)
                | Q(actor__email__icontains=search)
                | Q(actor__full_name__icontains=search)
            )

        items, pagination = _paginate(request, logs, default_limit=15)
        serializer = AdminActivityLogSerializer(items, many=True)

        return api_response(
            message="Activity logs retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=serializer.data,
            pagination=pagination,
        )


# ==============================================================================
# 3. USER MANAGEMENT VIEWS (Figma: User Management & Add Users Modal)
# ==============================================================================

class AdminUserStatsView(APIView):
    """
    GET /api/administrator/users/stats/
    Returns 6 overview metric cards for User Management dashboard:
    Total User, Student, Teacher, Manager, Admin, Super Admin.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request):
        status_filter = request.query_params.get("status")
        stats_data = get_user_management_stats(status_filter=status_filter)
        return api_response(
            message="User management stats retrieved successfully",
            status_code=status.HTTP_200_OK,
            cards=stats_data["cards"],
            stats=stats_data["stats"],
        )


class AdminUserManagementListView(APIView):
    """
    GET: List users with role, status, institution, level, group, and date filters.
    POST: Create user with role-based information (Figma Add Users modal).
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request):
        queryset = (
            User.objects.all()
            .select_related("student_profile", "teacher_profile")
            .prefetch_related("teacher_accesses__teacher__user")
            .order_by("-date_joined")
        )

        role = request.query_params.get("role")
        if role:
            queryset = queryset.filter(role=role.strip())

        is_active = request.query_params.get("status")
        if is_active is not None:
            val = str(is_active).strip().lower()
            if val in ("active", "true", "1"):
                queryset = queryset.filter(is_active=True)
            elif val in ("inactive", "false", "0"):
                queryset = queryset.filter(is_active=False)

        institution = request.query_params.get("institution")
        if institution:
            queryset = queryset.filter(
                Q(student_profile__student_institution__iexact=institution.strip())
                | Q(teacher_profile__teacher_institution__iexact=institution.strip())
            )

        level = request.query_params.get("level") or request.query_params.get("class_level")
        if level:
            queryset = queryset.filter(student_profile__student_level__iexact=level.strip())

        group = request.query_params.get("group") or request.query_params.get("student_group")
        if group:
            queryset = queryset.filter(student_profile__student_group__iexact=group.strip())

        # Date filtering (single date: date/selected_date, or range: start_date & end_date)
        date_param = (
            request.query_params.get("date")
            or request.query_params.get("selected_date")
            or request.query_params.get("select_date")
        )
        start_date = request.query_params.get("start_date")
        end_date = request.query_params.get("end_date")

        if date_param:
            try:
                date_clean = date_param.strip().split("T")[0]
                parsed = parse_date(date_clean)
                if parsed:
                    queryset = queryset.filter(date_joined__date=parsed)
            except Exception:
                pass
        else:
            if start_date:
                try:
                    parsed_start = parse_date(start_date.strip().split("T")[0])
                    if parsed_start:
                        queryset = queryset.filter(date_joined__date__gte=parsed_start)
                except Exception:
                    pass
            if end_date:
                try:
                    parsed_end = parse_date(end_date.strip().split("T")[0])
                    if parsed_end:
                        queryset = queryset.filter(date_joined__date__lte=parsed_end)
                except Exception:
                    pass

        search = request.query_params.get("search")
        if search:
            search = search.strip()
            queryset = queryset.filter(
                Q(email__icontains=search)
                | Q(phone_number__icontains=search)
                | Q(student_profile__full_name__icontains=search)
                | Q(teacher_profile__full_name__icontains=search)
            )

        items, pagination = _paginate(request, queryset, default_limit=15)
        data = UserSummarySerializer(items, many=True, context={"request": request}).data

        extra_kwargs = {}
        if request.query_params.get("include_stats") == "true":
            stats_data = get_user_management_stats(status_filter=is_active)
            extra_kwargs["cards"] = stats_data["cards"]
            extra_kwargs["stats"] = stats_data["stats"]

        return api_response(
            message="User list retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=data,
            pagination=pagination,
            **extra_kwargs,
        )

    def post(self, request):
        if not has_custom_permission(request.user, "user.edit"):
            return api_error("Permission denied. 'user.edit' required.")

        serializer = AdminUserManagementSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(serializer.errors)

        validated = serializer.validated_data
        email = validated.get("email")
        phone = validated.get("phone_number")
        password = validated.get("password")

        if not email and not phone:
            return api_error("Either email or phone number is required.")
        if not password:
            return api_error("Password is required.")

        if email and User.objects.filter(email=email.lower()).exists():
            return api_error("Email is already registered.")
        if phone and User.objects.filter(phone_number=phone).exists():
            return api_error("Phone number is already registered.")

        role = validated.get("role", "student")
        admin_access = validated.get("admin_access", False)

        is_verified = validated.get("is_verified", True)
        if validated.get("email_verified") is not None or validated.get("phone_verified") is not None:
            is_verified = bool(validated.get("email_verified") or validated.get("phone_verified"))
        elif validated.get("account_verified") is not None:
            is_verified = bool(validated.get("account_verified"))

        profile_pic = request.FILES.get("profile_picture") or validated.get("profile_picture")

        with transaction.atomic():
            user = User.objects.create_user(
                email=email,
                phone_number=phone,
                password=password,
                full_name=validated.get("full_name", ""),
                role=role,
                is_active=validated.get("is_active", True),
                is_staff=admin_access or (role in ["admin", "super_admin"]),
                is_verified=is_verified,
            )

            # Create associated profile
            if role == "teacher":
                raw_subjects = validated.get("teaching_subject", "")
                if isinstance(raw_subjects, str):
                    subjects_list = [s.strip() for s in raw_subjects.split(",") if s.strip()]
                elif isinstance(raw_subjects, list):
                    subjects_list = raw_subjects
                else:
                    subjects_list = []

                tp_defaults = {
                    "full_name": validated.get("full_name") or user.full_name or "",
                    "phone_number": user.phone_number,
                    "teacher_institution": validated.get("institution_name", ""),
                    "teacher_qualification": validated.get("education", ""),
                    "teacher_experience_years": validated.get("experience_years"),
                    "teacher_subject": subjects_list,
                    "bio": validated.get("bio", ""),
                    "quote": validated.get("quote", ""),
                }
                if profile_pic:
                    tp_defaults["profile_picture"] = profile_pic

                TeacherProfile.objects.update_or_create(
                    user=user,
                    defaults=tp_defaults,
                )
            elif role == "student":
                sp_defaults = {
                    "full_name": validated.get("full_name") or user.full_name or "",
                    "student_institution": validated.get("institution_name", ""),
                    "student_level": validated.get("class_level", ""),
                    "student_group": validated.get("group", ""),
                }
                if profile_pic:
                    sp_defaults["profile_picture"] = profile_pic

                StudentProfile.objects.update_or_create(
                    user=user,
                    defaults=sp_defaults,
                )
            elif role == "manager":
                assigned_teacher_id = validated.get("assigned_teacher_id")
                if assigned_teacher_id:
                    teacher = (
                        TeacherProfile.objects.filter(pk=assigned_teacher_id).first()
                        or TeacherProfile.objects.filter(user_id=assigned_teacher_id).first()
                    )
                    if teacher:
                        TeacherAccess.objects.filter(grantee=user).delete()
                        TeacherAccess.objects.create(
                            grantee=user,
                            teacher=teacher,
                            granted_by=request.user,
                        )

            log_admin_activity(
                request=request,
                action="user.created",
                resource="User Management",
                description=f"Created new user '{user.get_full_name() or user.email}' with role '{role}'.",
                details={"user_id": user.pk, "role": role, "email": user.email},
            )

        fresh_user = (
            User.objects.filter(pk=user.pk)
            .select_related("student_profile", "teacher_profile")
            .prefetch_related("teacher_accesses__teacher__user")
            .first()
            or user
        )
        return Response({
            "message": "User created successfully",
            "data": UserSummarySerializer(fresh_user, context={"request": request}).data,
        }, status=status.HTTP_201_CREATED)



class AdminInstitutionListView(APIView):
    """
    GET: List distinct institutions aggregated from StudentProfile and TeacherProfile.
    Supports filtering by search query, role (teacher/student), custom ordering, and pagination.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request):
        role = (request.query_params.get("role") or "").strip().lower()
        search = (request.query_params.get("search") or "").strip().lower()

        institutions_map = {}

        # 1. Fetch Student Institutions
        if role != UserRole.TEACHER:
            student_qs = (
                StudentProfile.objects.exclude(student_institution__isnull=True)
                .exclude(student_institution__exact="")
                .values("student_institution")
                .annotate(count=Count("id"))
            )
            for item in student_qs:
                name = (item["student_institution"] or "").strip()
                if not name:
                    continue
                key = name.lower()
                if key not in institutions_map:
                    institutions_map[key] = {
                        "name": name,
                        "institution": name,
                        "student_count": 0,
                        "teacher_count": 0,
                        "total_users": 0,
                    }
                institutions_map[key]["student_count"] += item["count"]
                institutions_map[key]["total_users"] += item["count"]

        # 2. Fetch Teacher Institutions
        if role != UserRole.STUDENT:
            teacher_qs = (
                TeacherProfile.objects.exclude(teacher_institution__isnull=True)
                .exclude(teacher_institution__exact="")
                .values("teacher_institution")
                .annotate(count=Count("id"))
            )
            for item in teacher_qs:
                name = (item["teacher_institution"] or "").strip()
                if not name:
                    continue
                key = name.lower()
                if key not in institutions_map:
                    institutions_map[key] = {
                        "name": name,
                        "institution": name,
                        "student_count": 0,
                        "teacher_count": 0,
                        "total_users": 0,
                    }
                institutions_map[key]["teacher_count"] += item["count"]
                institutions_map[key]["total_users"] += item["count"]

        # 3. Apply search filter if provided
        if search:
            results = [
                inst for inst in institutions_map.values()
                if search in inst["name"].lower()
            ]
        else:
            results = list(institutions_map.values())

        # 4. Sorting (alphabetical)
        ordering = (request.query_params.get("ordering") or "").strip()
        if ordering == "name":
            results.sort(key=lambda x: x["name"].lower())
        elif ordering == "-name":
            results.sort(key=lambda x: x["name"].lower(), reverse=True)
        else:
            results.sort(key=lambda x: x["name"].lower())

        # Assign index IDs for frontend tables
        for idx, item in enumerate(results, start=1):
            item["id"] = idx

        # Format: if simplified names array requested (e.g. for dropdowns)
        if request.query_params.get("format") == "names" or request.query_params.get("simple") == "true":
            names = [item["name"] for item in results]
            if request.query_params.get("all") == "true" or request.query_params.get("paginate") == "false":
                return api_response(
                    message="Institution list retrieved successfully",
                    status_code=status.HTTP_200_OK,
                    data=names,
                    count=len(names),
                )
            items, pagination = _paginate(request, names, default_limit=15)
            return api_response(
                message="Institution list retrieved successfully",
                status_code=status.HTTP_200_OK,
                data=items,
                pagination=pagination,
            )

        # Pagination / All
        if request.query_params.get("all") == "true" or request.query_params.get("paginate") == "false":
            return api_response(
                message="Institution list retrieved successfully",
                status_code=status.HTTP_200_OK,
                data=results,
                count=len(results),
            )

        items, pagination = _paginate(request, results, default_limit=15)
        return api_response(
            message="Institution list retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=items,
            pagination=pagination,
        )


class AdminLevelListView(APIView):
    """
    GET: List distinct student levels (e.g. Class 9, Class 10, HSC) aggregated from StudentProfile.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request):
        search = (request.query_params.get("search") or "").strip().lower()
        levels_qs = (
            StudentProfile.objects.exclude(student_level__isnull=True)
            .exclude(student_level__exact="")
            .values("student_level")
            .annotate(count=Count("id"))
            .order_by("student_level")
        )

        results = []
        for idx, item in enumerate(levels_qs, start=1):
            name = item["student_level"].strip()
            if search and search not in name.lower():
                continue
            results.append({
                "id": idx,
                "name": name,
                "level": name,
                "student_count": item["count"],
            })

        if request.query_params.get("format") == "names" or request.query_params.get("simple") == "true":
            names = [item["name"] for item in results]
            if request.query_params.get("all") == "true" or request.query_params.get("paginate") == "false":
                return api_response(
                    message="Level list retrieved successfully",
                    status_code=status.HTTP_200_OK,
                    data=names,
                    count=len(names),
                )
            items, pagination = _paginate(request, names, default_limit=15)
            return api_response(
                message="Level list retrieved successfully",
                status_code=status.HTTP_200_OK,
                data=items,
                pagination=pagination,
            )

        if request.query_params.get("all") == "true" or request.query_params.get("paginate") == "false":
            return api_response(
                message="Level list retrieved successfully",
                status_code=status.HTTP_200_OK,
                data=results,
                count=len(results),
            )

        items, pagination = _paginate(request, results, default_limit=15)
        return api_response(
            message="Level list retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=items,
            pagination=pagination,
        )


class AdminGroupListView(APIView):
    """
    GET: List distinct student groups (e.g. Science, Commerce, Arts) aggregated from StudentProfile.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request):
        search = (request.query_params.get("search") or "").strip().lower()
        groups_qs = (
            StudentProfile.objects.exclude(student_group__isnull=True)
            .exclude(student_group__exact="")
            .values("student_group")
            .annotate(count=Count("id"))
            .order_by("student_group")
        )

        results = []
        for idx, item in enumerate(groups_qs, start=1):
            name = item["student_group"].strip()
            if search and search not in name.lower():
                continue
            results.append({
                "id": idx,
                "name": name,
                "group": name,
                "student_count": item["count"],
            })

        if request.query_params.get("format") == "names" or request.query_params.get("simple") == "true":
            names = [item["name"] for item in results]
            if request.query_params.get("all") == "true" or request.query_params.get("paginate") == "false":
                return api_response(
                    message="Group list retrieved successfully",
                    status_code=status.HTTP_200_OK,
                    data=names,
                    count=len(names),
                )
            items, pagination = _paginate(request, names, default_limit=15)
            return api_response(
                message="Group list retrieved successfully",
                status_code=status.HTTP_200_OK,
                data=items,
                pagination=pagination,
            )

        if request.query_params.get("all") == "true" or request.query_params.get("paginate") == "false":
            return api_response(
                message="Group list retrieved successfully",
                status_code=status.HTTP_200_OK,
                data=results,
                count=len(results),
            )

        items, pagination = _paginate(request, results, default_limit=15)
        return api_response(
            message="Group list retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=items,
            pagination=pagination,
        )


class AdminTeacherSearchListView(APIView):
    """
    GET: Search teachers for Manager assignment (showing top 3 or custom limit).
    Matches Figma: 'Add/edit manager - searching teacher showing top 3'.
    Returns matching teachers with avatar, name, email, phone, and institution.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request):
        search = (
            request.query_params.get("search")
            or request.query_params.get("q")
            or ""
        ).strip()
        try:
            limit = int(request.query_params.get("limit", 3))
        except (ValueError, TypeError):
            limit = 3

        queryset = TeacherProfile.objects.select_related("user").filter(user__role=UserRole.TEACHER)

        if search:
            queryset = queryset.filter(
                Q(full_name__icontains=search)
                | Q(user__email__icontains=search)
                | Q(user__phone_number__icontains=search)
                | Q(teacher_institution__icontains=search)
            )

        queryset = queryset.order_by("full_name")[:limit]

        results = []
        for tp in queryset:
            avatar_url = None
            if tp.profile_picture:
                avatar_url = request.build_absolute_uri(tp.profile_picture.url)

            results.append({
                "id": tp.id,
                "user_id": tp.user_id,
                "name": tp.full_name or (tp.user.get_full_name() if tp.user else "") or tp.user.email,
                "email": tp.user.email if tp.user else "",
                "phone_number": tp.user.phone_number if tp.user else "",
                "avatar": avatar_url,
                "institution": tp.teacher_institution or "",
                "qualification": tp.teacher_qualification or "",
                "subjects": tp.teacher_subject or [],
            })

        return api_response(
            message="Teacher search results retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=results,
            count=len(results),
        )


class AdminUserManagementDetailView(APIView):
    """Retrieve, update, or delete user account."""
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request, pk):
        user = get_object_or_404(User, pk=pk)
        return Response({"data": UserSummarySerializer(user, context={"request": request}).data}, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        if not has_custom_permission(request.user, "user.edit"):
            return Response({"message": "Permission denied. 'user.edit' required."}, status=status.HTTP_403_FORBIDDEN)

        user = get_object_or_404(User, pk=pk)
        data = request.data
        files = request.FILES

        with transaction.atomic():
            if "full_name" in data:
                user.full_name = data["full_name"]
            if "email" in data and data["email"]:
                user.email = data["email"].strip().lower()
            if "phone_number" in data:
                user.phone_number = data["phone_number"].strip()
            if "role" in data:
                user.role = data["role"]
            if "is_active" in data:
                val = data["is_active"]
                user.is_active = str(val).lower() in ("true", "1", "active")
            if "is_staff" in data:
                user.is_staff = bool(data["is_staff"])
            if "admin_access" in data:
                user.is_staff = bool(data["admin_access"])
            if "password" in data and data["password"]:
                user.set_password(data["password"])

            # Verification toggles
            if "is_verified" in data:
                user.is_verified = bool(data["is_verified"])
            elif "account_verified" in data:
                user.is_verified = bool(data["account_verified"])
            elif "email_verified" in data or "phone_verified" in data:
                user.is_verified = bool(data.get("email_verified") or data.get("phone_verified"))

            user.save()

            profile_pic = files.get("profile_picture") or data.get("profile_picture")

            # Update Student Profile
            if user.role == UserRole.STUDENT:
                sp_defaults = {}
                if "institution_name" in data:
                    sp_defaults["student_institution"] = data["institution_name"]
                elif "student_institution" in data:
                    sp_defaults["student_institution"] = data["student_institution"]

                if "class_level" in data:
                    sp_defaults["student_level"] = data["class_level"]
                elif "student_level" in data:
                    sp_defaults["student_level"] = data["student_level"]

                if "group" in data:
                    sp_defaults["student_group"] = data["group"]
                elif "student_group" in data:
                    sp_defaults["student_group"] = data["student_group"]

                if profile_pic:
                    sp_defaults["profile_picture"] = profile_pic
                if "full_name" in data:
                    sp_defaults["full_name"] = data["full_name"]

                if sp_defaults:
                    StudentProfile.objects.update_or_create(user=user, defaults=sp_defaults)

            # Update Teacher Profile
            elif user.role == UserRole.TEACHER:
                tp_defaults = {}
                if "institution_name" in data:
                    tp_defaults["teacher_institution"] = data["institution_name"]
                elif "teacher_institution" in data:
                    tp_defaults["teacher_institution"] = data["teacher_institution"]

                if "education" in data:
                    tp_defaults["teacher_qualification"] = data["education"]
                elif "teacher_qualification" in data:
                    tp_defaults["teacher_qualification"] = data["teacher_qualification"]

                if "experience_years" in data:
                    try:
                        tp_defaults["teacher_experience_years"] = int(data["experience_years"])
                    except (ValueError, TypeError):
                        pass

                if "teaching_subject" in data:
                    raw_sub = data["teaching_subject"]
                    if isinstance(raw_sub, str):
                        tp_defaults["teacher_subject"] = [s.strip() for s in raw_sub.split(",") if s.strip()]
                    elif isinstance(raw_sub, list):
                        tp_defaults["teacher_subject"] = raw_sub

                if "bio" in data:
                    tp_defaults["bio"] = data["bio"]
                if "quote" in data:
                    tp_defaults["quote"] = data["quote"]

                if profile_pic:
                    tp_defaults["profile_picture"] = profile_pic
                if "full_name" in data:
                    tp_defaults["full_name"] = data["full_name"]

                if tp_defaults:
                    TeacherProfile.objects.update_or_create(user=user, defaults=tp_defaults)

            # Update Manager Assignment (Add or Remove)
            elif user.role == UserRole.MANAGER:
                if "assigned_teacher_id" in data:
                    assigned_id = data.get("assigned_teacher_id")
                    TeacherAccess.objects.filter(grantee=user).delete()
                    if assigned_id:
                        teacher = (
                            TeacherProfile.objects.filter(pk=assigned_id).first()
                            or TeacherProfile.objects.filter(user_id=assigned_id).first()
                        )
                        if teacher:
                            TeacherAccess.objects.create(
                                grantee=user,
                                teacher=teacher,
                                granted_by=request.user,
                            )

        log_admin_activity(
            request=request,
            action="user.updated",
            resource="User Management",
            description=f"Updated details for user '{user.get_full_name() or user.email}'.",
            details={"user_id": user.pk},
        )
        fresh_user = (
            User.objects.filter(pk=user.pk)
            .select_related("student_profile", "teacher_profile")
            .prefetch_related("teacher_accesses__teacher__user")
            .first()
            or user
        )
        return Response({
            "message": "User updated successfully",
            "data": UserSummarySerializer(fresh_user, context={"request": request}).data,
        }, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        if not has_custom_permission(request.user, "user.delete"):
            return Response({"message": "Permission denied. 'user.delete' required."}, status=status.HTTP_403_FORBIDDEN)

        user = get_object_or_404(User, pk=pk)
        if user.pk == request.user.pk:
            return Response({"message": "You cannot delete your own account."}, status=status.HTTP_400_BAD_REQUEST)

        user_info = f"{user.get_full_name() or user.email} (ID: {user.pk})"
        user.delete()

        log_admin_activity(
            request=request,
            action="user.deleted",
            resource="User Management",
            description=f"Deleted user '{user_info}'.",
        )
        return Response({"message": "User deleted successfully"}, status=status.HTTP_200_OK)


# ==============================================================================
# 4. OPERATIONS VIEWS: Device Sessions & OTPs
# ==============================================================================

class AdminDeviceSessionListView(APIView):
    """List student active device sessions."""
    permission_classes = [IsAuthenticated, HasCustomPermission("device_session.view")]

    def get(self, request):
        queryset = StudentDeviceSession.objects.select_related("user").order_by("-last_active")
        user_id = request.query_params.get("user_id")
        if user_id:
            queryset = queryset.filter(user_id=user_id)

        items, pagination = _paginate(request, queryset, default_limit=15)
        return Response({
            "data": AdminDeviceSessionSerializer(items, many=True).data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)


class AdminDeviceSessionRevokeView(APIView):
    """Force terminate/revoke student device session."""
    permission_classes = [IsAuthenticated, HasCustomPermission("device_session.delete")]

    def delete(self, request, pk):
        session = get_object_or_404(StudentDeviceSession, pk=pk)
        user_info = f"{session.user.get_full_name() or session.user.email}"
        session.delete()

        log_admin_activity(
            request=request,
            action="device_session.revoked",
            resource="Device Sessions",
            description=f"Revoked active device session for user '{user_info}'.",
            details={"session_id": pk},
        )
        return Response({"message": "Device session revoked successfully."}, status=status.HTTP_200_OK)


class AdminOTPListView(APIView):
    """View OTP requests and verification history."""
    permission_classes = [IsAuthenticated, HasCustomPermission("otp.view")]

    def get(self, request):
        queryset = OTP.objects.select_related("user").order_by("-created_at")
        channel = request.query_params.get("channel")
        if channel:
            queryset = queryset.filter(channel=channel)

        items, pagination = _paginate(request, queryset, default_limit=15)
        return Response({
            "data": AdminOTPLogSerializer(items, many=True).data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)


# ==============================================================================
# 5. OPERATIONS VIEWS: Payments & Approvals
# ==============================================================================

class AdminPaymentApprovalListView(APIView):
    """List payment submissions for review (Pending, Approved, Rejected)."""
    permission_classes = [IsAuthenticated, HasCustomPermission("payment.view")]

    def get(self, request):
        queryset = PaymentSubmission.objects.select_related("user", "course", "reviewed_by").order_by("-submitted_at")
        submission_status = request.query_params.get("status")
        if submission_status:
            queryset = queryset.filter(status=submission_status)

        items, pagination = _paginate(request, queryset, default_limit=15)
        return Response({
            "data": AdminPaymentSubmissionSerializer(items, many=True, context={"request": request}).data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)


class AdminPaymentApprovalActionView(APIView):
    """Review and Approve/Reject payment submission (Figma: Payments -> Approvals)."""
    permission_classes = [IsAuthenticated, HasCustomPermission("payment.edit")]

    def post(self, request, pk):
        submission = get_object_or_404(PaymentSubmission, pk=pk)
        serializer = AdminPaymentReviewActionSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        action = serializer.validated_data["action"]
        rejection_reason = serializer.validated_data.get("rejection_reason", "")

        with transaction.atomic():
            if action == "approve":
                submission.status = PaymentSubmissionStatus.APPROVED
                submission.reviewed_by = request.user
                submission.reviewed_at = timezone.now()
                submission.save(update_fields=["status", "reviewed_by", "reviewed_at"])

                # Enroll user in course
                if submission.course:
                    CourseEnrollment.objects.update_or_create(
                        user=submission.user,
                        course=submission.course,
                        defaults={
                            "status": EnrollmentStatus.ACTIVE,
                            "granted_by": request.user,
                            "granted_at": timezone.now(),
                        },
                    )

                log_admin_activity(
                    request=request,
                    action="payment.approved",
                    resource="Payments",
                    description=f"Approved payment #{submission.pk} (TrxID: {submission.transaction_id}) for {submission.user}.",
                    details={"submission_id": submission.pk, "trx_id": submission.transaction_id, "amount": str(submission.amount_paid)},
                )
                msg = "Payment submission approved and course enrolled successfully."

            else:
                submission.status = PaymentSubmissionStatus.REJECTED
                submission.rejection_reason = rejection_reason
                submission.reviewed_by = request.user
                submission.reviewed_at = timezone.now()
                submission.save(update_fields=["status", "rejection_reason", "reviewed_by", "reviewed_at"])

                log_admin_activity(
                    request=request,
                    action="payment.rejected",
                    resource="Payments",
                    description=f"Rejected payment #{submission.pk} (TrxID: {submission.transaction_id}). Reason: {rejection_reason}",
                    details={"submission_id": submission.pk, "reason": rejection_reason},
                )
                msg = "Payment submission rejected."

        return Response({
            "message": msg,
            "data": AdminPaymentSubmissionSerializer(submission, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


# ==============================================================================
# 6. OPERATIONS VIEWS: Manual Enrollments (Figma: Add Manual Enrollment Modal)
# ==============================================================================

class AdminManualEnrollmentListView(APIView):
    """
    GET: List active/revoked course enrollments.
    POST: Create manual enrollment for a student.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("enrollment.view")]

    def get(self, request):
        queryset = CourseEnrollment.objects.select_related("user", "course").order_by("-granted_at")
        items, pagination = _paginate(request, queryset, default_limit=15)
        return Response({
            "data": AdminManualEnrollmentSerializer(items, many=True).data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)

    def post(self, request):
        if not has_custom_permission(request.user, "enrollment.edit"):
            return Response({"message": "Permission denied. 'enrollment.edit' required."}, status=status.HTTP_403_FORBIDDEN)

        serializer = AdminCreateManualEnrollmentSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = get_object_or_404(User, pk=serializer.validated_data["user_id"])
        course = get_object_or_404(Course, pk=serializer.validated_data["course_id"])

        enrollment, created = CourseEnrollment.objects.update_or_create(
            user=user,
            course=course,
            defaults={
                "status": EnrollmentStatus.ACTIVE,
                "granted_by": request.user,
                "granted_at": timezone.now(),
            },
        )

        log_admin_activity(
            request=request,
            action="enrollment.manual_created",
            resource="Enrollments",
            description=f"Manually enrolled student '{user.get_full_name() or user.email}' in course '{course.title}'.",
            details={
                "student_id": user.pk,
                "course_id": course.pk,
                "reason": serializer.validated_data.get("enrollment_reason", ""),
            },
        )

        return Response({
            "message": "Manual enrollment created successfully.",
            "data": AdminManualEnrollmentSerializer(enrollment).data,
        }, status=status.HTTP_201_CREATED)


# ==============================================================================
# 7. DYNAMIC NAVIGATION MENU (Figma: Sidebar Navigation)
# ==============================================================================

class AdminNavigationMenuView(APIView):
    """
    Returns the user's filtered sidebar navigation menu matching NAV_GROUPS structure.
    Query params:
        - envelope=true: returns {"nav_groups": [...], "allowed_paths": [...]}
        - default: returns [...] directly for easy frontend iteration
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        nav_groups = build_user_navigation(request.user)
        if request.query_params.get("envelope") == "true":
            allowed_paths = [
                item["path"]
                for group in nav_groups
                for item in group.get("items", [])
            ]
            return Response(
                {
                    "nav_groups": nav_groups,
                    "allowed_paths": allowed_paths,
                },
                status=status.HTTP_200_OK,
            )
        return Response(nav_groups, status=status.HTTP_200_OK)


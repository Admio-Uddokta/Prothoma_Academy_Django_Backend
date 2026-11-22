from django.db import transaction
from django.db.models import Count, Q
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.authentication.models import User, UserRole
from apps.authentication.utils.phone_number_validate import normalize_phone_number
from apps.student_dashboard.models import StudentProfile
from apps.teacher_dashboard.models import TeacherProfile, TeacherAccess
from apps.access_management.models import (
    SystemPermission,
    UserSystemPermission,
    ManagerProfile,
)
from apps.access_management.default_permissions import (
    TEACHER_MANAGER_RESOURCES,
    get_effective_role_permissions,
    seed_default_permissions,
)
from apps.access_management.permissions import (
    clear_user_permission_cache,
    is_admin,
)
from apps.monitor.utils import log_admin_activity
from apps.access_management.common import _paginate
from apps.authentication.utils.common import api_response


def _is_valid_image_file(val):
    if not val:
        return False
    if hasattr(val, "file") or hasattr(val, "chunks"):
        return True
    if isinstance(val, str) and not val.startswith("http") and val.strip():
        return True
    return False


def _parse_bool(value, field_name):
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in ("true", "1", "yes", "on"):
        return True
    if normalized in ("false", "0", "no", "off"):
        return False
    raise ValidationError({field_name: "Must be a valid boolean."})


# ==============================================================================
# USER MANAGEMENT SERVICES
# ==============================================================================

def create_managed_user(validated_data, files=None, request=None):
    """
    Creates a new user and associated profile (StudentProfile, TeacherProfile,
    or Manager assignment) inside an atomic transaction.
    """
    files = files or {}
    email = validated_data.get("email")
    phone = validated_data.get("phone_number")
    password = validated_data.get("password")
    role = validated_data.get("role", UserRole.STUDENT)
    admin_access = validated_data.get("admin_access", False)

    is_verified = validated_data.get("is_verified", True)
    if validated_data.get("email_verified") is not None or validated_data.get("phone_verified") is not None:
        is_verified = bool(validated_data.get("email_verified") or validated_data.get("phone_verified"))
    elif validated_data.get("account_verified") is not None:
        is_verified = bool(validated_data.get("account_verified"))

    profile_pic = (
        files.get("profile_picture")
        or files.get("avatar")
        or validated_data.get("profile_picture")
        or validated_data.get("avatar")
    )

    with transaction.atomic():
        user = User.objects.create_user(
            email=email,
            phone_number=phone,
            password=password,
            full_name=validated_data.get("full_name", ""),
            role=role,
            is_active=validated_data.get("is_active", True),
            is_staff=admin_access or (role in ["admin", "super_admin"]),
            is_verified=is_verified,
        )

        # Snapshot the role defaults onto this user so later per-user edits
        # can diverge from the role template.
        role_codenames = get_effective_role_permissions(role)
        if role_codenames and "*" not in role_codenames:
            role_permissions = list(
                SystemPermission.objects.filter(
                    codename__in=role_codenames,
                    is_active=True,
                )
            )
            if len(role_permissions) < len(role_codenames):
                seed_default_permissions()
                role_permissions = list(
                    SystemPermission.objects.filter(
                        codename__in=role_codenames,
                        is_active=True,
                    )
                )

            UserSystemPermission.objects.bulk_create(
                [
                    UserSystemPermission(
                        user=user,
                        permission=permission,
                        granted_by=request.user if request else None,
                    )
                    for permission in role_permissions
                ],
                ignore_conflicts=True,
            )

        if role == UserRole.TEACHER:
            raw_subjects = validated_data.get("teaching_subject", "")
            if isinstance(raw_subjects, str):
                subjects_list = [s.strip() for s in raw_subjects.split(",") if s.strip()]
            elif isinstance(raw_subjects, list):
                subjects_list = raw_subjects
            else:
                subjects_list = []

            tp_defaults = {
                "full_name": validated_data.get("full_name") or user.full_name or "",
                "phone_number": user.phone_number,
                "teacher_institution": validated_data.get("institution_name", ""),
                "teacher_qualification": validated_data.get("education", ""),
                "teacher_experience_years": validated_data.get("experience_years"),
                "teacher_subject": subjects_list,
                "bio": validated_data.get("bio", ""),
                "quote": validated_data.get("quote", ""),
            }
            profile_published = validated_data.get("profile_published")
            if profile_published is not None:
                tp_defaults["is_published"] = profile_published
            if _is_valid_image_file(profile_pic):
                tp_defaults["profile_picture"] = profile_pic

            TeacherProfile.objects.update_or_create(
                user=user,
                defaults=tp_defaults,
            )

        elif role == UserRole.STUDENT:
            sp_defaults = {
                "full_name": validated_data.get("full_name") or user.full_name or "",
                "student_institution": validated_data.get("institution_name", ""),
                "student_level": validated_data.get("class_level", ""),
                "student_group": validated_data.get("group", ""),
            }
            if _is_valid_image_file(profile_pic):
                sp_defaults["profile_picture"] = profile_pic

            StudentProfile.objects.update_or_create(
                user=user,
                defaults=sp_defaults,
            )

        elif role in (UserRole.MANAGER, UserRole.ADMIN, UserRole.SUPER_ADMIN, "manager", "admin", "super_admin"):
            mp_defaults = {
                "full_name": validated_data.get("full_name") or user.full_name or "",
                "phone_number": user.phone_number or "",
            }
            if _is_valid_image_file(profile_pic):
                mp_defaults["profile_picture"] = profile_pic

            ManagerProfile.objects.update_or_create(
                user=user,
                defaults=mp_defaults,
            )

            if role in (UserRole.MANAGER, "manager"):
                assigned_teacher_id = validated_data.get("assigned_teacher_id")
                if assigned_teacher_id:
                    teacher = (
                        TeacherProfile.objects.filter(pk=assigned_teacher_id).first()
                        or TeacherProfile.objects.filter(user_id=assigned_teacher_id).first()
                    )
                    if teacher:
                        teacher_user = teacher.user if hasattr(teacher, "user") else teacher
                        TeacherAccess.objects.filter(grantee=user).delete()
                        TeacherAccess.objects.create(
                            grantee=user,
                            teacher=teacher_user,
                            granted_by=request.user if request else None,
                        )

        if request:
            log_admin_activity(
                request=request,
                action="user.created",
                resource="User Management",
                description=f"Created new user '{user.get_full_name() or user.email}' with role '{role}'.",
                details={"user_id": user.pk, "role": role, "email": user.email},
            )

    fresh_user = (
        User.objects.filter(pk=user.pk)
        .select_related("student_profile", "teacher_profile", "manager_profile")
        .prefetch_related("teacher_accesses__teacher__teacher_profile")
        .first()
        or user
    )
    return fresh_user


def update_managed_user(user, data, files=None, request=None):
    """
    Updates user details and associated profile information inside an atomic transaction.
    """
    files = files or {}

    with transaction.atomic():
        if "full_name" in data:
            user.full_name = data["full_name"]
        if "email" in data and data["email"]:
            user.email = data["email"].strip().lower()
        if "phone_number" in data:
            raw_phone = data["phone_number"]
            if raw_phone and str(raw_phone).strip():
                try:
                    normalized_phone = normalize_phone_number(raw_phone)
                except ValueError as exc:
                    raise ValidationError({"phone_number": str(exc)})

                existing_phone = User.objects.filter(phone_number=normalized_phone).exclude(pk=user.pk)
                if existing_phone.exists():
                    raise ValidationError({"phone_number": "This phone number is already in use."})
                user.phone_number = normalized_phone
            else:
                user.phone_number = ""
        if "role" in data:
            user.role = data["role"]
        if "is_active" in data:
            val = data["is_active"]
            user.is_active = str(val).lower() in ("true", "1", "active")
        if "is_staff" in data:
            user.is_staff = _parse_bool(data["is_staff"], "is_staff")
        elif "admin_access" in data:
            user.is_staff = _parse_bool(data["admin_access"], "admin_access")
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
        if "role" in data or "is_staff" in data or "admin_access" in data:
            clear_user_permission_cache(user.pk)

        profile_pic = (
            files.get("profile_picture")
            or files.get("avatar")
            or data.get("profile_picture")
            or data.get("avatar")
        )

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

            if _is_valid_image_file(profile_pic):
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

            if "is_published" in data:
                raw_is_published = data.get("is_published")
                if isinstance(raw_is_published, bool):
                    tp_defaults["is_published"] = raw_is_published
                else:
                    normalized = str(raw_is_published).strip().lower()
                    if normalized in ("true", "1", "yes", "on"):
                        tp_defaults["is_published"] = True
                    elif normalized in ("false", "0", "no", "off"):
                        tp_defaults["is_published"] = False
                    else:
                        raise ValidationError({"is_published": "Must be a valid boolean."})

            if _is_valid_image_file(profile_pic):
                tp_defaults["profile_picture"] = profile_pic
            if "full_name" in data:
                tp_defaults["full_name"] = data["full_name"]

            if tp_defaults:
                TeacherProfile.objects.update_or_create(user=user, defaults=tp_defaults)

        # Update Manager, Admin, Super Admin Profile
        elif user.role in (UserRole.MANAGER, UserRole.ADMIN, UserRole.SUPER_ADMIN, "manager", "admin", "super_admin"):
            mp_defaults = {}
            if "full_name" in data:
                mp_defaults["full_name"] = data["full_name"]
            elif user.full_name:
                mp_defaults["full_name"] = user.full_name

            if "phone_number" in data:
                mp_defaults["phone_number"] = data["phone_number"]
            elif user.phone_number:
                mp_defaults["phone_number"] = user.phone_number

            if _is_valid_image_file(profile_pic):
                mp_defaults["profile_picture"] = profile_pic

            if mp_defaults:
                ManagerProfile.objects.update_or_create(user=user, defaults=mp_defaults)

            # Update Manager Assignment (Add or Remove)
            if user.role in (UserRole.MANAGER, "manager"):
                if "assigned_teacher_id" in data:
                    assigned_id = data.get("assigned_teacher_id")
                    TeacherAccess.objects.filter(grantee=user).delete()
                    if assigned_id:
                        teacher = (
                            TeacherProfile.objects.filter(pk=assigned_id).first()
                            or TeacherProfile.objects.filter(user_id=assigned_id).first()
                        )
                        if teacher and request:
                            teacher_user = teacher.user if hasattr(teacher, "user") else teacher
                            TeacherAccess.objects.create(
                                grantee=user,
                                teacher=teacher_user,
                                granted_by=request.user,
                            )

        if request:
            log_admin_activity(
                request=request,
                action="user.updated",
                resource="User Management",
                description=f"Updated details for user '{user.get_full_name() or user.email}'.",
                details={"user_id": user.pk},
            )

    fresh_user = (
        User.objects.filter(pk=user.pk)
        .select_related("student_profile", "teacher_profile", "manager_profile")
        .prefetch_related("teacher_accesses__teacher__teacher_profile")
        .first()
        or user
    )
    return fresh_user


# ==============================================================================
# LOOKUP & AGGREGATION SERVICES (DRY Helpers)
# ==============================================================================

def get_aggregated_institutions(search=None, role=None, ordering=None):
    """Aggregates distinct institutions from StudentProfile and TeacherProfile."""
    role = (role or "").strip().lower()
    search = (search or "").strip().lower()
    institutions_map = {}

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

    if search:
        results = [
            inst for inst in institutions_map.values()
            if search in inst["name"].lower()
        ]
    else:
        results = list(institutions_map.values())

    if ordering == "name":
        results.sort(key=lambda x: x["name"].lower())
    elif ordering == "-name":
        results.sort(key=lambda x: x["name"].lower(), reverse=True)
    else:
        results.sort(key=lambda x: x["name"].lower())

    for idx, item in enumerate(results, start=1):
        item["id"] = idx

    return results


def get_aggregated_levels(search=None):
    """Aggregates distinct student levels from StudentProfile."""
    search = (search or "").strip().lower()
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
    return results


def get_aggregated_groups(search=None):
    """Aggregates distinct student groups from StudentProfile."""
    search = (search or "").strip().lower()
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
    return results


def format_lookup_response(request, results, entity_name):
    """Formats lookup endpoint response for names/simple/all/paginated options."""
    if request.query_params.get("format") == "names" or request.query_params.get("simple") == "true":
        names = [item["name"] for item in results]
        if request.query_params.get("all") == "true" or request.query_params.get("paginate") == "false":
            return api_response(
                message=f"{entity_name} list retrieved successfully",
                status_code=status.HTTP_200_OK,
                data=names,
                count=len(names),
            )
        items, pagination = _paginate(request, names, default_limit=15)
        return api_response(
            message=f"{entity_name} list retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=items,
            pagination=pagination,
        )

    if request.query_params.get("all") == "true" or request.query_params.get("paginate") == "false":
        return api_response(
            message=f"{entity_name} list retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=results,
            count=len(results),
        )

    items, pagination = _paginate(request, results, default_limit=15)
    return api_response(
        message=f"{entity_name} list retrieved successfully",
        status_code=status.HTTP_200_OK,
        data=items,
        pagination=pagination,
    )


# ==============================================================================
# TEACHER PERSPECTIVE / MANAGER HELPERS
# ==============================================================================

def get_target_teacher(request, raise_exception=True):
    """
    Resolves the TeacherProfile for the current request.
    If the user is a Teacher, returns request.user.teacher_profile.
    If the user is an Admin/SuperAdmin, allows 'teacher_id' query/body parameter.
    """
    user = request.user
    if hasattr(user, "teacher_profile") and user.teacher_profile:
        return user.teacher_profile

    tp = TeacherProfile.objects.filter(user=user).first()
    if tp:
        return tp

    if is_admin(user):
        teacher_id = None
        if hasattr(request, "query_params"):
            teacher_id = request.query_params.get("teacher_id")
        if not teacher_id and hasattr(request, "data") and isinstance(request.data, dict):
            teacher_id = request.data.get("teacher_id")

        if teacher_id:
            target_tp = (
                TeacherProfile.objects.filter(pk=teacher_id).first()
                or TeacherProfile.objects.filter(user_id=teacher_id).first()
            )
            if target_tp:
                return target_tp

    if raise_exception:
        if is_admin(user):
            raise PermissionDenied("As an administrator, please provide 'teacher_id' to manage teacher managers.")
        raise PermissionDenied("You must be an active Teacher to access this feature.")
    return None


def apply_manager_permissions(manager_user, granted_by, matrix=None, permissions=None):
    """
    Applies UserSystemPermission records to a Manager.
    - If matrix is provided, maps each of the 9 resources and their actions (view, edit, delete, publish).
    - If permissions codename list is provided, grants those explicitly.
    - If neither is provided, defaults to: view, edit, publish checked; delete unchecked.
    """
    target_codenames = set()
    if matrix:
        for row in matrix:
            r_slug = row.get("resource_slug")
            if not r_slug:
                continue
            if row.get("view") is True:
                target_codenames.add(f"{r_slug}.view")
            if row.get("edit") is True or row.get("add") is True:
                target_codenames.add(f"{r_slug}.edit")
            if row.get("delete") is True:
                target_codenames.add(f"{r_slug}.delete")
            if row.get("publish") is True:
                target_codenames.add(f"{r_slug}.publish")
    elif permissions is not None:
        target_codenames = {p.strip().lower() for p in permissions if p}
    else:
        for item in TEACHER_MANAGER_RESOURCES:
            r_slug = item["resource_slug"]
            target_codenames.add(f"{r_slug}.view")
            target_codenames.add(f"{r_slug}.edit")
            if "publish" in item.get("actions", []):
                target_codenames.add(f"{r_slug}.publish")

    current_perms = set(
        UserSystemPermission.objects.filter(user=manager_user)
        .values_list("permission__codename", flat=True)
    )

    to_add = target_codenames - current_perms
    to_remove = current_perms - target_codenames

    if to_remove:
        UserSystemPermission.objects.filter(
            user=manager_user,
            permission__codename__in=to_remove,
        ).delete()

    if to_add:
        perms_to_grant = SystemPermission.objects.filter(codename__in=to_add, is_active=True)
        new_assignments = [
            UserSystemPermission(
                user=manager_user,
                permission=perm,
                granted_by=granted_by,
            )
            for perm in perms_to_grant
        ]
        UserSystemPermission.objects.bulk_create(new_assignments, ignore_conflicts=True)

    clear_user_permission_cache(manager_user.pk)
    return target_codenames


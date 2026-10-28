"""
apps/access_management/default_permissions.py

Standard system permissions definition for Prothoma Academy based on Figma:
Access Management -> Roles & Permissions Matrix.
Each resource defines View, Edit, and Delete actions.
"""

from apps.access_management.models import ActionType, PermissionModule, SystemPermission

# Standard resources matching Figma table matrix rows:
FIGMA_RESOURCE_MATRIX = [
    {
        "resource_slug": "category",
        "resource_name": "Categories",
        "module": PermissionModule.COURSE,
        "actions": ["view", "edit", "delete"],
    },
    {
        "resource_slug": "subcategory",
        "resource_name": "Subcategories",
        "module": PermissionModule.COURSE,
        "actions": ["view", "edit", "delete"],
    },
    {
        "resource_slug": "course",
        "resource_name": "Course",
        "module": PermissionModule.COURSE,
        "actions": ["view", "edit", "delete", "publish"],
    },
    {
        "resource_slug": "bundle",
        "resource_name": "Bundle",
        "module": PermissionModule.COURSE,
        "actions": ["view", "edit", "delete", "publish"],
    },
    {
        "resource_slug": "module",
        "resource_name": "Module",
        "module": PermissionModule.LESSON,
        "actions": ["view", "edit", "delete", "publish"],
    },
    {
        "resource_slug": "lesson",
        "resource_name": "Lesson",
        "module": PermissionModule.LESSON,
        "actions": ["view", "edit", "delete", "publish"],
    },
    {
        "resource_slug": "video",
        "resource_name": "Video",
        "module": PermissionModule.LESSON,
        "actions": ["view", "edit", "delete", "publish"],
    },
    {
        "resource_slug": "mcq",
        "resource_name": "MCQ",
        "module": PermissionModule.MCQ,
        "actions": ["view", "edit", "delete", "publish"],
    },
    {
        "resource_slug": "quiz",
        "resource_name": "Quiz",
        "module": PermissionModule.MCQ,
        "actions": ["view", "edit", "delete", "publish"],
    },
    {
        "resource_slug": "cq_practice",
        "resource_name": "CQ Practice",
        "module": PermissionModule.MCQ,
        "actions": ["view", "edit", "delete", "publish"],
    },
    {
        "resource_slug": "cq_exam",
        "resource_name": "CQ Exam",
        "module": PermissionModule.MCQ,
        "actions": ["view", "edit", "delete", "publish"],
    },
    {
        "resource_slug": "activity_log",
        "resource_name": "Activity Logs",
        "module": PermissionModule.SYSTEM,
        "actions": ["view", "delete"],
    },
    {
        "resource_slug": "user",
        "resource_name": "User Management",
        "module": PermissionModule.USER_MGMT,
        "actions": ["view", "edit", "delete"],
    },
    {
        "resource_slug": "manager",
        "resource_name": "Managers",
        "module": PermissionModule.USER_MGMT,
        "actions": ["view", "edit", "delete"],
    },
    {
        "resource_slug": "permission",
        "resource_name": "Roles & Permissions",
        "module": PermissionModule.SYSTEM,
        "actions": ["view", "edit"],
    },
    {
        "resource_slug": "device_session",
        "resource_name": "Device Sessions",
        "module": PermissionModule.USER_MGMT,
        "actions": ["view", "delete"],
    },
    {
        "resource_slug": "otp",
        "resource_name": "OTPs",
        "module": PermissionModule.USER_MGMT,
        "actions": ["view"],
    },
    {
        "resource_slug": "payment",
        "resource_name": "Payments",
        "module": PermissionModule.PAYMENT,
        "actions": ["view", "edit", "delete"],
    },
    {
        "resource_slug": "enrollment",
        "resource_name": "Enrollments",
        "module": PermissionModule.PAYMENT,
        "actions": ["view", "edit", "delete"],
    },
    {
        "resource_slug": "review",
        "resource_name": "Reviews",
        "module": PermissionModule.REVIEW,
        "actions": ["view", "edit", "delete"],
    },
    {
        "resource_slug": "payment_method",
        "resource_name": "Payment Method",
        "module": PermissionModule.PAYMENT,
        "actions": ["view", "edit", "delete"],
    },
    {
        "resource_slug": "terms_policy",
        "resource_name": "Terms & Policies",
        "module": PermissionModule.POLICY,
        "actions": ["view", "edit"],
    },
    {
        "resource_slug": "setting",
        "resource_name": "Settings",
        "module": PermissionModule.SYSTEM,
        "actions": ["view", "edit"],
    },
]


ACTION_NAME_MAP = {
    "view": "View",
    "edit": "Edit / Create",
    "delete": "Delete / Revoke",
    "publish": "Publish",
}


def build_default_permissions_list():
    items = []
    for res in FIGMA_RESOURCE_MATRIX:
        r_slug = res["resource_slug"]
        r_name = res["resource_name"]
        mod = res["module"]

        for act in res["actions"]:
            action_label = ACTION_NAME_MAP.get(act, act.capitalize())
            codename = f"{r_slug}.{act}"
            name = f"{action_label} {r_name}"
            desc = f"Allows user to {act} {r_name.lower()} in admin panel."

            items.append({
                "codename": codename,
                "name": name,
                "module": mod,
                "resource_slug": r_slug,
                "resource_name": r_name,
                "action_type": act,
                "description": desc,
            })
    return items


DEFAULT_PERMISSIONS = build_default_permissions_list()


def seed_default_permissions():
    """
    Idempotent seeding helper: inserts new permissions or updates names/descriptions
    if already existing.
    """
    created_count = 0
    updated_count = 0

    for item in DEFAULT_PERMISSIONS:
        obj, created = SystemPermission.objects.update_or_create(
            codename=item["codename"].lower().strip(),
            defaults={
                "name": item["name"],
                "module": item["module"],
                "resource_slug": item["resource_slug"],
                "resource_name": item["resource_name"],
                "action_type": item["action_type"],
                "description": item["description"],
                "is_active": True,
            },
        )
        if created:
            created_count += 1
        else:
            updated_count += 1

    return created_count, updated_count


ROLE_DEFAULT_PERMISSIONS = {
    "super_admin": {
        "name": "Super Admin",
        "description": "Full platform authority with unrestricted access to all resources and settings.",
        "permissions": ["*"],
    },
    "admin": {
        "name": "Admin / Staff",
        "description": "Platform administrator with operational and content management permissions.",
        "permissions": [
            "category.view", "category.edit", "category.delete",
            "subcategory.view", "subcategory.edit", "subcategory.delete",
            "course.view", "course.edit", "course.delete", "course.publish",
            "bundle.view", "bundle.edit", "bundle.delete", "bundle.publish",
            "module.view", "module.edit", "module.delete", "module.publish",
            "lesson.view", "lesson.edit", "lesson.delete", "lesson.publish",
            "video.view", "video.edit", "video.delete", "video.publish",
            "mcq.view", "mcq.edit", "mcq.delete", "mcq.publish",
            "quiz.view", "quiz.edit", "quiz.delete", "quiz.publish",
            "cq_practice.view", "cq_practice.edit", "cq_practice.delete", "cq_practice.publish",
            "cq_exam.view", "cq_exam.edit", "cq_exam.delete", "cq_exam.publish",
            "payment.view", "payment.edit",
            "enrollment.view", "enrollment.edit",
            "review.view", "review.edit", "review.delete",
            "payment_method.view", "payment_method.edit", "payment_method.delete",
            "terms_policy.view", "terms_policy.edit",
            "user.view", "user.edit",
            "manager.view", "manager.edit", "manager.delete",
            "device_session.view", "device_session.delete",
            "otp.view",
            "activity_log.view",
            "setting.view",
        ],
    },
    "teacher": {
        "name": "Teacher",
        "description": "Content creator with control over own courses, lectures, exams, and student evaluations.",
        "permissions": [
            "course.view", "course.edit",
            "module.view", "module.edit", "module.delete",
            "lesson.view", "lesson.edit", "lesson.delete",
            "video.view", "video.edit", "video.delete",
            "mcq.view", "mcq.edit", "mcq.delete",
            "quiz.view", "quiz.edit", "quiz.delete",
            "cq_practice.view", "cq_practice.edit", "cq_practice.delete",
            "cq_exam.view", "cq_exam.edit", "cq_exam.delete",
            "review.view",
            "enrollment.view",
            "user.view",
            "manager.view", "manager.edit", "manager.delete",
        ],
    },
    "manager": {
        "name": "Manager",
        "description": "Teacher assistant scoped to an assigned teacher. Can manage courses and lectures, and view payments/enrollments.",
        "permissions": [
            "course.view", "course.edit",
            "module.view", "module.edit",
            "lesson.view", "lesson.edit",
            "video.view", "video.edit",
            "mcq.view", "mcq.edit",
            "quiz.view", "quiz.edit",
            "cq_practice.view", "cq_practice.edit",
            "cq_exam.view", "cq_exam.edit",
            "payment.view",
            "enrollment.view",
        ],
    },
    "student": {
        "name": "Student",
        "description": "Standard enrolled student with public platform access.",
        "permissions": [
            "course.view",
            "lesson.view",
            "video.view",
            "mcq.view",
            "cq_practice.view",
            "cq_exam.view",
        ],
    },
}


def get_effective_role_permissions(role_name: str) -> set[str]:
    """
    Returns effective permissions for a role, prioritizing database-stored
    RoleSystemPermission overrides if configured, otherwise falling back to preset defaults.
    """
    if role_name == "super_admin":
        return {"*"}

    try:
        from apps.access_management.models import RoleSystemPermission
        db_perms = list(
            RoleSystemPermission.objects.filter(role=role_name, permission__is_active=True)
            .values_list("permission__codename", flat=True)
        )
        if db_perms:
            return set(db_perms)
    except Exception:
        pass

    role_info = ROLE_DEFAULT_PERMISSIONS.get(role_name, {})
    return set(role_info.get("permissions", []))


def get_role_permissions_by_resource(role_name: str) -> dict[str, dict[str, bool]]:
    """
    Returns resource-based nested dictionary with true/false for each available action:
    {
        "category": {"view": True, "edit": True, "delete": True},
        "course": {"view": True, "edit": True, "delete": True, "publish": True},
        "otp": {"view": True},
        ...
    }
    """
    granted = get_effective_role_permissions(role_name)
    is_all = "*" in granted

    res_dict = {}
    for item in FIGMA_RESOURCE_MATRIX:
        r_slug = item["resource_slug"]
        actions = item["actions"]
        res_dict[r_slug] = {
            "view": True if is_all else (f"{r_slug}.view" in granted if "view" in actions else False),
            "edit": True if is_all else (f"{r_slug}.edit" in granted if "edit" in actions else False),
            "delete": True if is_all else (f"{r_slug}.delete" in granted if "delete" in actions else False),
        }
        if "publish" in actions:
            res_dict[r_slug]["publish"] = True if is_all else (f"{r_slug}.publish" in granted)
    return res_dict


def get_role_permission_matrix(role_name: str, granted_override: set[str] = None) -> list[dict]:
    """
    Returns Figma-compatible matrix rows for a given role (or overridden set of permissions):
    Includes only available actions (3 for CRUD, 4 for content, 1-2 for special resources).
    """
    granted = granted_override if granted_override is not None else get_effective_role_permissions(role_name)
    is_all = "*" in granted

    matrix = []
    for item in FIGMA_RESOURCE_MATRIX:
        r_slug = item["resource_slug"]
        r_name = item["resource_name"]
        actions = item["actions"]

        row = {
            "resource": r_name,
            "resource_slug": r_slug,
            "view": True if is_all else (f"{r_slug}.view" in granted if "view" in actions else False),
            "edit": True if is_all else (f"{r_slug}.edit" in granted if "edit" in actions else False),
            "delete": True if is_all else (f"{r_slug}.delete" in granted if "delete" in actions else False),
            "available_actions": actions,
        }
        if "publish" in actions:
            row["publish"] = True if is_all else (f"{r_slug}.publish" in granted)

        matrix.append(row)
    return matrix


# ==============================================================================
# Teacher Perspective: Manager Permission Matrix (Figma #960:19720)
# Reuses FIGMA_RESOURCE_MATRIX filtered to the 9 teacher content resources.
# Standard 4 actions: View, Edit (covers add & edit), Delete, Publish.
# Default state in Figma: View=True, Edit=True, Publish=True, Delete=False.
# ==============================================================================

TEACHER_CONTENT_RESOURCE_SLUGS = [
    "course",
    "bundle",
    "module",
    "lesson",
    "video",
    "mcq",
    "quiz",
    "cq_practice",
    "cq_exam",
]

# Alias referencing the exact 9 resource definitions from FIGMA_RESOURCE_MATRIX above
TEACHER_MANAGER_RESOURCES = [
    item for item in FIGMA_RESOURCE_MATRIX
    if item["resource_slug"] in TEACHER_CONTENT_RESOURCE_SLUGS
]


def get_teacher_manager_permission_matrix(user=None, granted_codenames: set[str] = None) -> list[dict]:
    """
    Returns the 9-row permission matrix matching the teacher perspective in Figma #960:19720.
    Reuses FIGMA_RESOURCE_MATRIX without duplicating resource definitions.
    Actions: view, edit (add + edit), delete, publish.
    Default state: view=True, edit=True, publish=True, delete=False.
    """
    if granted_codenames is None and user is not None:
        from apps.access_management.models import UserSystemPermission
        granted_codenames = set(
            UserSystemPermission.objects.filter(user=user, permission__is_active=True)
            .values_list("permission__codename", flat=True)
        )

    is_new_or_default = user is None and granted_codenames is None
    matrix = []

    for item in TEACHER_MANAGER_RESOURCES:
        r_slug = item["resource_slug"]
        r_name = item["resource_name"]
        actions = item.get("actions", ["view", "edit", "delete", "publish"])

        if is_new_or_default:
            # Default state: view, edit, publish active; delete inactive (safe default)
            row = {
                "resource": r_name,
                "resource_slug": r_slug,
                "view": True,
                "edit": True,
                "delete": False,
                "publish": True if "publish" in actions else False,
            }
        else:
            is_all = "*" in (granted_codenames or set())
            row = {
                "resource": r_name,
                "resource_slug": r_slug,
                "view": True if is_all else (f"{r_slug}.view" in granted_codenames),
                "edit": True if is_all else (f"{r_slug}.edit" in granted_codenames),
                "delete": True if is_all else (f"{r_slug}.delete" in granted_codenames),
            }
            if "publish" in actions:
                row["publish"] = True if is_all else (f"{r_slug}.publish" in granted_codenames)

        matrix.append(row)
    return matrix




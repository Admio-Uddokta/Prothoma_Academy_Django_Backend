import uuid
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile


def _save_staged_upload(file_obj, prefix="staged"):
    """Save an uploaded file to storage and return its relative path."""
    prefix_clean = str(prefix).lower()
    folder = "course_covers" if "cover" in prefix_clean else "staged_approvals"
    clean_name = getattr(file_obj, "name", "upload").replace(" ", "_")
    file_path = f"{folder}/{uuid.uuid4().hex[:8]}_{clean_name}"
    return default_storage.save(file_path, file_obj)


def create_approval(request, request_type, action, payload=None, target_id=None, submitted_by=None):
    """Create a request in the existing Operations approval queue."""
    from apps.operations.services import create_approval_request

    payload = payload or {}
    owner = submitted_by or request.user
    display_changes = None
    if request_type == "teacher_profile":
        from apps.teacher_dashboard.models import TeacherProfile

        profile = TeacherProfile.objects.filter(user=owner).first()
        if profile:
            fields = (
                "full_name", "phone_number", "bio", "address", "quote",
                "teacher_qualification", "teacher_institution", "teacher_subject",
                "teacher_experience_years", "institution", "designation",
                "preferred_level", "preferred_group",
            )
            aliases = {
                "institution_name": "teacher_institution",
                "education": "teacher_qualification",
                "experience_years": "teacher_experience_years",
                "teaching_subject": "teacher_subject",
            }
            proposed = {aliases.get(key, key): value for key, value in payload.items()}
            display_changes = {
                field: {
                    "current": getattr(profile, field),
                    "new": proposed.get(field, getattr(profile, field)),
                }
                for field in fields
            }
            if profile.profile_picture:
                picture_url = request.build_absolute_uri(profile.profile_picture.url) if request else profile.profile_picture.url
            else:
                picture_url = None
            new_picture = proposed.get("profile_picture")
            if isinstance(new_picture, str) and new_picture.strip():
                if new_picture.startswith(("http://", "https://")):
                    new_picture_url = new_picture
                else:
                    try:
                        storage_url = default_storage.url(new_picture)
                        new_picture_url = request.build_absolute_uri(storage_url) if request else storage_url
                    except Exception:
                        new_picture_url = picture_url
            else:
                new_picture_url = picture_url
            display_changes["profile_picture"] = {"current": picture_url, "new": new_picture_url}
            category_ids = list(profile.assigned_categories.order_by("id").values_list("id", flat=True))
            display_changes["assigned_categories"] = {"current": category_ids, "new": category_ids}
            display_changes["assigned_categories_count"] = {"current": len(category_ids), "new": len(category_ids)}
            display_changes["email"] = {"current": owner.email or "", "new": owner.email or ""}
            display_changes["phone_number"] = {
                "current": profile.phone_number or owner.phone_number or "",
                "new": proposed.get("phone_number", profile.phone_number or owner.phone_number or ""),
            }
    owner_name = str(owner.get_full_name() or owner.email)
    action_label = {"create": "add", "update": "update", "delete": "delete"}.get(str(action).lower(), str(action))
    subtitle = f"{action_label.capitalize()} request"

    title = payload.get("name")
    if not title:
        if request_type == "teacher_profile":
            owner_name = str(owner.get_full_name() or owner.email)
            title = f"{payload.get('full_name') or owner_name} — Profile Update"
        elif request_type == "teacher_signup":
            owner_name = str(owner.get_full_name() or owner.email)
            title = f"{payload.get('full_name') or owner_name} — Teacher Signup"
        elif request_type in ("course", "bundle") and target_id:
            from apps.courses.models import Course, Bundle
            model = Course if request_type == "course" else Bundle
            title = model.objects.filter(pk=target_id).values_list("name", flat=True).first()
        elif request_type == "manual_enrollment":
            from apps.authentication.models import User
            from apps.courses.models import Course
            student = User.objects.filter(pk=payload.get("user_id")).first()
            student_name = (student.get_full_name() or student.email) if student else "Student"
            course = Course.objects.filter(pk=payload.get("course_id")).first()
            course_name = course.name if course else "Course"
            title = f"{student_name} — {course_name}"

    if not title:
        title = payload.get("full_name") or {
            "teacher_profile": "Teacher profile update",
            "teacher_signup": "Teacher signup",
            "manual_enrollment": "Manual enrollment",
        }.get(request_type, str(request_type).replace("_", " ").title())

    content_payload = {
        "workflow_action": action,
        "target_id": target_id,
        "payload": payload,
    }
    if display_changes is not None:
        content_payload["display_changes"] = display_changes

    # Resolve denormalized course/category names so the approvals table filters work.
    resolved_course_name, resolved_category_name = "", ""
    try:
        from apps.operations.services import resolve_course_and_category
        obj = None
        if request_type in ("course", "manual_enrollment"):
            from apps.courses.models import Course
            cid = target_id if (request_type == "course" and target_id) else payload.get("course_id")
            if cid:
                obj = Course.objects.filter(pk=cid).select_related("subcategory__category").first()
        elif request_type == "bundle" and target_id:
            from apps.courses.models import Bundle
            obj = Bundle.objects.filter(pk=target_id).select_related(
                "subcategory__category", "category"
            ).first()
        resolved_course_name, resolved_category_name = resolve_course_and_category(obj)
    except Exception:
        resolved_course_name, resolved_category_name = "", ""

    return create_approval_request(
        title=str(title)[:255],
        subtitle=subtitle,
        request_type={"teacher_profile": "profile", "manual_enrollment": "manual_enrollment"}.get(request_type, request_type),
        course_name=str(resolved_course_name or (str(title)[:255] if request_type in ("course", "bundle") else ""))[:255],
        category_name=str(resolved_category_name)[:120],
        submitted_by=owner,
        content_payload=content_payload,
        request=request,
    )


def approval_payload(data, *, allowed_keys=None, key_aliases=None):
    """Convert DRF input into JSON data; stages file uploads to storage."""
    result = {}
    key_aliases = key_aliases or {}
    entries = data.lists() if hasattr(data, "lists") else data.items()
    for raw_key, value in entries:
        key = key_aliases.get(raw_key, raw_key)
        if allowed_keys is not None and key not in allowed_keys:
            continue
        if key in result and raw_key != key:
            continue
        if isinstance(value, list) and len(value) == 1:
            value = value[0]
        if isinstance(value, UploadedFile):
            result[key] = _save_staged_upload(value, prefix=key)
        elif isinstance(value, (list, tuple)):
            clean_list = []
            for entry in value:
                if isinstance(entry, UploadedFile):
                    clean_list.append(_save_staged_upload(entry, prefix=key))
                else:
                    clean_list.append(entry)
            result[key] = clean_list
        elif value is None or isinstance(value, (str, int, float, bool)):
            result[key] = value
        else:
            result[key] = str(value)
    return result


def apply_approval_request(item, request):
    """Apply one of the staged teacher/admin changes when super admin approves it."""
    from django.shortcuts import get_object_or_404
    from apps.authentication.serializers import TeacherProfileSerializer
    from apps.teacher_dashboard.models import TeacherProfile
    from apps.courses.models import Course, Bundle
    from apps.courses.serializers import CourseWriteSerializer, BundleAdminSerializer
    from apps.payments.serializers.teacher import AdminCreateManualEnrollmentSerializer

    workflow = item.content_payload or {}
    action = workflow.get("workflow_action")
    if not action:
        return  # Preserve existing approvals for lessons, modules, MCQs, etc.
    payload = workflow.get("payload") or {}
    target_id = workflow.get("target_id")

    if item.request_type == "teacher_signup":
        profile = get_object_or_404(TeacherProfile, user_id=item.submitted_by_id)
        profile.is_active = True
        profile.save(update_fields=["is_active", "updated_at"])
    elif item.request_type == "profile":
        profile = get_object_or_404(TeacherProfile, user_id=item.submitted_by_id)
        serializer = TeacherProfileSerializer(profile, data=payload, partial=True, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
    elif item.request_type == "course":
        instance = get_object_or_404(Course, pk=target_id) if action in ("update", "delete") else None
        if action == "delete":
            instance.delete()
        else:
            data = payload.copy()
            if action == "create" and "teachers" not in data:
                profile = TeacherProfile.objects.filter(user_id=item.submitted_by_id).first()
                if profile:
                    data["teachers"] = [profile.pk]
            serializer = CourseWriteSerializer(instance, data=data, partial=action == "update", context={"request": request})
            serializer.is_valid(raise_exception=True)
            serializer.save()
    elif item.request_type == "bundle":
        instance = get_object_or_404(Bundle, pk=target_id) if action in ("update", "delete") else None
        if action == "delete":
            instance.delete()
        else:
            serializer = BundleAdminSerializer(instance, data=payload, partial=action == "update", context={"request": request})
            serializer.is_valid(raise_exception=True)
            serializer.save()
    elif item.request_type == "manual_enrollment":
        serializer = AdminCreateManualEnrollmentSerializer(data=payload, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
    else:
        raise ValueError(f"Unsupported approval workflow: {item.request_type}.")


def get_approval_snapshots(item, request):
    """
    Build (current_data, new_data) snapshots for the approval detail modal.

    current_data: full serialized state of the related model (before the change).
    new_data:     only the fields being changed (the proposed payload); None for delete.
    """
    workflow = item.content_payload or {}
    action = workflow.get("workflow_action")
    payload = workflow.get("payload") or {}
    target_id = workflow.get("target_id")

    context = {"request": request} if request is not None else {}

    # Teacher signup: current = pending (inactive) account, new = active account
    if item.request_type == "teacher_signup":
        from apps.authentication.serializers import TeacherProfileSerializer
        from apps.teacher_dashboard.models import TeacherProfile
        profile = TeacherProfile.objects.filter(user_id=item.submitted_by_id).select_related("user").first()
        current = TeacherProfileSerializer(profile, context=context).data if profile else None
        if current is not None:
            current["is_active"] = False
            current["is_verified"] = False
        return current, {"is_active": True, "is_verified": True}

    # Teacher profile update: current = full profile, new = only changed fields
    if item.request_type == "profile":
        from apps.authentication.serializers import TeacherProfileSerializer
        from apps.teacher_dashboard.models import TeacherProfile
        profile = TeacherProfile.objects.filter(user_id=item.submitted_by_id).first()
        current = TeacherProfileSerializer(profile, context=context).data if profile else None
        return current, payload

    # Course create/update/delete
    if item.request_type == "course":
        from apps.courses.models import Course
        from apps.courses.serializers import CourseWriteSerializer
        instance = Course.objects.filter(pk=target_id).first() if target_id else None
        current = CourseWriteSerializer(instance, context=context).data if instance else None
        if action == "create":
            return None, payload
        if action == "delete":
            return current, None
        return current, payload

    # Bundle create/update/delete
    if item.request_type == "bundle":
        from apps.courses.models import Bundle
        from apps.courses.serializers import BundleAdminSerializer
        instance = Bundle.objects.filter(pk=target_id).first() if target_id else None
        current = BundleAdminSerializer(instance, context=context).data if instance else None
        if action == "create":
            return None, payload
        if action == "delete":
            return current, None
        return current, payload

    # Manual enrollment: current = existing enrollment for (user, course), new = proposed
    if item.request_type == "manual_enrollment":
        from apps.payments.models import CourseEnrollment
        enrollment = None
        user_id, course_id = payload.get("user_id"), payload.get("course_id")
        if user_id and course_id:
            enrollment = (
                CourseEnrollment.objects.filter(user_id=user_id, course_id=course_id)
                .select_related("user", "course")
                .first()
            )
        if enrollment:
            current = {
                "id": enrollment.id,
                "user_id": enrollment.user_id,
                "user_name": enrollment.user.get_full_name() or enrollment.user.email,
                "user_email": enrollment.user.email,
                "course_id": enrollment.course_id,
                "course_name": enrollment.course.name,
                "status": enrollment.status,
                "granted_at": enrollment.granted_at,
                "updated_at": enrollment.updated_at,
            }
        else:
            current = None
        return current, payload

    # Legacy/other approvals: fall back to payload snapshots
    if action == "create":
        return None, payload
    if action == "delete":
        return None, None
    return None, payload

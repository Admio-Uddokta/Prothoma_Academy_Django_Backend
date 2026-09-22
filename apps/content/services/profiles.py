from apps.content.models import UserRole
from django.db import IntegrityError


def ensure_profile(user, default_role=UserRole.STUDENT):
    if user.role == UserRole.TEACHER or default_role == UserRole.TEACHER:
        from apps.teacher_dashboard.models import TeacherProfile

        try:
            profile, _ = TeacherProfile.objects.update_or_create(user=user)
        except IntegrityError:
            profile = TeacherProfile.objects.filter(user=user).first()
            if profile is None:
                raise
        legacy = getattr(user, "legacy_profile", None)
        if legacy:
            profile.full_name = legacy.full_name
            profile.phone_number = legacy.phone_number
            profile.profile_picture = legacy.profile_picture
            profile.teacher_institution = legacy.teacher_institution
            legacy_subject = getattr(legacy, "teacher_subject", "")
            profile.teacher_subject = (
                legacy_subject
                if isinstance(legacy_subject, list)
                else [legacy_subject] if legacy_subject else []
            )
            profile.teacher_experience_years = legacy.teacher_experience_years
            profile.save()
            if legacy.phone_number and not user.phone_number:
                user.phone_number = legacy.phone_number
                user.save(update_fields=["phone_number"])
            try:
                profile.assigned_categories.set(legacy.assigned_categories.all())
            except Exception:
                pass
        if user.role != UserRole.TEACHER:
            user.role = UserRole.TEACHER
            user.save(update_fields=["role"])
        return profile

    from apps.student_dashboard.models import StudentProfile

    try:
        profile, _ = StudentProfile.objects.update_or_create(user=user)
    except IntegrityError:
        profile = StudentProfile.objects.filter(user=user).first()
        if profile is None:
            raise
    legacy = getattr(user, "legacy_profile", None)
    if legacy:
        profile.full_name = legacy.full_name
        profile.phone_number = legacy.phone_number
        profile.profile_picture = legacy.profile_picture
        profile.student_institution = legacy.student_institution
        profile.student_level = legacy.student_level
        profile.save()
        if legacy.phone_number and not user.phone_number:
            user.phone_number = legacy.phone_number
            user.save(update_fields=["phone_number"])
    if user.role != UserRole.STUDENT:
        user.role = UserRole.STUDENT
        user.save(update_fields=["role"])
    return profile

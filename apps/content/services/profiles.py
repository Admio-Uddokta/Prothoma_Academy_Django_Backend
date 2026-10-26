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
    if user.role != UserRole.STUDENT:
        user.role = UserRole.STUDENT
        user.save(update_fields=["role"])
    return profile

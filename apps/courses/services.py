from apps.courses.models import Course
from apps.lessons.models import Module
from apps.payments.models import CourseEnrollment, EnrollmentStatus


def has_course_access(user, course):
    if not user or not user.is_authenticated:
        return False
    if user.is_staff or user.is_superuser:
        return True
    return CourseEnrollment.objects.filter(
        user=user, course=course, status=EnrollmentStatus.ACTIVE
    ).exists()


def get_module_access(user, module):
    """Return the access state for a module in the learning flow.

    The first published module is a public preview. Every later module
    requires an active enrollment; anonymous users must log in first.
    """
    first_module_id = (
        Module.objects.filter(course=module.course, is_published=True)
        .order_by("order", "id")
        .values_list("id", flat=True)
        .first()
    )
    if module.id == first_module_id:
        return {
            "is_accessible": True,
            "status": "public_preview",
            "requires_login": False,
            "requires_purchase": False,
        }

    if not user or not user.is_authenticated:
        return {
            "is_accessible": False,
            "status": "login_required",
            "requires_login": True,
            "requires_purchase": False,
        }

    if has_course_access(user, module.course):
        return {
            "is_accessible": True,
            "status": "purchased",
            "requires_login": False,
            "requires_purchase": False,
        }

    return {
        "is_accessible": False,
        "status": "purchase_required",
        "requires_login": False,
        "requires_purchase": True,
    }


def get_owned_course_ids(user):
    if not user or not user.is_authenticated:
        return set()
    if user.is_staff or user.is_superuser:
        return set(Course.objects.values_list("id", flat=True))
    return set(
        CourseEnrollment.objects.filter(user=user, status=EnrollmentStatus.ACTIVE).values_list("course_id", flat=True)
    )


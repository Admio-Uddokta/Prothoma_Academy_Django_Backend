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

    Business Logic:
    - Module browsing: Everyone can see module list/details
    - Content access: Must be logged in
    - First module content: Free after login
    - Other modules content: Requires enrollment

    The first published module is free after login.
    Every later module requires an active enrollment.
    """
    first_module_id = (
        Module.objects.filter(course=module.course, is_published=True)
        .order_by("order", "id")
        .values_list("id", flat=True)
        .first()
    )

    # First module: Free after login
    if module.id == first_module_id:
        if not user or not user.is_authenticated:
            return {
                "is_accessible": False,
                "status": "login_required",
                "requires_login": True,
                "requires_purchase": False,
            }
        return {
            "is_accessible": True,
            "status": "free_preview",
            "requires_login": False,
            "requires_purchase": False,
        }

    # Other modules: Requires login first
    if not user or not user.is_authenticated:
        return {
            "is_accessible": False,
            "status": "login_required",
            "requires_login": True,
            "requires_purchase": False,
        }

    # Check if user has purchased
    if has_course_access(user, module.course):
        return {
            "is_accessible": True,
            "status": "purchased",
            "requires_login": False,
            "requires_purchase": False,
        }

    # Logged in but not purchased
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


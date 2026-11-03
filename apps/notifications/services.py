from typing import Iterable, Optional, Union
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import transaction

from apps.authentication.models import UserRole
from apps.notifications.models import (
    Announcement,
    Notification,
    NotificationCategory,
    TargetAudience,
)

User = get_user_model()


def create_notification(
    user: Union[User, int],
    title: str,
    message: str,
    category: str = NotificationCategory.SYSTEM,
    notification_type: str = "system",
    related_object=None,
    announcement: Optional[Announcement] = None,
) -> Notification:
    """
    Reusable helper function to create a single notification for any user (Student, Teacher, Manager, Admin).
    Use this anywhere in the codebase to avoid duplicate notification creation logic.

    Example:
        create_notification(
            user=student,
            title="Enrollment confirmed",
            message="Your payment is confirmed. Start your first lesson from the dashboard.",
            category=NotificationCategory.PAYMENT,
            notification_type="payment_confirmation",
            related_object=enrollment,
        )
    """
    if isinstance(user, (int, str)):
        user = User.objects.get(pk=user)

    content_type = None
    object_id = None
    if related_object is not None and hasattr(related_object, "pk"):
        content_type = ContentType.objects.get_for_model(related_object)
        object_id = related_object.pk

    return Notification.objects.create(
        user=user,
        title=title,
        message=message,
        category=category,
        notification_type=notification_type,
        content_type=content_type,
        object_id=object_id,
        announcement=announcement,
    )


def create_bulk_notifications(
    users: Iterable[Union[User, int]],
    title: str,
    message: str,
    category: str = NotificationCategory.SYSTEM,
    notification_type: str = "system",
    related_object=None,
    announcement: Optional[Announcement] = None,
    batch_size: int = 500,
) -> int:
    """
    High-performance bulk notification dispatcher using bulk_create.
    Returns the count of created notifications.
    """
    content_type = None
    object_id = None
    if related_object is not None and hasattr(related_object, "pk"):
        content_type = ContentType.objects.get_for_model(related_object)
        object_id = related_object.pk

    user_ids = []
    for u in users:
        uid = u.pk if hasattr(u, "pk") else u
        if uid:
            user_ids.append(uid)

    if not user_ids:
        return 0

    notifications_to_create = [
        Notification(
            user_id=uid,
            title=title,
            message=message,
            category=category,
            notification_type=notification_type,
            content_type=content_type,
            object_id=object_id,
            announcement=announcement,
        )
        for uid in set(user_ids)
    ]

    created = Notification.objects.bulk_create(notifications_to_create, batch_size=batch_size)
    return len(created)


def notify_role(
    role: str,
    title: str,
    message: str,
    category: str = NotificationCategory.SYSTEM,
    notification_type: str = "system",
    related_object=None,
    announcement: Optional[Announcement] = None,
) -> int:
    """
    Sends notification to all active users with the specified role.
    """
    users = User.objects.filter(role=role, is_active=True).values_list("id", flat=True)
    return create_bulk_notifications(
        users=users,
        title=title,
        message=message,
        category=category,
        notification_type=notification_type,
        related_object=related_object,
        announcement=announcement,
    )


def notify_admins(
    title: str,
    message: str,
    category: str = NotificationCategory.SYSTEM,
    notification_type: str = "admin_alert",
    related_object=None,
    include_managers: bool = True,
) -> int:
    """
    Convenience helper to send alerts to all Admins & Super Admins (and optionally Managers).
    Useful when a student submits payment, asks for support, or submits an assessment for review.
    """
    roles = [UserRole.SUPER_ADMIN, UserRole.ADMIN]
    if include_managers:
        roles.append(UserRole.MANAGER)

    admin_ids = User.objects.filter(role__in=roles, is_active=True).values_list("id", flat=True)
    return create_bulk_notifications(
        users=admin_ids,
        title=title,
        message=message,
        category=category,
        notification_type=notification_type,
        related_object=related_object,
    )


def broadcast_announcement(announcement: Announcement) -> int:
    """
    Dispatches notifications to all targeted users for an announcement.
    Matches Figma audience rules:
      - 'all': All active users
      - 'students': All active students
      - 'teachers': All active teachers
      - 'managers': All active managers
      - 'admins': All active admins and super admins
    """
    query = User.objects.filter(is_active=True)

    if announcement.send_to == TargetAudience.STUDENTS:
        query = query.filter(role=UserRole.STUDENT)
    elif announcement.send_to == TargetAudience.TEACHERS:
        query = query.filter(role=UserRole.TEACHER)
    elif announcement.send_to == TargetAudience.MANAGERS:
        query = query.filter(role=UserRole.MANAGER)
    elif announcement.send_to == TargetAudience.ADMINS:
        query = query.filter(role__in=[UserRole.ADMIN, UserRole.SUPER_ADMIN])
    # 'all' targets everyone

    user_ids = query.values_list("id", flat=True)

    return create_bulk_notifications(
        users=user_ids,
        title=announcement.title,
        message=announcement.description,
        category=announcement.category or NotificationCategory.ANNOUNCEMENT,
        notification_type="announcement",
        announcement=announcement,
    )


def create_announcement_and_broadcast(
    created_by,
    send_to: str,
    category: str,
    title: str,
    description: str,
) -> tuple[Announcement, int]:
    """
    Atomically creates an announcement and fans out notifications to target recipients.
    """
    with transaction.atomic():
        announcement = Announcement.objects.create(
            created_by=created_by,
            send_to=send_to,
            category=category,
            title=title,
            description=description,
        )
        notified_count = broadcast_announcement(announcement)

    return announcement, notified_count


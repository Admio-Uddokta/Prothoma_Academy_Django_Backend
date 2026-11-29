"""Automatic cleanup of orphaned local media files on update, deletion, and approval rejection."""

import logging
from pathlib import Path

from django.apps import apps
from django.core.files.storage import default_storage
from django.db import models, transaction
from django.db.models.signals import post_delete, post_save, pre_save

logger = logging.getLogger(__name__)

STAGED_UPLOAD_PREFIXES = (
    "course_covers/",
    "staged_approvals/",
    "bundle_covers/",
    "profile_pictures/",
)

_SIGNALS_REGISTERED = False


def is_local_storage_path(value) -> bool:
    """Return True if value looks like a safe relative storage path rather than a URL."""
    if not isinstance(value, str):
        return False
    cleaned = value.strip()
    if not cleaned:
        return False
    lowered = cleaned.lower()
    if lowered.startswith(("http://", "https://", "data:", "blob:", "//")):
        return False
    if cleaned.startswith(("/", "\\")) or ".." in Path(cleaned).parts:
        return False
    return True


def _normalize_field_value(value) -> str:
    if not value:
        return ""
    if hasattr(value, "name"):
        return (value.name or "").strip()
    if isinstance(value, str):
        return value.strip()
    return ""


def get_model_file_fields(model) -> list[models.FileField]:
    """Return concrete FileField / ImageField instances declared on a model."""
    return [
        field
        for field in model._meta.concrete_fields
        if isinstance(field, models.FileField)
    ]


def extract_staged_media_paths(content_payload) -> set[str]:
    """Extract staged local file paths from an ApprovalRequest content_payload dict."""
    if not isinstance(content_payload, dict):
        return set()
    payload = content_payload.get("payload")
    if not isinstance(payload, dict):
        return set()

    found: set[str] = set()

    def _walk(node):
        if isinstance(node, dict):
            for val in node.values():
                _walk(val)
        elif isinstance(node, (list, tuple)):
            for item in node:
                _walk(item)
        elif is_local_storage_path(node):
            cleaned = node.strip()
            if cleaned.startswith(STAGED_UPLOAD_PREFIXES):
                found.add(cleaned)

    _walk(payload)
    return found


def _same_storage_backend(storage_a, storage_b) -> bool:
    if storage_a is storage_b:
        return True
    loc_a = getattr(storage_a, "location", None)
    loc_b = getattr(storage_b, "location", None)
    if loc_a is not None or loc_b is not None:
        return loc_a == loc_b and type(storage_a) is type(storage_b)
    return type(storage_a) is type(storage_b)


def is_media_path_referenced(path: str, storage=None) -> bool:
    """Return True if any live DB record or PENDING ApprovalRequest still references path."""
    if not is_local_storage_path(path):
        return True

    target_storage = storage or default_storage

    for model in apps.get_models():
        file_fields = get_model_file_fields(model)
        if not file_fields:
            continue
        matching_fields = [
            field
            for field in file_fields
            if _same_storage_backend(field.storage, target_storage)
        ]
        if not matching_fields:
            continue

        query = models.Q()
        for field in matching_fields:
            query |= models.Q(**{field.name: path})
        if model._default_manager.filter(query).exists():
            return True

    try:
        ApprovalRequest = apps.get_model("operations", "ApprovalRequest")
    except LookupError:
        ApprovalRequest = None

    if ApprovalRequest is not None:
        pending_payloads = ApprovalRequest.objects.filter(
            status=ApprovalRequest.ApprovalStatus.PENDING
        ).values_list("content_payload", flat=True)
        for content_payload in pending_payloads:
            if path in extract_staged_media_paths(content_payload):
                return True

    return False


def delete_media_if_unused(path: str, storage=None) -> bool:
    """Delete a local storage file if nothing in DB or pending approvals references it."""
    cleaned = (path or "").strip()
    if not is_local_storage_path(cleaned):
        return False

    target_storage = storage or default_storage
    if is_media_path_referenced(cleaned, storage=target_storage):
        return False

    try:
        if target_storage.exists(cleaned):
            target_storage.delete(cleaned)
            return True
    except OSError as exc:
        logger.warning("Failed to delete orphaned media file %s: %s", cleaned, exc)
    return False


def schedule_media_cleanup(paths, storage=None, using=None) -> None:
    """Schedule unused media deletion after the current database transaction commits."""
    unique_paths = []
    seen = set()
    for raw_path in paths or ():
        cleaned = (raw_path or "").strip()
        if is_local_storage_path(cleaned) and cleaned not in seen:
            seen.add(cleaned)
            unique_paths.append(cleaned)

    if not unique_paths:
        return

    target_storage = storage or default_storage

    def _cleanup():
        for file_path in unique_paths:
            delete_media_if_unused(file_path, storage=target_storage)

    transaction.on_commit(_cleanup, using=using)


def _on_model_pre_save(sender, instance, raw=False, using=None, update_fields=None, **kwargs):
    if raw or not instance.pk:
        return

    if sender._meta.app_label == "operations" and sender.__name__ == "ApprovalRequest":
        prev = (
            sender._default_manager.using(using)
            .filter(pk=instance.pk)
            .values("status", "content_payload")
            .first()
        )
        if prev is not None:
            instance._prev_approval_state = prev
        return

    file_fields = get_model_file_fields(sender)
    if not file_fields:
        return

    if update_fields is not None:
        update_set = set(update_fields)
        file_fields = [
            f for f in file_fields if f.name in update_set or f.attname in update_set
        ]
        if not file_fields:
            return

    field_names = [f.attname for f in file_fields]
    db_values = (
        sender._default_manager.using(using)
        .filter(pk=instance.pk)
        .values(*field_names)
        .first()
    )
    if not db_values:
        return

    old_entries = []
    for field in file_fields:
        old_name = _normalize_field_value(db_values.get(field.attname))
        if old_name:
            old_entries.append((field, old_name))

    if old_entries:
        instance._pending_old_media = old_entries


def _on_model_post_save(sender, instance, created=False, raw=False, using=None, **kwargs):
    if raw:
        return

    if sender._meta.app_label == "operations" and sender.__name__ == "ApprovalRequest":
        prev = getattr(instance, "_prev_approval_state", None)
        if hasattr(instance, "_prev_approval_state"):
            delattr(instance, "_prev_approval_state")
        if not created and prev is not None:
            was_pending = prev.get("status") == sender.ApprovalStatus.PENDING
            is_finalized = instance.status in (
                sender.ApprovalStatus.REJECTED,
                sender.ApprovalStatus.APPROVED,
            )
            if was_pending and is_finalized:
                staged_paths = extract_staged_media_paths(prev.get("content_payload"))
                staged_paths |= extract_staged_media_paths(instance.content_payload)
                schedule_media_cleanup(staged_paths, using=using)
        return

    old_entries = getattr(instance, "_pending_old_media", None)
    if hasattr(instance, "_pending_old_media"):
        delattr(instance, "_pending_old_media")

    if created or not old_entries:
        return

    for field, old_name in old_entries:
        new_name = _normalize_field_value(getattr(instance, field.name, None))
        if old_name and old_name != new_name:
            schedule_media_cleanup([old_name], storage=field.storage, using=using)


def _on_model_post_delete(sender, instance, using=None, **kwargs):
    if sender._meta.app_label == "operations" and sender.__name__ == "ApprovalRequest":
        staged_paths = extract_staged_media_paths(getattr(instance, "content_payload", None))
        schedule_media_cleanup(staged_paths, using=using)
        return

    file_fields = get_model_file_fields(sender)
    if not file_fields:
        return

    by_storage: dict[int, tuple[object, list[str]]] = {}
    for field in file_fields:
        file_name = _normalize_field_value(getattr(instance, field.name, None))
        if is_local_storage_path(file_name):
            key = id(field.storage)
            if key not in by_storage:
                by_storage[key] = (field.storage, [])
            by_storage[key][1].append(file_name)

    for storage_obj, paths in by_storage.values():
        schedule_media_cleanup(paths, storage=storage_obj, using=using)


def register_media_cleanup_signals() -> None:
    """Connect media cleanup signals once for all models."""
    global _SIGNALS_REGISTERED
    if _SIGNALS_REGISTERED:
        return

    pre_save.connect(_on_model_pre_save, dispatch_uid="project.media_cleanup.pre_save")
    post_save.connect(_on_model_post_save, dispatch_uid="project.media_cleanup.post_save")
    post_delete.connect(_on_model_post_delete, dispatch_uid="project.media_cleanup.post_delete")
    _SIGNALS_REGISTERED = True

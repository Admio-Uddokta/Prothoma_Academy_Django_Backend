"""
Re-export device session & OTP views from apps.operations.views for backward compatibility.
The authoritative implementation now lives in apps.operations.
"""
from apps.operations.views import (
    AdminDeviceSessionListView,
    AdminDeviceSessionDetailView,
    AdminDeviceSessionRevokeView,
    AdminOTPListView,
)

__all__ = [
    "AdminDeviceSessionListView",
    "AdminDeviceSessionDetailView",
    "AdminDeviceSessionRevokeView",
    "AdminOTPListView",
]

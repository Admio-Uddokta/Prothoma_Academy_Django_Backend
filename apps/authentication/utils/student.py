"""
Student authentication utility shims (backward compatibility).
Core logic has moved to apps.authentication.services.
"""
from apps.authentication.services.session_service import issue_student_session as _student_issue_session_login

__all__ = ["_student_issue_session_login"]

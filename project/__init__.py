"""
project/__init__.py

Compatibility patches and project initialization.
"""

import inspect

# ------------------------------------------------------------------------------
# Django 6.1+ / django-unfold compatibility patch:
# In Django 6.1+, InclusionAdminNode.__init__ added 'name' as the first positional
# argument after 'self': (self, name, parser, token, func, template_name, takes_context=True).
# Third-party admin packages (like django-unfold) call it using the Django <= 6.0
# signature: (self, parser, token, func=..., template_name=...).
# This patch detects when 'name' is missing and injects the tag name dynamically.
# ------------------------------------------------------------------------------
try:
    from django.contrib.admin.templatetags.base import InclusionAdminNode
    from django.template.base import Parser

    sig = inspect.signature(InclusionAdminNode.__init__)
    params = list(sig.parameters.keys())
    if len(params) > 1 and params[1] == "name":
        _orig_inclusion_admin_node_init = InclusionAdminNode.__init__

        def _compat_inclusion_admin_node_init(self, *args, **kwargs):
            if args and isinstance(args[0], Parser):
                func = kwargs.get("func") or (args[2] if len(args) > 2 else None)
                tag_name = getattr(func, "__name__", "admin_tag")
                return _orig_inclusion_admin_node_init(self, tag_name, *args, **kwargs)
            return _orig_inclusion_admin_node_init(self, *args, **kwargs)

        InclusionAdminNode.__init__ = _compat_inclusion_admin_node_init
except Exception:
    pass


"""Project package initialization and Unfold compatibility."""

import inspect

try:
    from django.contrib.admin.templatetags.base import InclusionAdminNode
    from django.template.base import Parser

    parameters = list(inspect.signature(InclusionAdminNode.__init__).parameters)
    if len(parameters) > 1 and parameters[1] == "name":
        original_init = InclusionAdminNode.__init__

        def compatible_init(self, *args, **kwargs):
            if args and isinstance(args[0], Parser):
                func = kwargs.get("func") or (args[2] if len(args) > 2 else None)
                return original_init(self, getattr(func, "__name__", "admin_tag"), *args, **kwargs)
            return original_init(self, *args, **kwargs)

        InclusionAdminNode.__init__ = compatible_init
except Exception:
    pass


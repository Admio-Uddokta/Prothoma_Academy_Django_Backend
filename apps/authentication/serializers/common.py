from apps.authentication.utils.phone_number_validate import normalize_phone_number


class _PhoneMixin:
    @staticmethod
    def _is_phone(value: str) -> bool:
        try:
            normalize_phone_number(value)
            return True
        except ValueError:
            return False


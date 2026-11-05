class _PhoneMixin:
    @staticmethod
    def _is_phone(value: str) -> bool:
        normalized = value.replace(" ", "").replace("-", "")
        if normalized.startswith("+"):
            normalized = normalized[1:]
        return normalized.isdigit() and 10 <= len(normalized) <= 15


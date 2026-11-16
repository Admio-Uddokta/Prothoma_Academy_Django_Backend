def normalize_phone_number(value):
    """Normalize and validate a phone number (10–15 digits, optional leading +)."""
    normalized = str(value or "").strip().replace(" ", "").replace("-", "")
    digits = normalized[1:] if normalized.startswith("+") else normalized

    if not digits.isdigit() or not 10 <= len(digits) <= 15:
        raise ValueError("Enter a valid phone number (10 to 15 digits).")

    return normalized

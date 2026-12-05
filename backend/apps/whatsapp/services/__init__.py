def mask_phone(wa_id) -> str:
    """Mask a WhatsApp id for logs and the panel, e.g. 5585912341234 -> +55 85 9....-1234.

    Brazilian numbers (55 + DDD + 8 or 9 digits) keep country, area code, first digit and the
    last four digits. Anything else shows at most the last four digits, or nothing.
    """
    digits = wa_id if isinstance(wa_id, str) and wa_id.isascii() and wa_id.isdigit() else ""
    if len(digits) in (12, 13) and digits.startswith("55"):
        return f"+55 {digits[2:4]} {digits[4]}....-{digits[-4:]}"
    if len(digits) >= 8:
        return f"....{digits[-4:]}"
    return "...."

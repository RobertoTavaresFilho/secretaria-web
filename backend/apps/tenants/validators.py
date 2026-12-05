import re
from zoneinfo import available_timezones

from django.core.exceptions import ValidationError


def _check_digit(digits, weights):
    total = sum(int(d) * w for d, w in zip(digits, weights, strict=True))
    rest = total % 11
    return 0 if rest < 2 else 11 - rest


def normalize_cnpj(value: str) -> str:
    """Return the 14 CNPJ digits (mask accepted) or raise ValidationError; "" stays ""."""
    digits = re.sub(r"\D", "", value or "")
    if not digits:
        return ""
    if len(digits) != 14 or len(set(digits)) == 1:
        raise ValidationError("CNPJ inválido.")
    first = _check_digit(digits[:12], (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2))
    second = _check_digit(digits[:13], (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2))
    if digits[12:] != f"{first}{second}":
        raise ValidationError("CNPJ inválido.")
    return digits


def validate_timezone(value: str) -> None:
    if value not in available_timezones():
        raise ValidationError("Fuso horário inválido.")

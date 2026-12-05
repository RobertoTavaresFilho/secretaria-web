"""Encryption of the WhatsApp access token at rest (MultiFernet, keys from settings)."""
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings

INVALID_TOKEN_MESSAGE = "Token inválido ou chave ausente."


def _fernet() -> MultiFernet:
    keys = list(settings.WHATSAPP_TOKEN_KEYS)
    if not keys:
        raise ValueError(INVALID_TOKEN_MESSAGE)
    try:
        return MultiFernet([Fernet(key) for key in keys])
    except (ValueError, TypeError) as error:
        raise ValueError(INVALID_TOKEN_MESSAGE) from error


def encrypt_token(token: str) -> str:
    return _fernet().encrypt(token.encode()).decode()


def decrypt_token(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as error:
        raise ValueError(INVALID_TOKEN_MESSAGE) from error

import pytest
from cryptography.fernet import Fernet

from apps.whatsapp.crypto import decrypt_token, encrypt_token


def test_token_round_trip_and_ciphertext_hides_token():
    encrypted = encrypt_token("EAAG-secret")

    assert "EAAG" not in encrypted
    assert decrypt_token(encrypted) == "EAAG-secret"


def test_rotation_old_key_still_decrypts(settings):
    key_a, key_b = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    settings.WHATSAPP_TOKEN_KEYS = [key_a]
    encrypted = encrypt_token("EAAG-secret")

    settings.WHATSAPP_TOKEN_KEYS = [key_b, key_a]

    assert decrypt_token(encrypted) == "EAAG-secret"
    assert decrypt_token(encrypt_token("novo")) == "novo"


def test_wrong_key_raises_value_error(settings):
    encrypted = encrypt_token("EAAG-secret")
    settings.WHATSAPP_TOKEN_KEYS = [Fernet.generate_key().decode()]

    with pytest.raises(ValueError, match="Token inválido ou chave ausente."):
        decrypt_token(encrypted)


def test_missing_keys_raise_value_error(settings):
    encrypted = encrypt_token("EAAG-secret")
    settings.WHATSAPP_TOKEN_KEYS = []

    with pytest.raises(ValueError, match="Token inválido ou chave ausente."):
        decrypt_token(encrypted)

import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app, has_app_context

from config import Config
from errors import ApiError

PREFIX = "enc:v2:"
LEGACY_PREFIX = "enc:v1:"
PREFIXES = (PREFIX, LEGACY_PREFIX)


def _setting(name):
    if has_app_context():
        return current_app.config[name]
    return getattr(Config, name)


def _key_bytes(key):
    if isinstance(key, str):
        return key.encode("ascii")
    return key


def _cipher_keys():
    configured = _setting("FACE_ENCRYPTION_KEY")
    current_key = _key_bytes(configured) if configured else base64.urlsafe_b64encode(
        hashlib.sha256(str(_setting("SECRET_KEY")).encode("utf-8")).digest()
    )
    keys = [current_key]
    previous = _setting("FACE_ENCRYPTION_KEY_PREVIOUS")
    if previous:
        keys.append(_key_bytes(previous))
    unique_keys = list(dict.fromkeys(keys))
    return [Fernet(key) for key in unique_keys]


def encrypt_encoding(values):
    payload = json.dumps(list(values), separators=(",", ":")).encode("utf-8")
    return PREFIX + _cipher_keys()[0].encrypt(payload).decode("ascii")


def decrypt_encoding(stored):
    if isinstance(stored, (list, tuple)):
        return list(stored)
    if not isinstance(stored, str) or not stored:
        raise ApiError("Stored face template is invalid.", 500, "ENCRYPTION_ERROR")

    token = stored
    encrypted = False
    for prefix in PREFIXES:
        if stored.startswith(prefix):
            token = stored[len(prefix):]
            encrypted = True
            break

    if not encrypted:
        try:
            return json.loads(stored)
        except ValueError as error:
            raise ApiError("Stored face template is invalid.", 500, "ENCRYPTION_ERROR") from error

    for cipher in _cipher_keys():
        try:
            payload = cipher.decrypt(token.encode("ascii")).decode("utf-8")
            return json.loads(payload)
        except (InvalidToken, ValueError):
            continue
    raise ApiError(
        "Stored face template could not be decrypted. Check FACE_ENCRYPTION_KEY.",
        500,
        "ENCRYPTION_ERROR",
    )


def reencrypt_encoding(stored):
    return encrypt_encoding(decrypt_encoding(stored))

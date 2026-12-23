"""Web Push payload encryption (RFC 8291) and VAPID signing (RFC 8292).

No push library ships with the app: both standards are a fixed recipe over
primitives the project already carries — ``cryptography`` for the ECDH
exchange, the two HKDF derivations and AES-128-GCM, PyJWT for the ES256 token.
Nothing here invents a cipher; the order of the steps is the norm's own.

:func:`seal` is pinned byte for byte to the test vector published in RFC 8291
section 5 (see ``tests/test_push_crypto.py``), which is what makes a derivation
slip impossible to miss.
"""
import base64
import binascii
import secrets
import time
from urllib.parse import urlsplit

import jwt
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
    load_pem_private_key,
)

from constants.push import RECORD_SIZE, VAPID_TOKEN_TTL_SECONDS

# RFC 8291 section 3.4 — the strings the derivations are keyed with.
_IKM_INFO_PREFIX = b"WebPush: info\x00"
_CEK_INFO = b"Content-Encoding: aes128gcm\x00"
_NONCE_INFO = b"Content-Encoding: nonce\x00"
# An uncompressed P-256 point: the 0x04 marker plus both 32-byte coordinates.
_RAW_PUBLIC_KEY_BYTES = 65
# RFC 8291 section 3.2 — the shared secret a browser hands over is 16 octets.
_AUTH_SECRET_BYTES = 16


class InvalidSubscription(ValueError):
    """The device's keys cannot be read, so nothing can be sent to it."""


def b64url_decode(raw: str) -> bytes:
    """Decode unpadded base64url, the form every Web Push value travels in."""
    return base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))


def b64url_encode(raw: bytes) -> str:
    """Encode to unpadded base64url."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _raw_public(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def generate_key_pair() -> tuple[str, str]:
    """A fresh P-256 pair: the private half as PEM, the public half as base64url.

    The public half is what a browser is handed to subscribe; the private half
    signs every send and never leaves the server.
    """
    # The curve Web Push imposes (RFC 8292).
    private = ec.generate_private_key(ec.SECP256R1())  # nosemgrep: python.cryptography.security.insufficient-ec-key-size.insufficient-ec-key-size
    pem = private.private_bytes(
        Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()
    ).decode("ascii")
    return pem, b64url_encode(_raw_public(private))


def seal(
    plaintext: bytes,
    *,
    ua_public: bytes,
    auth_secret: bytes,
    salt: bytes,
    sender: ec.EllipticCurvePrivateKey,
) -> bytes:
    """The aes128gcm body for one record, from fixed inputs.

    Split out from :func:`encrypt_payload` so the salt and the ephemeral key can
    be the norm's own in the test, and random everywhere else.
    """
    receiver = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    sender_public = _raw_public(sender)

    shared = sender.exchange(ec.ECDH(), receiver)
    ikm = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=auth_secret,
        info=_IKM_INFO_PREFIX + ua_public + sender_public,
    ).derive(shared)
    cek = HKDF(algorithm=hashes.SHA256(), length=16, salt=salt, info=_CEK_INFO).derive(ikm)
    nonce = HKDF(algorithm=hashes.SHA256(), length=12, salt=salt, info=_NONCE_INFO).derive(ikm)

    # 0x02 closes the one and only record (RFC 8188 section 2).
    ciphertext = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)
    header = (
        salt
        + RECORD_SIZE.to_bytes(4, "big")
        + bytes([len(sender_public)])
        + sender_public
    )
    return header + ciphertext


def encrypt_payload(plaintext: bytes, *, p256dh: str, auth: str) -> bytes:
    """Encrypt ``plaintext`` for the device described by its two browser keys.

    Raises :class:`InvalidSubscription` when either key is unreadable — the
    values come from a browser, so a forged or truncated one must not surface
    as a stray decoding error from deep inside the send path.
    """
    try:
        ua_public = b64url_decode(p256dh)
        auth_secret = b64url_decode(auth)
    except (binascii.Error, ValueError) as exc:
        raise InvalidSubscription("keys_not_base64url") from exc
    if len(ua_public) != _RAW_PUBLIC_KEY_BYTES:
        raise InvalidSubscription("public_key_length")
    if len(auth_secret) != _AUTH_SECRET_BYTES:
        # Any length derives a key, but one the browser cannot reproduce: the
        # message would leave and never be read. Refused here instead.
        raise InvalidSubscription("auth_secret_length")
    try:
        return seal(
            plaintext,
            ua_public=ua_public,
            auth_secret=auth_secret,
            salt=secrets.token_bytes(16),
            # The curve Web Push imposes (RFC 8291).
            sender=ec.generate_private_key(ec.SECP256R1()),  # nosemgrep: python.cryptography.security.insufficient-ec-key-size.insufficient-ec-key-size
        )
    except ValueError as exc:
        # from_encoded_point refuses a point that is not on the curve.
        raise InvalidSubscription("public_key_not_on_curve") from exc



def vapid_authorization(endpoint: str, *, private_pem: str, public_raw: str, subject: str) -> str:
    """The ``Authorization`` header proving this server sent the message.

    The token is bound to the push service's origin (``aud``) and expires, so it
    cannot be replayed against another service.
    """
    parts = urlsplit(endpoint)
    claims = {
        "aud": f"{parts.scheme}://{parts.netloc}",
        "exp": int(time.time()) + VAPID_TOKEN_TTL_SECONDS,
        "sub": subject,
    }
    private = load_pem_private_key(private_pem.encode("ascii"), password=None)
    token = jwt.encode(claims, private, algorithm="ES256")
    return f"vapid t={token}, k={public_raw}"

"""Push encryption and signing, pinned to the norms' own published example.

The vector below is the one printed in RFC 8291 section 5: same plaintext, same
keys, same salt, and the body every compliant sender must produce. A slip in any
derivation changes the bytes, so this single assertion covers the whole recipe.
"""
import time

import jwt
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
    load_pem_private_key,
)

from constants.push import MAX_PAYLOAD_BYTES, RECORD_SIZE
from services.portal.push import (
    InvalidSubscription,
    b64url_decode,
    b64url_encode,
    encrypt_payload,
    generate_key_pair,
    seal,
    vapid_authorization,
)

# RFC 8291 section 5 — "Push Message Encryption Example".
RFC_PLAINTEXT = b"When I grow up, I want to be a watermelon"
RFC_AUTH_SECRET = "BTBZMqHH6r4Tts7J_aSIgg"
RFC_UA_PRIVATE = "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94"
RFC_UA_PUBLIC = (
    "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcx"
    "aOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
)
RFC_AS_PRIVATE = "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"
RFC_SALT = "DGv6ra1nlYgDCS1FRnbzlw"
RFC_BODY = (
    "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml"
    "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT"
    "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
)


def _private_from_b64(raw: str) -> ec.EllipticCurvePrivateKey:
    return ec.derive_private_key(int.from_bytes(b64url_decode(raw), "big"), ec.SECP256R1())


def _open_as_browser(body: bytes, *, ua_private: str, auth_secret: str) -> bytes:
    """Undo one aes128gcm record, the way a browser does on receipt."""
    salt, rs_and_len, rest = body[:16], body[16:21], body[21:]
    key_length = rs_and_len[4]
    sender_public, ciphertext = rest[:key_length], rest[key_length:]

    receiver = _private_from_b64(ua_private)
    ua_public = receiver.public_key().public_bytes(
        Encoding.X962, PublicFormat.UncompressedPoint
    )
    shared = receiver.exchange(
        ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender_public)
    )
    ikm = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b64url_decode(auth_secret),
        info=b"WebPush: info\x00" + ua_public + sender_public,
    ).derive(shared)
    cek = HKDF(
        algorithm=hashes.SHA256(), length=16, salt=salt, info=b"Content-Encoding: aes128gcm\x00"
    ).derive(ikm)
    nonce = HKDF(
        algorithm=hashes.SHA256(), length=12, salt=salt, info=b"Content-Encoding: nonce\x00"
    ).derive(ikm)
    return AESGCM(cek).decrypt(nonce, ciphertext, None).rstrip(b"\x02")


def test_seal_matches_the_published_vector_of_rfc_8291():
    body = seal(
        RFC_PLAINTEXT,
        ua_public=b64url_decode(RFC_UA_PUBLIC),
        auth_secret=b64url_decode(RFC_AUTH_SECRET),
        salt=b64url_decode(RFC_SALT),
        sender=_private_from_b64(RFC_AS_PRIVATE),
    )
    assert b64url_encode(body) == RFC_BODY


def test_the_published_vector_reads_back_as_a_browser_would():
    opened = _open_as_browser(
        b64url_decode(RFC_BODY), ua_private=RFC_UA_PRIVATE, auth_secret=RFC_AUTH_SECRET
    )
    assert opened == RFC_PLAINTEXT


def test_a_fresh_message_reads_back_on_the_device_it_was_sealed_for():
    device = ec.generate_private_key(ec.SECP256R1())
    p256dh = b64url_encode(
        device.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    )
    auth = b64url_encode(b"0123456789abcdef")

    body = encrypt_payload(b'{"title":"Test Movie"}', p256dh=p256dh, auth=auth)

    private_b64 = b64url_encode(device.private_numbers().private_value.to_bytes(32, "big"))
    assert _open_as_browser(body, ua_private=private_b64, auth_secret=auth) == b'{"title":"Test Movie"}'


def test_two_messages_never_reuse_the_same_salt():
    device = ec.generate_private_key(ec.SECP256R1())
    p256dh = b64url_encode(
        device.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    )
    auth = b64url_encode(b"0123456789abcdef")

    first = encrypt_payload(b"same", p256dh=p256dh, auth=auth)
    second = encrypt_payload(b"same", p256dh=p256dh, auth=auth)

    assert first[:16] != second[:16]
    assert first != second


@pytest.mark.parametrize(
    ("p256dh", "reason"),
    [
        ("not base64url at all!!", "keys_not_base64url"),
        (b64url_encode(b"too short"), "public_key_length"),
        (b64url_encode(b"\x04" + b"\x01" * 64), "public_key_not_on_curve"),
    ],
)
def test_a_forged_device_key_is_refused_with_its_reason(p256dh, reason):
    with pytest.raises(InvalidSubscription) as caught:
        encrypt_payload(b"hello", p256dh=p256dh, auth=b64url_encode(b"0123456789abcdef"))
    assert str(caught.value) == reason


def test_a_shared_secret_of_the_wrong_length_is_refused():
    device = ec.generate_private_key(ec.SECP256R1())
    p256dh = b64url_encode(
        device.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    )

    with pytest.raises(InvalidSubscription) as caught:
        encrypt_payload(b"hello", p256dh=p256dh, auth=b64url_encode(b"short"))

    assert str(caught.value) == "auth_secret_length"


def test_generated_pair_is_a_p256_key_and_its_public_half_is_65_bytes():
    private_pem, public_raw = generate_key_pair()
    reloaded = load_pem_private_key(private_pem.encode("ascii"), password=None)

    assert isinstance(reloaded.curve, ec.SECP256R1)
    assert len(b64url_decode(public_raw)) == 65
    assert b64url_encode(
        reloaded.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    ) == public_raw


def test_the_signature_names_the_push_service_and_expires_within_a_day():
    private_pem, public_raw = generate_key_pair()

    header = vapid_authorization(
        "https://push.example.net/push/abc123",
        private_pem=private_pem,
        public_raw=public_raw,
        subject="mailto:admin@example.invalid",
    )

    assert header.startswith("vapid t=")
    assert header.endswith(f", k={public_raw}")
    token = header[len("vapid t="):].split(",", 1)[0]
    claims = jwt.decode(
        token,
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64url_decode(public_raw)),
        algorithms=["ES256"],
        audience="https://push.example.net",
    )
    assert claims["sub"] == "mailto:admin@example.invalid"
    assert 0 < claims["exp"] - int(time.time()) <= 86400


def test_a_token_signed_by_another_key_does_not_verify():
    private_pem, public_raw = generate_key_pair()
    other_pem, _other_public = generate_key_pair()

    header = vapid_authorization(
        "https://push.example.net/push/abc123",
        private_pem=other_pem,
        public_raw=public_raw,
        subject="mailto:admin@example.invalid",
    )

    token = header[len("vapid t="):].split(",", 1)[0]
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(
            token,
            ec.EllipticCurvePublicKey.from_encoded_point(
                ec.SECP256R1(), b64url_decode(public_raw)
            ),
            algorithms=["ES256"],
            audience="https://push.example.net",
        )


def test_a_message_at_the_published_limit_still_fits_in_one_record():
    """The budget of :mod:`constants.push` is what a push service counts.

    The header, the GCM tag and the record delimiter all travel inside the
    record, so a payload of exactly ``MAX_PAYLOAD_BYTES`` must seal to no more
    than ``RECORD_SIZE`` bytes — one byte more and a service may refuse it.
    """
    device = ec.generate_private_key(ec.SECP256R1())
    p256dh = b64url_encode(
        device.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    )

    body = encrypt_payload(
        b"x" * MAX_PAYLOAD_BYTES, p256dh=p256dh, auth=b64url_encode(b"0123456789abcdef")
    )

    assert len(body) == RECORD_SIZE

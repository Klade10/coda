"""Minimal OpenPGP signature check (RFC 4880 / 9580), standard library only.

Supports exactly what yt-dlp uses: a v4 RSA key (primary or subkey) and a
detached v4 binary-document signature made with SHA-256 or SHA-512.
Anything else is rejected. Used to check SHA2-256SUMS.sig before trusting
the checksums in it.
"""

from __future__ import annotations

import base64
import hashlib
import re
from dataclasses import dataclass


class SignatureError(Exception):
    pass


HASHES = {8: "sha256", 10: "sha512"}
# DER DigestInfo prefixes for EMSA-PKCS1-v1_5 (RFC 8017 §9.2)
DIGEST_INFO = {
    "sha256": bytes.fromhex("3031300d060960864801650304020105000420"),
    "sha512": bytes.fromhex("3051300d060960864801650304020305000440"),
}


@dataclass(frozen=True)
class RSAKey:
    n: int
    e: int
    fingerprint: str      # 40 hex chars, upper case


def dearmor(text: str) -> bytes:
    m = re.search(r"-----BEGIN PGP [A-Z ]+-----\r?\n(.*?)-----END PGP [A-Z ]+-----", text, re.S)
    if not m:
        raise SignatureError("not an armored OpenPGP block")
    lines = m.group(1).splitlines()
    try:
        blank = lines.index("") if "" in lines else -1
    except ValueError:
        blank = -1
    body = [ln.strip() for ln in lines[blank + 1:] if ln.strip() and not ln.startswith("=")]
    return base64.b64decode("".join(body))


def packets(data: bytes):
    """Yield (tag, body) for each packet."""
    i = 0
    while i < len(data):
        head = data[i]
        if not head & 0x80:
            raise SignatureError("bad packet header")
        if head & 0x40:                                  # new format
            tag = head & 0x3F
            i += 1
            first = data[i]
            if first < 192:
                length, i = first, i + 1
            elif first < 224:
                length, i = ((first - 192) << 8) + data[i + 1] + 192, i + 2
            elif first == 255:
                length, i = int.from_bytes(data[i + 1:i + 5], "big"), i + 5
            else:
                raise SignatureError("partial-length packets aren't supported")
        else:                                            # old format
            tag = (head >> 2) & 0x0F
            ltype = head & 0x03
            i += 1
            if ltype == 3:
                raise SignatureError("indeterminate-length packets aren't supported")
            size = (1, 2, 4)[ltype]
            length, i = int.from_bytes(data[i:i + size], "big"), i + size
        if i + length > len(data):
            raise SignatureError("truncated packet")
        yield tag, data[i:i + length]
        i += length


def _mpi(buf: bytes, i: int) -> tuple[int, int]:
    bits = int.from_bytes(buf[i:i + 2], "big")
    size = (bits + 7) // 8
    return int.from_bytes(buf[i + 2:i + 2 + size], "big"), i + 2 + size


def rsa_keys(armored_public_key: str) -> list[RSAKey]:
    """All v4 RSA keys (primary + subkeys) in an armored public key block."""
    keys = []
    for tag, body in packets(dearmor(armored_public_key)):
        if tag not in (6, 14):                    # public key / public subkey
            continue
        if body[0] != 4 or body[5] not in (1, 3):  # v4, RSA (encrypt+sign or sign-only)
            continue
        n, i = _mpi(body, 6)
        e, _ = _mpi(body, i)
        fp = hashlib.sha1(b"\x99" + len(body).to_bytes(2, "big") + body).hexdigest().upper()
        keys.append(RSAKey(n, e, fp))
    return keys


def verify_detached(data: bytes, signature: bytes, armored_public_key: str,
                    expected_fingerprint: str) -> str:
    """Check a detached binary signature. Returns the signing key's fingerprint.

    The signing key must be in armored_public_key AND the primary key of that
    block must have expected_fingerprint (pinned in the app).
    """
    expected = expected_fingerprint.replace(" ", "").upper()
    keys = rsa_keys(armored_public_key)
    if not keys or keys[0].fingerprint != expected:
        raise SignatureError("the embedded public key doesn't match the pinned fingerprint")

    sig_packets = [b for t, b in packets(signature) if t == 2]
    if len(sig_packets) != 1:
        raise SignatureError("expected exactly one signature")
    sig = sig_packets[0]
    if sig[0] != 4:
        raise SignatureError("only v4 signatures are supported")
    sig_type, pk_algo, hash_algo = sig[1], sig[2], sig[3]
    if sig_type != 0x00:
        raise SignatureError("not a binary-document signature")
    if pk_algo != 1:
        raise SignatureError("only RSA signatures are supported")
    if hash_algo not in HASHES:
        raise SignatureError("unsupported hash algorithm")

    hashed_len = int.from_bytes(sig[4:6], "big")
    hashed_end = 6 + hashed_len
    hashed_area = sig[6:hashed_end]
    unhashed_len = int.from_bytes(sig[hashed_end:hashed_end + 2], "big")
    i = hashed_end + 2 + unhashed_len
    unhashed_area = sig[hashed_end + 2:i]
    left16 = sig[i:i + 2]
    s, _ = _mpi(sig, i + 2)

    issuer = _issuer(hashed_area) or _issuer(unhashed_area)
    candidates = [k for k in keys if issuer is None or k.fingerprint.endswith(issuer)]
    if not candidates:
        raise SignatureError("signed by a key that isn't the pinned yt-dlp key")

    name = HASHES[hash_algo]
    h = hashlib.new(name)
    h.update(data)
    h.update(sig[:hashed_end])
    h.update(b"\x04\xff" + hashed_end.to_bytes(4, "big"))
    digest = h.digest()
    if digest[:2] != left16:
        raise SignatureError("checksum file doesn't match its signature")

    for key in candidates:
        k = (key.n.bit_length() + 7) // 8
        t = DIGEST_INFO[name] + digest
        if k < len(t) + 11:
            continue
        em = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
        if pow(s, key.e, key.n) == int.from_bytes(em, "big"):
            return key.fingerprint
    raise SignatureError("signature is not valid")


def _issuer(area: bytes):
    """Issuer fingerprint (subpacket 33) or key id (16), as upper-case hex."""
    i = 0
    found = None
    while i < len(area):
        first = area[i]
        if first < 192:
            length, i = first, i + 1
        elif first < 255:
            length, i = ((first - 192) << 8) + area[i + 1] + 192, i + 2
        else:
            length, i = int.from_bytes(area[i + 1:i + 5], "big"), i + 5
        kind, body = area[i] & 0x7F, area[i + 1:i + length]
        if kind == 33 and body and body[0] == 4:
            return body[1:].hex().upper()
        if kind == 16:
            found = body.hex().upper()
        i += length
    return found

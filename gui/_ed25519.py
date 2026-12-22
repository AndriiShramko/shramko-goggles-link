"""Verification-only, pure-Python Ed25519 (RFC 8032), stdlib only.

Used by analog/channel.py to check the signed channel JSON (analog-channel.json) it fetches
before trusting anything in it, without pulling `cryptography` (or any other heavy dependency, pynacl included)
into the frozen build: this program has no other use for either. Tested against `cryptography`'s
own Ed25519 implementation (valid and tampered signatures, wrong and truncated keys) rather than
shipped with its own tests here, since the only thing worth testing is "does this agree with a
real implementation" and that needs `cryptography` present, which this module deliberately does
not depend on.
"""
import hashlib

_P = 2 ** 255 - 19
_Q = 2 ** 252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _xrecover(y):
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P != 0:
        x = (x * _I) % _P
    if x % 2 != 0:
        x = _P - x
    return x


_BY = (4 * pow(5, _P - 2, _P)) % _P
_BX = _xrecover(_BY)
_B = (_BX % _P, _BY % _P)


def _edwards(p, q):
    x1, y1 = p
    x2, y2 = q
    dxy = _D * x1 * x2 * y1 * y2
    x3 = (x1 * y2 + x2 * y1) * pow(1 + dxy, _P - 2, _P)
    y3 = (y1 * y2 + x1 * x2) * pow(1 - dxy, _P - 2, _P)
    return (x3 % _P, y3 % _P)


def _scalarmult(p, e):
    q = (0, 1)
    base = p
    while e > 0:
        if e & 1:
            q = _edwards(q, base)
        base = _edwards(base, base)
        e >>= 1
    return q


def _isoncurve(p):
    x, y = p
    return (-x * x + y * y - 1 - _D * x * x * y * y) % _P == 0


def _decodeint(s):
    return int.from_bytes(s, 'little')


def _decodepoint(s):
    y = int.from_bytes(s, 'little') & ((1 << 255) - 1)
    sign = (s[31] >> 7) & 1
    x = _xrecover(y)
    if (x & 1) != sign:
        x = _P - x
    p = (x, y)
    if not _isoncurve(p):
        raise ValueError('decoding point that is not on curve')
    return p


def _mul8(p):
    p2 = _edwards(p, p)
    p4 = _edwards(p2, p2)
    return _edwards(p4, p4)


def verify(pubkey, message, signature):
    """True iff `signature` (64 bytes) over `message` verifies against `pubkey` (32 bytes).
    False (never an exception) for a malformed key, signature, or a signature that doesn't verify."""
    if not (isinstance(pubkey, (bytes, bytearray)) and len(pubkey) == 32):
        return False
    if not (isinstance(signature, (bytes, bytearray)) and len(signature) == 64):
        return False
    try:
        r_enc = bytes(signature[:32])
        s = _decodeint(signature[32:])
        if s >= _Q:
            return False
        a = _decodepoint(bytes(pubkey))
        r = _decodepoint(r_enc)
    except Exception:  # noqa: BLE001 - any decode failure means "does not verify"
        return False
    h = hashlib.sha512(r_enc + bytes(pubkey) + message).digest()
    k = _decodeint(h) % _Q
    left = _mul8(_scalarmult(_B, s))
    right = _mul8(_edwards(r, _scalarmult(a, k)))
    return left == right

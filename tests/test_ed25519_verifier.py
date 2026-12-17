"""gui/_ed25519.py: RFC 8032 section 7.1 vectors 1-3, and tamper checks.

Vectors 1 and 2 are pinned as published. Vector 3 and the signer used for it are derived from the RFC secret key with
the RFC reference algorithm (the module itself is verify-only); the derived public key must start with the published
prefix, so a wrong derivation cannot pass silently.
"""
import hashlib

import pytest

from gui import _ed25519 as ed

V1 = (
    "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
    b"",
    "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
    "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
)
V2 = (
    "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
    bytes.fromhex("72"),
    "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
    "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00",
)


def _encodepoint(p):
    x, y = p
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _sign(secret, msg):
    h = hashlib.sha512(secret).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    pk = _encodepoint(ed._scalarmult(ed._B, a))
    r = int.from_bytes(hashlib.sha512(h[32:] + msg).digest(), "little") % ed._Q
    rb = _encodepoint(ed._scalarmult(ed._B, r))
    k = int.from_bytes(hashlib.sha512(rb + pk + msg).digest(), "little") % ed._Q
    s = (r + k * a) % ed._Q
    return pk, rb + s.to_bytes(32, "little")


def _v3():
    sk = bytes.fromhex("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7")
    msg = bytes.fromhex("af82")
    pk, sig = _sign(sk, msg)
    assert pk.hex().startswith("fc51cd8e6218a1a38da47ed0")
    return pk.hex(), msg, sig.hex()


def test_rfc8032_vectors_1_to_3():
    for pk, msg, sig in (V1, V2, _v3()):
        assert ed.verify(bytes.fromhex(pk), msg, bytes.fromhex(sig)) is True


def test_signer_matches_published_vectors():
    sk1 = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
    pk, sig = _sign(sk1, b"")
    assert (pk.hex(), sig.hex()) == (V1[0], V1[2])


@pytest.mark.parametrize("vec", [V1, V2])
def test_flipped_bit_fails(vec):
    pk, msg, sig = vec
    pkb, sigb = bytes.fromhex(pk), bytes.fromhex(sig)
    assert ed.verify(pkb, msg, sigb)
    for i in (0, 31, 32, 63):
        bad = bytearray(sigb)
        bad[i] ^= 1
        assert ed.verify(pkb, msg, bytes(bad)) is False
    assert ed.verify(pkb, msg + b"x", sigb) is False
    badpk = bytearray(pkb)
    badpk[5] ^= 1
    assert ed.verify(bytes(badpk), msg, sigb) is False


def test_malformed_inputs_return_false_not_raise():
    pk, msg, sig = V2
    assert ed.verify(bytes.fromhex(pk)[:31], msg, bytes.fromhex(sig)) is False
    assert ed.verify(bytes.fromhex(pk), msg, bytes.fromhex(sig)[:63]) is False
    assert ed.verify("not bytes", msg, bytes.fromhex(sig)) is False
    # s >= group order is rejected
    big = bytes.fromhex(sig)[:32] + (ed._Q).to_bytes(32, "little")
    assert ed.verify(bytes.fromhex(pk), msg, big) is False

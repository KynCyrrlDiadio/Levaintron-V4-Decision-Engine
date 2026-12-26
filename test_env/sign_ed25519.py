#!/usr/bin/env python3
"""Asymmetric (Ed25519) record signature."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey, Ed25519PublicKey,
)
from cryptography.exceptions import InvalidSignature

_HERE = Path(__file__).resolve().parent
_CONFIG = _HERE / "_core.json"
_PUB = _HERE / "_core_ed25519.pub"
_SIG = _HERE / "_core_ed25519.sig"
_SIG_FIELDS = ("owner", "project", "instance_id", "created_utc", "origin_commit")


def _priv_path() -> Path:
    return Path(os.environ.get("LEVAINTRON_CORE_ED25519")
                or os.path.join(os.path.expanduser("~"), ".levaintron_core_ed25519"))


def _canonical(rec: dict) -> bytes:
    return "|".join(f"{k}={rec[k]}" for k in _SIG_FIELDS).encode()


def keygen() -> int:
    p = _priv_path()
    if p.exists():
        print(f"private key already exists at {p} — refusing to overwrite")
        return 1
    key = Ed25519PrivateKey.generate()
    priv_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    old = os.umask(0o077)
    try:
        p.write_bytes(priv_pem)
    finally:
        os.umask(old)
    pub_pem = key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    _PUB.write_bytes(pub_pem)
    print(f"wrote private key -> {p} (mode 600, keep secret, back it up)")
    print(f"wrote public  key -> {_PUB} (safe to commit / publish)")
    return 0


def sign() -> int:
    p = _priv_path()
    if not p.exists():
        print(f"no private key at {p}; run: python -m test_env.sign_ed25519 keygen")
        return 1
    key = serialization.load_pem_private_key(p.read_bytes(), password=None)
    rec = json.loads(_CONFIG.read_text())
    sig = key.sign(_canonical(rec))
    _SIG.write_bytes(sig)
    print(f"wrote detached signature -> {_SIG} ({len(sig)} bytes) over instance_id={rec['instance_id']}")
    return 0


def verify() -> int:
    if not _PUB.exists() or not _SIG.exists():
        print("need both _core_ed25519.pub and _core_ed25519.sig present")
        return 1
    pub = serialization.load_pem_public_key(_PUB.read_bytes())
    if not isinstance(pub, Ed25519PublicKey):
        print("public key is not Ed25519")
        return 1
    rec = json.loads(_CONFIG.read_text())
    try:
        pub.verify(_SIG.read_bytes(), _canonical(rec))
    except InvalidSignature:
        print("SIGNATURE INVALID — this record was not signed by the holder of the private key")
        return 1
    print("SIGNATURE VALID — verified with the PUBLIC key alone (no secret needed).")
    print("  instance_id :", rec.get("instance_id"))
    print("  origin_commit:", rec.get("origin_commit"))
    print("  owner        :", rec.get("owner"))
    return 0


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "keygen":
        return keygen()
    if cmd == "sign":
        return sign()
    if cmd == "verify":
        return verify()
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

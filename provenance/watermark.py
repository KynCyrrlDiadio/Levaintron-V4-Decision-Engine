#!/usr/bin/env python3
"""Provenance watermark: prove a copy of this repo originated from you.

Two independent proofs, both keyed by a secret that lives ONLY on your machine
(default: ~/.levaintron_provenance_secret, mode 600, never committed):

  1. RECORD signature  -- provenance.json carries an HMAC-SHA256 over its own
     identity fields. Anyone can read the instance_id; only the holder of the
     secret can reproduce the signature. `verify-record` checks it.

  2. MANIFEST signature -- `make-manifest` writes provenance/manifest.sig: an
     HMAC over the SHA-256 of every tracked source file. If a stolen copy
     surfaces (even lightly edited), `verify-manifest` on it shows which files
     still match your fingerprint. Useful evidence of derivation.

Usage:
  python -m provenance.watermark verify-record
  python -m provenance.watermark make-manifest
  python -m provenance.watermark verify-manifest [path-to-suspect-repo]

The secret path can be overridden with LEVAINTRON_PROVENANCE_SECRET.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parent
_PROVENANCE = _HERE / "provenance.json"
_MANIFEST = _HERE / "manifest.sig"
_SIG_FIELDS = ("owner", "project", "instance_id", "created_utc", "origin_commit")


def _secret() -> bytes:
    path = os.environ.get("LEVAINTRON_PROVENANCE_SECRET") or os.path.join(
        os.path.expanduser("~"), ".levaintron_provenance_secret"
    )
    p = Path(path)
    if not p.exists():
        sys.exit(
            f"secret not found at {path}\n"
            "This must be the owner's private secret. Create one with:\n"
            "  umask 077; openssl rand -hex 32 > ~/.levaintron_provenance_secret"
        )
    return p.read_text().strip().encode()


def _canonical(rec: dict) -> bytes:
    return "|".join(f"{k}={rec[k]}" for k in _SIG_FIELDS).encode()


def verify_record() -> int:
    rec = json.loads(_PROVENANCE.read_text())
    expected = hmac.new(_secret(), _canonical(rec), hashlib.sha256).hexdigest()
    ok = hmac.compare_digest(expected, rec.get("signature", ""))
    print("RECORD SIGNATURE:", "VALID — this record was issued with your secret" if ok
          else "INVALID — not signed by your secret (or record was altered)")
    print("  instance_id :", rec.get("instance_id"))
    print("  origin_commit:", rec.get("origin_commit"))
    return 0 if ok else 1


def _tracked_files(repo: Path) -> list[str]:
    try:
        out = subprocess.run(["git", "-C", str(repo), "ls-files"],
                             capture_output=True, text=True, timeout=30)
        if out.returncode == 0 and out.stdout.strip():
            files = [f for f in out.stdout.splitlines()
                     if f and not f.startswith("provenance/manifest.sig")]
            return sorted(files)
    except Exception:
        pass
    # fallback: walk the tree
    files = []
    for p in repo.rglob("*"):
        if p.is_file() and ".git" not in p.parts and p.name != "manifest.sig":
            files.append(str(p.relative_to(repo)))
    return sorted(files)


def _file_hashes(repo: Path) -> dict[str, str]:
    out = {}
    for rel in _tracked_files(repo):
        fp = repo / rel
        try:
            out[rel] = hashlib.sha256(fp.read_bytes()).hexdigest()
        except Exception:
            continue
    return out


def make_manifest() -> int:
    rec = json.loads(_PROVENANCE.read_text())
    hashes = _file_hashes(_REPO)
    body = json.dumps({"instance_id": rec["instance_id"], "files": hashes},
                      sort_keys=True, separators=(",", ":"))
    sig = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    _MANIFEST.write_text(json.dumps(
        {"instance_id": rec["instance_id"], "file_count": len(hashes),
         "files": hashes, "signature": sig}, indent=2))
    print(f"wrote {_MANIFEST} ({len(hashes)} files signed)")
    return 0


def verify_manifest(suspect: str | None) -> int:
    manifest = json.loads(_MANIFEST.read_text())
    body = json.dumps({"instance_id": manifest["instance_id"], "files": manifest["files"]},
                      sort_keys=True, separators=(",", ":"))
    expected = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, manifest.get("signature", "")):
        print("MANIFEST SIGNATURE INVALID — this manifest was not produced with your secret.")
        return 1
    print("MANIFEST SIGNATURE VALID.")
    if not suspect:
        print("No suspect repo given; signature-only check done.")
        return 0
    suspect_hashes = _file_hashes(Path(suspect).resolve())
    match = sum(1 for f, h in manifest["files"].items() if suspect_hashes.get(f) == h)
    total = len(manifest["files"])
    print(f"\nComparing against: {suspect}")
    print(f"  files matching your fingerprint byte-for-byte: {match}/{total} "
          f"({100*match//max(total,1)}%)")
    print("  (a high match on non-trivial files is strong evidence of derivation)")
    return 0


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "verify-record":
        return verify_record()
    if cmd == "make-manifest":
        return make_manifest()
    if cmd == "verify-manifest":
        return verify_manifest(argv[2] if len(argv) > 2 else None)
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

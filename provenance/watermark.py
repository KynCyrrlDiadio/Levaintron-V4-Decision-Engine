#!/usr/bin/env python3
"""Provenance watermark: prove a copy of this repo originated from you.

Two independent proofs, both keyed by a secret that lives ONLY on your machine
(default: ~/.levaintron_provenance_secret, mode 600, never committed):

  1. RECORD signature  -- provenance.json carries an HMAC-SHA256 over its own
     identity fields. Anyone can read the instance_id; only the holder of the
     secret can reproduce the signature. `verify-record` checks it.

  2. MANIFEST signature -- `make-manifest` writes provenance/manifest.sig: an
     HMAC over a per-file fingerprint of every tracked source file. Each file
     gets THREE fingerprints so a thief cannot escape by lightly editing:
        exact  : SHA-256 of the raw bytes               (byte-for-byte copy)
        norm   : SHA-256 with ALL whitespace removed     (reformat / reindent /
                 line-ending / trivial-edit resistant)
        mh     : a MinHash signature over normalized lines (reorder / insert /
                 partial-copy resistant; also finds RENAMED files by content)
     `verify-manifest <suspect>` reports, per tier, how much of your code is
     present in a suspect tree -- including files they renamed -- and prints an
     overall derivation score. A high score on non-trivial files is strong
     evidence of derivation even after cosmetic laundering.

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
import re
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parent
_PROVENANCE = _HERE / "provenance.json"
_MANIFEST = _HERE / "manifest.sig"
_SIG_FIELDS = ("owner", "project", "instance_id", "created_utc", "origin_commit")

MANIFEST_VERSION = 2
MINHASH_K = 32                      # size of each MinHash signature
_MH_MASK = (1 << 64) - 1
# Files whose exact bytes are not meaningful evidence of authorship on their own.
_TRIVIAL_SUFFIXES = {".lock", ".sig", ".png", ".jpg", ".jpeg", ".gif", ".ico",
                     ".pyc", ".pt", ".bin", ".so", ".o"}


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


# --------------------------------------------------------------------------- #
# Per-file fingerprints
# --------------------------------------------------------------------------- #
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
    files = []
    for p in repo.rglob("*"):
        if p.is_file() and ".git" not in p.parts and p.name != "manifest.sig":
            files.append(str(p.relative_to(repo)))
    return sorted(files)


def _norm_lines(text: str) -> list[str]:
    """Normalized, non-empty lines: whitespace stripped, used for MinHash."""
    out = []
    for line in text.splitlines():
        s = re.sub(r"\s+", "", line)
        if s:
            out.append(s)
    return out


def _minhash(lines: list[str]) -> list[int]:
    """K-wise MinHash over the SET of normalized lines (order independent)."""
    if not lines:
        return []
    uniq = set(lines)
    sig = []
    for i in range(MINHASH_K):
        salt = str(i).encode()
        mn = _MH_MASK
        for ln in uniq:
            h = int.from_bytes(hashlib.blake2b(salt + ln.encode(), digest_size=8).digest(), "big")
            if h < mn:
                mn = h
        sig.append(mn)
    return sig


def _fingerprint(fp: Path) -> dict | None:
    try:
        raw = fp.read_bytes()
    except Exception:
        return None
    rec = {"exact": hashlib.sha256(raw).hexdigest()}
    try:
        text = raw.decode("utf-8")
    except Exception:
        text = None
    if text is not None:
        norm = re.sub(r"\s+", "", text)
        rec["norm"] = hashlib.sha256(norm.encode()).hexdigest()
        lines = _norm_lines(text)
        rec["lines"] = len(lines)
        if lines:
            rec["mh"] = _minhash(lines)
    return rec


def _mh_sim(a: list[int], b: list[int]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(1 for x, y in zip(a, b) if x == y) / len(a)


def _file_fps(repo: Path) -> dict[str, dict]:
    out = {}
    for rel in _tracked_files(repo):
        fprint = _fingerprint(repo / rel)
        if fprint is not None:
            out[rel] = fprint
    return out


def _is_trivial(path: str) -> bool:
    return Path(path).suffix.lower() in _TRIVIAL_SUFFIXES


# --------------------------------------------------------------------------- #
# make / verify
# --------------------------------------------------------------------------- #
def make_manifest() -> int:
    rec = json.loads(_PROVENANCE.read_text())
    files = _file_fps(_REPO)
    body = json.dumps({"version": MANIFEST_VERSION, "instance_id": rec["instance_id"],
                       "files": files}, sort_keys=True, separators=(",", ":"))
    sig = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    _MANIFEST.write_text(json.dumps(
        {"version": MANIFEST_VERSION, "instance_id": rec["instance_id"],
         "file_count": len(files), "files": files, "signature": sig}, indent=2))
    nontrivial = sum(1 for f in files if not _is_trivial(f))
    print(f"wrote {_MANIFEST} ({len(files)} files signed; {nontrivial} non-trivial)")
    print(f"  tiers per file: exact SHA-256, whitespace-normalized SHA-256, "
          f"{MINHASH_K}-way MinHash")
    return 0


def _verify_signature(manifest: dict) -> bool:
    body = json.dumps({"version": manifest.get("version", 1),
                       "instance_id": manifest["instance_id"],
                       "files": manifest["files"]},
                      sort_keys=True, separators=(",", ":"))
    expected = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, manifest.get("signature", ""))


def verify_manifest(suspect: str | None) -> int:
    manifest = json.loads(_MANIFEST.read_text())
    if manifest.get("version") == 1:
        # legacy manifest: fall back to exact-only
        return _verify_legacy(manifest, suspect)
    if not _verify_signature(manifest):
        print("MANIFEST SIGNATURE INVALID — this manifest was not produced with your secret.")
        return 1
    print("MANIFEST SIGNATURE VALID.")
    if not suspect:
        print("No suspect repo given; signature-only check done.")
        return 0

    mine = manifest["files"]
    suspect_fps = _file_fps(Path(suspect).resolve())
    # index suspect MinHash signatures for rename detection
    suspect_by_path = suspect_fps
    suspect_mh = [(p, f.get("mh")) for p, f in suspect_fps.items() if f.get("mh")]

    exact = normo = fuzzy = renamed = 0
    nontrivial_total = nontrivial_hit = 0
    FUZZY_T = 0.6
    strong = []
    for path, f in mine.items():
        trivial = _is_trivial(path)
        if not trivial:
            nontrivial_total += 1
        s = suspect_by_path.get(path)
        best = 0.0
        tier = None
        if s:
            if s.get("exact") == f.get("exact"):
                exact += 1; tier = "exact"; best = 1.0
            elif f.get("norm") and s.get("norm") == f.get("norm"):
                normo += 1; tier = "normalized"; best = 1.0
            elif f.get("mh") and s.get("mh"):
                best = _mh_sim(f["mh"], s["mh"])
                if best >= FUZZY_T:
                    fuzzy += 1; tier = f"fuzzy {int(best*100)}%"
        if tier is None and f.get("mh"):
            # path missing or changed — hunt for a renamed copy by content
            for sp, smh in suspect_mh:
                sim = _mh_sim(f["mh"], smh)
                if sim > best:
                    best = sim; cand = sp
            if best >= FUZZY_T:
                renamed += 1; tier = f"renamed~{cand} {int(best*100)}%"
        if tier and not trivial:
            nontrivial_hit += 1
            if best >= 0.85:
                strong.append((path, tier))

    total = len(mine)
    matched = exact + normo + fuzzy + renamed
    score = (100 * nontrivial_hit // max(nontrivial_total, 1))
    print(f"\nComparing against: {suspect}")
    print(f"  manifest files            : {total} ({nontrivial_total} non-trivial)")
    print(f"  exact byte matches        : {exact}")
    print(f"  normalized matches        : {normo}  (reformatted / whitespace / trivial edits)")
    print(f"  fuzzy matches (>= {int(FUZZY_T*100)}%)    : {fuzzy}  (same path, reordered / partial)")
    print(f"  renamed-content matches   : {renamed}  (moved/renamed but your content)")
    print(f"  -------------------------------------------")
    print(f"  files of yours present    : {matched}/{total}")
    print(f"  DERIVATION SCORE          : {score}%  (share of your NON-TRIVIAL files found)")
    if strong:
        print(f"\n  high-confidence file matches (>=85%):")
        for p, t in strong[:40]:
            print(f"    - {p}   [{t}]")
    print("\n  A high derivation score on non-trivial files is strong evidence of\n"
          "  derivation even after reformatting, reordering, or renaming.")
    return 0


def _verify_legacy(manifest: dict, suspect: str | None) -> int:
    body = json.dumps({"instance_id": manifest["instance_id"], "files": manifest["files"]},
                      sort_keys=True, separators=(",", ":"))
    expected = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, manifest.get("signature", "")):
        print("MANIFEST SIGNATURE INVALID (legacy v1).")
        return 1
    print("MANIFEST SIGNATURE VALID (legacy v1 — run make-manifest to upgrade).")
    if not suspect:
        return 0
    sh = {}
    for rel in _tracked_files(Path(suspect).resolve()):
        try:
            sh[rel] = hashlib.sha256((Path(suspect) / rel).read_bytes()).hexdigest()
        except Exception:
            pass
    match = sum(1 for f, h in manifest["files"].items() if sh.get(f) == h)
    total = len(manifest["files"])
    print(f"  exact matches: {match}/{total} ({100*match//max(total,1)}%)")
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

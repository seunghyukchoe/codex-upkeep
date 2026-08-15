#!/usr/bin/env python3
"""Preview or execute recoverable pruning for a verified recall archive."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from common import (
    batched,
    canonical_json,
    load_manifest,
    resolve_codex_home,
    sha256_bytes,
    sha256_file,
    write_json,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--codex-home", help="Codex data directory; defaults to CODEX_HOME or ~/.codex")
    parser.add_argument("--backend", help="Path to codex-sessions; defaults to PATH lookup")
    parser.add_argument("--batch-size", type=int, default=25)
    parser.add_argument("--apply", action="store_true", help="Execute instead of previewing")
    parser.add_argument("--trash", action="store_true", help="Require recoverable backend trash mode")
    parser.add_argument("--yes", action="store_true", help="Acknowledge the destructive step")
    parser.add_argument("--confirm-verification", help="Exact verification_hash from verification.json")
    return parser.parse_args()


def load_receipt(path: Path) -> dict:
    receipt = json.loads(path.read_text(encoding="utf-8"))
    recorded = receipt.pop("verification_hash", "")
    actual = sha256_bytes(canonical_json(receipt))
    receipt["verification_hash"] = recorded
    if not recorded or recorded != actual:
        raise ValueError("verification receipt hash is invalid")
    return receipt


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)


def main() -> int:
    args = parse_args()
    if not 1 <= args.batch_size <= 50:
        raise ValueError("batch size must be between 1 and 50")
    archive = args.archive.expanduser().resolve()
    codex_home = resolve_codex_home(args.codex_home)
    verification_path = archive / "verification.json"
    if not verification_path.is_file():
        raise ValueError("run verify_recall_archive.py --phase pre-prune first")
    receipt = load_receipt(verification_path)
    if not receipt.get("verified") or not receipt.get("prune_eligible"):
        raise ValueError("verification receipt is not prune-eligible")
    manifest = archive / "deletion-manifest.tsv"
    if sha256_file(manifest) != receipt.get("manifest_sha256"):
        raise ValueError("manifest changed after verification")
    rows = load_manifest(manifest)
    ids = [row["thread_id"] for row in rows]
    current = os.environ.get("CODEX_THREAD_ID")
    if current and current in ids:
        raise ValueError("refusing to prune the current Codex thread")

    backend = args.backend or shutil.which("codex-sessions")
    if not backend:
        raise RuntimeError(
            "codex-sessions-manager is required for pruning. Install it with: "
            "npm install -g codex-sessions-manager"
        )

    verification_script = Path(__file__).with_name("verify_recall_archive.py")
    preflight = run(
        [
            sys.executable,
            str(verification_script),
            str(archive),
            "--phase",
            "pre-prune",
            "--codex-home",
            str(codex_home),
            "--no-write",
        ]
    )
    if preflight.returncode != 0:
        raise RuntimeError("live pre-prune verification failed; rebuild or re-verify the archive")

    if not args.apply:
        previews = 0
        for group in batched(ids, args.batch_size):
            result = run([backend, "plan-delete", *group, "--json"])
            if result.returncode != 0:
                print(result.stdout, file=sys.stderr)
                return result.returncode
            previews += 1
        print(
            json.dumps(
                {
                    "mode": "preview",
                    "thread_count": len(ids),
                    "batch_count": previews,
                    "backend": backend,
                    "next": "Re-run with --apply --trash --yes --confirm-verification <hash> after review.",
                    "verification_hash": receipt["verification_hash"],
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0

    if not (args.trash and args.yes):
        raise ValueError("apply requires both --trash and --yes; permanent delete is not supported")
    if args.confirm_verification != receipt["verification_hash"]:
        raise ValueError("--confirm-verification must exactly match verification.json")

    completed = 0
    failure = None
    groups = list(batched(ids, args.batch_size))
    for batch_index, group in enumerate(groups, 1):
        result = run([backend, "delete", *group, "--root", str(codex_home), "--trash", "--yes"])
        if result.returncode not in (0, 2):
            failure = {"batch": batch_index, "exit_code": result.returncode}
            break
        completed += len(group)

    prune_receipt = {
        "schema": "codex-upkeep-prune.v1",
        "backend": backend,
        "thread_count": len(ids),
        "completed_thread_count": completed,
        "batch_count": len(groups),
        "failure": failure,
        "recoverable_trash": True,
        "verification_hash": receipt["verification_hash"],
    }
    write_json(archive / "prune-receipt.json", prune_receipt)
    post = run(
        [
            sys.executable,
            str(verification_script),
            str(archive),
            "--phase",
            "post-prune",
            "--codex-home",
            str(codex_home),
        ]
    )
    print(json.dumps(prune_receipt, indent=2, sort_keys=True))
    if failure:
        print(
            "Prune stopped. Use codex-sessions recovery-status before any further mutation.", file=sys.stderr
        )
        return 2
    return post.returncode


if __name__ == "__main__":
    raise SystemExit(main())

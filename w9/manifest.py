"""Build and verify reproducible benchmark manifests for v2.0+ releases."""

import argparse
import json
from pathlib import Path
import subprocess

from w6.freeze import ROOT, digest, write_json

V2_SOURCE_FILES = (
    "w9/locator.py",
    "w9/run.py",
    "w9/adversarial.py",
    "w9/e2e_eval.py",
    "w8/harness.py",
    "w8/fixtures.py",
    "w8/agent.py",
    "w7/planner_adapter.py",
    "w7/target_check.py",
    "llm/fallback.py",
    "planner/intent.py",
    "planner/workflows.py",
    "web_chat/runner.py",
    "baseline/checker.py",
    "tasks/tasks_w8.json",
    "data/e2e_unseen_v2.json",
    "data/seed_v1.json",
)

V2_EVIDENCE_DIRS = (
    "Evidence/v2/dev-live",
    "Evidence/v2/holdout-live",
    "Evidence/v2/stability-live",
    "Evidence/v2/adversarial",
    "Evidence/v2/e2e-unseen",
)


def _git_output(*args, root=ROOT):
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


def _source_hashes(files=V2_SOURCE_FILES, root=ROOT):
    return {rel: digest(root / rel) for rel in files}


def _check_evidence_metadata(evidence_dirs, *, expected_commit, expected_hashes, root=ROOT):
    checks = {}
    for rel_dir in evidence_dirs:
        meta_path = root / rel_dir / "metadata.json"
        if not meta_path.is_file():
            checks[rel_dir] = {"ok": False, "reason": "missing_metadata"}
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        reasons = []
        if meta.get("git_commit") != expected_commit:
            reasons.append(f"commit_mismatch:{meta.get('git_commit')}!={expected_commit}")
        if meta.get("git_dirty", False):
            reasons.append("evidence_recorded_dirty_tree")
        recorded_hashes = meta.get("source_sha256_lf") or {}
        if not recorded_hashes:
            reasons.append("missing_source_hashes")
        else:
            for path, sha in recorded_hashes.items():
                if expected_hashes.get(path) != sha:
                    reasons.append(f"hash_mismatch:{path}")
        checks[rel_dir] = {"ok": not reasons, "reason": "ok" if not reasons else ",".join(reasons)}
    return checks


def _sources_dirty(files=V2_SOURCE_FILES, root=ROOT):
    return _git_output("status", "--porcelain", "--", *files, root=root)


def _sources_diff_from_commit(commit, files=V2_SOURCE_FILES, root=ROOT):
    return _git_output("diff", commit, "--", *files, root=root)


def build_manifest(version="2.0.0", *, allow_dirty=False, code_commit=None, root=ROOT):
    head_commit = _git_output("rev-parse", "HEAD", root=root)
    target_commit = code_commit or head_commit
    git_dirty = bool(_git_output("status", "--porcelain", root=root))
    sources_dirty = bool(_sources_dirty(root=root))
    source_diff_dirty = bool(_sources_diff_from_commit(target_commit, root=root)) if code_commit else False
    tags_raw = _git_output("tag", "--points-at", "HEAD", root=root)
    tags = [line.strip() for line in tags_raw.splitlines() if line.strip()]
    source_hashes = _source_hashes(root=root)
    evidence_checks = _check_evidence_metadata(
        V2_EVIDENCE_DIRS, expected_commit=target_commit, expected_hashes=source_hashes, root=root
    )
    all_evidence_ok = all(item["ok"] for item in evidence_checks.values())
    tree_ok = (not sources_dirty) and (not source_diff_dirty) and (True if code_commit else not git_dirty)
    sealed = tree_ok and all_evidence_ok

    if not allow_dirty and not sealed:
        reasons = []
        if git_dirty and not code_commit:
            reasons.append("working tree has uncommitted changes")
        if sources_dirty:
            reasons.append("guarded source files have uncommitted changes")
        if source_diff_dirty:
            reasons.append(f"guarded source files differ from code_commit {target_commit}")
        for rel_dir, status in evidence_checks.items():
            if not status["ok"]:
                reasons.append(f"{rel_dir}: {status['reason']}")
        raise ValueError("Cannot seal manifest: " + "; ".join(reasons))

    tasks = json.loads((root / "tasks/tasks_w8.json").read_text(encoding="utf-8"))
    return {
        "benchmark_version": version,
        "group": "KH1-N5",
        "members": ["Vũ Văn Bình", "Nguyễn Thành Trung"],
        "git_commit": target_commit,
        "git_dirty": sources_dirty if code_commit else git_dirty,
        "git_tag": tags[0] if tags else None,
        "sealed": sealed,
        "tasks_file": "tasks/tasks_w8.json",
        "task_count": len(tasks),
        "seed_file": "data/seed_v1.json",
        "seed_sha256_lf": digest(root / "data/seed_v1.json"),
        "source_sha256_lf": source_hashes,
        "evidence": {
            "v2_comparison": "Evidence/v2/v1-vs-v2.json",
            "dev_live": "Evidence/v2/dev-live/summary.json",
            "holdout_live": "Evidence/v2/holdout-live/summary.json",
            "stability_live": "Evidence/v2/stability-live/summary.json",
            "adversarial": "Evidence/v2/adversarial/results.json",
            "e2e_unseen": "Evidence/v2/e2e-unseen/results.json",
        },
        "evidence_checks": evidence_checks,
    }


def verify_manifest(manifest_path, *, root=ROOT):
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    mismatches = []
    if not manifest.get("sealed"):
        mismatches.append("manifest_unsealed")

    recorded = manifest.get("source_sha256_lf") or {}
    for rel, want_sha in recorded.items():
        target = root / rel
        if not target.is_file():
            mismatches.append(f"missing_file:{rel}")
        else:
            got_sha = digest(target)
            if got_sha != want_sha:
                mismatches.append(f"working_tree_hash_mismatch:{rel}")

    if (root / ".git").exists() and recorded:
        files = tuple(recorded.keys())
        if _sources_dirty(files=files, root=root):
            mismatches.append("guarded_sources_dirty")
        commit = manifest.get("git_commit")
        if commit and _sources_diff_from_commit(commit, files=files, root=root):
            mismatches.append(f"guarded_sources_differ_from_commit:{commit}")

    evidence_checks = _check_evidence_metadata(
        V2_EVIDENCE_DIRS,
        expected_commit=manifest.get("git_commit"),
        expected_hashes=recorded,
        root=root,
    )
    for rel_dir, status in evidence_checks.items():
        if not status["ok"]:
            mismatches.append(f"evidence:{rel_dir}:{status['reason']}")

    return {
        "ok": not mismatches,
        "sealed": bool(manifest.get("sealed")),
        "git_commit": manifest.get("git_commit"),
        "mismatches": mismatches,
        "evidence_checks": evidence_checks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="2.0.0")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument("--code-commit", default=None)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()

    if args.verify:
        result = verify_manifest(args.verify)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1

    if not args.output:
        parser.error("Provide --output or --verify")
    manifest = build_manifest(version=args.version, allow_dirty=args.allow_dirty, code_commit=args.code_commit)
    write_json(args.output, manifest)
    print(json.dumps({"written": str(args.output), "sealed": manifest["sealed"], "git_dirty": manifest["git_dirty"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

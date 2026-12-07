import json
import pytest

from w9 import manifest as manifest_mod


def _seed_fake_repo(tmp_path, monkeypatch, *, commit="abc123", dirty=False, evidence_commit="abc123", evidence_dirty=False):
    for rel in manifest_mod.V2_SOURCE_FILES:
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        content = "[]" if rel.endswith("tasks_w8.json") else f"content:{rel}"
        p.write_text(content, encoding="utf-8")

    hashes = manifest_mod._source_hashes(root=tmp_path)
    for rel_dir in manifest_mod.V2_EVIDENCE_DIRS:
        ep = tmp_path / rel_dir
        ep.mkdir(parents=True, exist_ok=True)
        (ep / "metadata.json").write_text(json.dumps({
            "git_commit": evidence_commit,
            "git_dirty": evidence_dirty,
            "source_sha256_lf": {"w9/locator.py": hashes["w9/locator.py"], "w7/target_check.py": hashes["w7/target_check.py"]},
        }), encoding="utf-8")

    def fake_git(*args, root=None):
        if args[:2] == ("rev-parse", "HEAD"):
            return commit
        if args[:2] == ("status", "--porcelain"):
            return "M w9/locator.py" if dirty else ""
        if args[:3] == ("tag", "--points-at", "HEAD"):
            return "v2.0.0" if not dirty else ""
        if args and args[0] == "diff":
            return ""
        raise AssertionError(args)

    monkeypatch.setattr(manifest_mod, "_git_output", fake_git)
    return hashes


def test_build_manifest_requires_clean_commit_unless_allow_dirty(tmp_path, monkeypatch):
    _seed_fake_repo(tmp_path, monkeypatch, dirty=True)
    with pytest.raises(ValueError, match="uncommitted changes"):
        manifest_mod.build_manifest("2.0.0", allow_dirty=False, root=tmp_path)

    draft = manifest_mod.build_manifest("2.0.0", allow_dirty=True, root=tmp_path)
    assert draft["sealed"] is False
    assert draft["git_dirty"] is True
    assert "w7/target_check.py" in draft["source_sha256_lf"]
    assert "llm/fallback.py" in draft["source_sha256_lf"]
    assert "w9/adversarial.py" in draft["source_sha256_lf"]


def test_build_and_verify_manifest_sealed_clean_repo_and_detect_drift(tmp_path, monkeypatch):
    _seed_fake_repo(tmp_path, monkeypatch, commit="deadbeef", dirty=False, evidence_commit="deadbeef")
    sealed = manifest_mod.build_manifest("2.0.0", allow_dirty=False, root=tmp_path)
    assert sealed["sealed"] is True
    assert sealed["git_tag"] == "v2.0.0"

    manifest_path = tmp_path / "data" / "benchmark_v2.0.0.json"
    manifest_path.write_text(json.dumps(sealed), encoding="utf-8")
    ok_res = manifest_mod.verify_manifest(manifest_path, root=tmp_path)
    assert ok_res["ok"] is True
    assert ok_res["mismatches"] == []

    # Drifting a guarded source file is immediately detected
    (tmp_path / "w7/target_check.py").write_text("modified", encoding="utf-8")
    bad_res = manifest_mod.verify_manifest(manifest_path, root=tmp_path)
    assert bad_res["ok"] is False
    assert any("w7/target_check.py" in m for m in bad_res["mismatches"])


def test_manifest_covers_all_benchmark_metadata_source_files():
    expected_required = {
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
        "baseline/checker.py",
        "data/e2e_unseen_v2.json",
        "tasks/tasks_w8.json",
    }
    assert expected_required <= set(manifest_mod.V2_SOURCE_FILES)


def test_build_manifest_supports_two_commit_code_commit_seal(tmp_path, monkeypatch):
    _seed_fake_repo(tmp_path, monkeypatch, commit="head_c2", dirty=False, evidence_commit="code_c1")
    sealed = manifest_mod.build_manifest("2.0.0", allow_dirty=False, code_commit="code_c1", root=tmp_path)
    assert sealed["sealed"] is True
    assert sealed["git_commit"] == "code_c1"
    assert sealed["git_dirty"] is False

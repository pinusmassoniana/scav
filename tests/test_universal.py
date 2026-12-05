import json
from pathlib import Path

import pytest

from test_scav import make_plugin, scav, scav_setup


@pytest.mark.parametrize("runtime, folder", [("claude", ".claude"), ("codex", ".agents"), ("gemini", ".gemini")])
def test_local_find_without_claude_registry(tmp_path, monkeypatch, capsys, runtime, folder):
    monkeypatch.setattr(scav, "HOME", tmp_path)
    monkeypatch.setattr(scav, "CODEX", tmp_path / ".codex")
    monkeypatch.setattr(scav, "STATE", tmp_path / "state")
    project = make_plugin(tmp_path, "project", {
        f"{folder}/skills/doc-check/SKILL.md": "---\nname: doc-check\ndescription: Proofread Russian text and PDF\n---\n"
    })
    for need in ("PDF", "вычитай русский текст"):
        scav.find(need, claude=tmp_path / ".claude", runtime=runtime, cwd=project, json_output=True)
        result = json.loads(capsys.readouterr().out)
        assert result[0]["status"] == "local"
        assert Path(result[0]["path"]).is_file()


def test_source_ids_distinguish_marketplaces(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(scav, "STATE", tmp_path / "state")
    registry = tmp_path / "claude/plugins/installed_plugins.json"
    registry.parent.mkdir(parents=True)
    data = {}
    for market in ("alpha", "beta"):
        root = make_plugin(tmp_path, market, {
            "skills/shared/SKILL.md": f"---\nname: shared\ndescription: PDF from {market}\n---\n"
        })
        data[f"same@{market}"] = [{"installPath": str(root)}]
    registry.write_text(json.dumps({"plugins": data}))
    scav.find("PDF", claude=registry.parent.parent, json_output=True)
    results = json.loads(capsys.readouterr().out)
    assert {row["id"] for row in results} == {"skill:same@alpha:shared", "skill:same@beta:shared"}
    scav.list_plugin("same@alpha", registry.parent.parent)
    assert len(capsys.readouterr().out.splitlines()) == 1


def test_failed_apply_keeps_last_generation(tmp_path, monkeypatch):
    claude, dest, sel = scav_setup(tmp_path, monkeypatch, {"p": {
        "skills/a/SKILL.md": "---\nname: a\ndescription: alpha\n---\n",
        "skills/b/SKILL.md": "---\nname: b\ndescription: beta\n---\n"
    }})
    scav.add(["skill:p:a"], [], claude=claude, dest=dest, trial=True)
    old = scav.load_manifest()
    def fail(*args):
        raise OSError("copy failed")
    monkeypatch.setattr(scav, "copy_component", fail)
    with pytest.raises(OSError, match="copy failed"):
        scav.add(["skill:p:b"], [], claude=claude, dest=dest)
    assert (dest / "skills/a/SKILL.md").is_file()
    assert scav.load_manifest() == old
    assert scav.load_pins() == set()


def test_restore_does_not_resurrect_old_trial(tmp_path, monkeypatch):
    claude, dest, sel = scav_setup(tmp_path, monkeypatch, {"p": {
        "skills/a/SKILL.md": "---\nname: a\ndescription: alpha\n---\n",
        "skills/b/SKILL.md": "---\nname: b\ndescription: beta\n---\n"
    }})
    scav.add(["skill:p:a"], [], claude=claude, dest=dest, trial=True)
    scav.restore()
    scav.add(["skill:p:b"], [], claude=claude, dest=dest, trial=True)
    assert not (dest / "skills/a").exists()
    assert (dest / "skills/b/SKILL.md").is_file()


@pytest.mark.parametrize("calibrate", [False, True])
def test_eval_preview_avoids_transcripts_and_model(tmp_path, monkeypatch, capsys, calibrate):
    claude, _, _ = scav_setup(tmp_path, monkeypatch, {"p": {
        "skills/a/SKILL.md": "---\nname: a\ndescription: alpha\n---\n"
    }})
    def forbidden(*args, **kwargs):
        pytest.fail("preview must not read chats or call a model")
    for name in ("usage", "fired_tasks", "claude_json", "answerable"):
        monkeypatch.setattr(scav, name, forbidden)
    monkeypatch.setattr(scav.subprocess, "run", forbidden)
    ids = [] if calibrate else ["skill:p:a"]
    scav.eval_components(ids, 1, claude=claude, dry=True, calibrate=calibrate)
    out = json.loads(capsys.readouterr().out)
    assert out["spent_usd"] == 0
    assert out["cases"]


def test_portable_install_and_restore_are_scoped(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(scav, "HOME", tmp_path)
    monkeypatch.setattr(scav, "CODEX", tmp_path / ".codex")
    monkeypatch.setattr(scav, "STATE", tmp_path / "state")
    claude = tmp_path / ".claude"
    project = make_plugin(tmp_path, "project", {
        ".agents/skills/demo/SKILL.md": "---\nname: demo\ndescription: Check PDF\n---\n",
        ".agents/skills/demo/references/sample.md": "example"
    })
    skill = project / ".agents/skills/demo/SKILL.md"
    scav.install_skill(f"file:{skill}", "claude", "user", project, claude=claude, trial=True)
    target = claude / "skills/demo"
    assert (target / "references/sample.md").read_text() == "example"
    assert json.loads((target / ".scav-install.json").read_text())["trial"]
    with pytest.raises(SystemExit, match="already exists"):
        scav.install_skill(f"file:{skill}", "claude", "user", project, claude=claude)
    scav.remove_skill("demo", "claude", "user", project, claude=claude)
    assert skill.is_file() and not target.exists()
    target.mkdir()
    with pytest.raises(SystemExit, match="managed"):
        scav.remove_skill("demo", "claude", "user", project, claude=claude)
    assert target.is_dir()
    capsys.readouterr()


def test_bootstrap_places_skill_and_runner_in_native_roots(tmp_path, monkeypatch):
    monkeypatch.setattr(scav, "HOME", tmp_path)
    monkeypatch.setattr(scav, "CODEX", tmp_path / ".codex")
    monkeypatch.setattr(scav, "STATE", tmp_path / "state")
    monkeypatch.delenv("GEMINI_CLI_HOME", raising=False)
    for runtime, folder in (("claude", ".claude"), ("codex", ".agents"), ("gemini", ".gemini")):
        scav.install_skill(None, runtime, "user", tmp_path, claude=tmp_path / ".claude")
        target = tmp_path / folder / "skills/find-missing-skill"
        assert (target / "SKILL.md").is_file()
        assert (target / "scripts/scav.py").is_file()


def test_publication_error_rolls_back_replaced_files(tmp_path, monkeypatch):
    claude, dest, sel = scav_setup(tmp_path, monkeypatch, {"p": {
        "skills/a/SKILL.md": "---\nname: a\ndescription: alpha\n---\nold\n",
        "skills/b/SKILL.md": "---\nname: b\ndescription: beta\n---\n"
    }})
    scav.add(["skill:p:a"], [], claude=claude, dest=dest, trial=True)
    old = scav.load_manifest()
    live = dest / "skills/a/SKILL.md"
    registry = json.loads((claude / "plugins/installed_plugins.json").read_text())
    root = Path(registry["plugins"]["p@m"][0]["installPath"])
    original = root / "skills/a/SKILL.md"
    original.write_text(original.read_text().replace("old", "new"))
    replace = scav.os.replace

    def fail_late(src, target):
        if Path(target) == dest / "skills/b" and "stage" in Path(src).parts:
            raise OSError("publication failed")
        return replace(src, target)

    monkeypatch.setattr(scav.os, "replace", fail_late)
    with pytest.raises(OSError, match="publication failed"):
        scav.add(["skill:p:b"], [], claude=claude, dest=dest)
    assert live.read_text().endswith("old\n")
    assert not (dest / "skills/b").exists()
    assert scav.load_manifest() == old
    assert not (scav.STATE / "generation.json").exists()


def test_only_reviewed_fetched_revision_is_installed(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.setattr(scav, "HOME", tmp_path)
    monkeypatch.setattr(scav, "STATE", tmp_path / "state")
    claude = tmp_path / ".claude"
    source = make_plugin(scav.STATE / "github", "owner__repo", {
        "skills/a/SKILL.md": "---\nname: a\ndescription: alpha\n---\n"
    })
    def git(*args):
        return subprocess.check_output(["git", "-C", str(source), *args], text=True).strip()

    git("init", "-q")
    git("add", "skills")
    git("-c", "user.name=Scav Test", "-c", "user.email=scav@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", "test fixture")
    revision = git("rev-parse", "HEAD")
    id_ = "skill:github:owner/repo:a:skills/a"
    with pytest.raises(SystemExit, match="requires the reviewed commit"):
        scav.install_skill(id_, "claude", "user", tmp_path, claude=claude)
    with pytest.raises(SystemExit, match="differs"):
        scav.install_skill(id_, "claude", "user", tmp_path, claude=claude, revision="0" * 40)
    scav.install_skill(id_, "claude", "user", tmp_path, claude=claude, revision=revision)
    assert (claude / "skills/a/SKILL.md").is_file()

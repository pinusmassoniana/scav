import json
from pathlib import Path

import pytest

from test_scav import make_plugin, scav, scav_setup


@pytest.fixture
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setattr(scav, "HOME", tmp_path)
    monkeypatch.setattr(scav, "CODEX", tmp_path / ".codex")
    monkeypatch.setattr(scav, "STATE", tmp_path / "scav-state")
    monkeypatch.setenv("GEMINI_CLI_HOME", str(tmp_path))
    return tmp_path


def test_codex_suggests_reviewing_import_of_disabled_claude_skill(isolated_home, capsys):
    home = isolated_home
    claude = home / ".claude"
    plugin = make_plugin(home, "source", {"skills/pdf-check/SKILL.md":
        "---\nname: pdf-check\ndescription: Check PDF figures\n---\n"})
    registry = claude / "plugins/installed_plugins.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"plugins": {"docs@market": [{"installPath": str(plugin)}]}}))
    scav.find("PDF", runtime="codex", cwd=home, claude=claude, json_output=True)
    row, = json.loads(capsys.readouterr().out)
    assert row["action"] == "review_import"
    assert row["availability"] == "elsewhere"
    assert row["reason"]["name_terms"] == ["pdf"]
    assert row["pid"] == "docs@market"
    assert not (home / ".agents/skills").exists()


def test_gemini_local_skill_requires_a_catalog_check_until_confirmed(isolated_home, capsys):
    home = isolated_home
    path = make_plugin(home, "project", {".gemini/skills/pdf-check/SKILL.md":
        "---\nname: pdf-check\ndescription: Check PDF figures\n---\n"}) / ".gemini/skills/pdf-check/SKILL.md"
    options = dict(runtime="gemini", cwd=home / "project", claude=home / ".claude", json_output=True)
    scav.find("pdf-check", **options)
    row, = json.loads(capsys.readouterr().out)
    assert row["action"] == "reload_catalog"
    assert row["availability"] == "unverified"
    assert row["reason"]["exact_name"]
    scav.find("pdf-check", active=[str(path.resolve())], **options)
    row, = json.loads(capsys.readouterr().out)
    assert row["action"] == "invoke"
    assert row["availability"] == "confirmed"
    assert path.is_file()


def test_github_actions_distinguish_listing_and_checkout(isolated_home, monkeypatch, capsys):
    home = isolated_home
    remote = {"id": "gh:example/tools:skills/pdf/SKILL.md", "pid": "example/tools",
              "name": "pdf", "kind": "skill", "status": "github ★5 pushed 2026-01-01",
              "path": "skills/pdf/SKILL.md", "desc": "check PDF", "tok": "-"}
    monkeypatch.setattr(scav, "github_entries", lambda *args: [remote])
    options = dict(runtime="codex", cwd=home, claude=home / ".claude", json_output=True)
    scav.find("PDF", github=True, **options)
    row, = json.loads(capsys.readouterr().out)
    assert row["action"] == "request_fetch"
    source = make_plugin(scav.STATE / "github", "example__tools", {
        "skills/pdf/SKILL.md": "---\nname: pdf\ndescription: check PDF\n---\n",
        "skills/pdf/scripts/check.py": "print('fixture')\n",
    })
    scav.find("PDF", **options)
    row, = json.loads(capsys.readouterr().out)
    assert row["action"] == "review_install"
    assert row["availability"] == "not_installed"
    assert "approval" in row["next_action"].lower()
    assert Path(row["path"]) == source / "skills/pdf/SKILL.md"
    assert not (home / ".agents/skills").exists()


def test_same_name_alternative_survives_search_limit(isolated_home, capsys):
    home = isolated_home
    rel = "skills/pdf/SKILL.md"
    md = "---\nname: pdf\ndescription: Verify PDF files\n---\n"
    make_plugin(home, ".agents", {rel: md})
    make_plugin(home, ".codex", {rel: md.replace("Verify PDF files", "Extract metadata")})
    scav.find("verify", limit=1, runtime="codex", cwd=home, claude=home / ".claude", json_output=True)
    row, = json.loads(capsys.readouterr().out)
    alternate, = row["alternatives"]
    assert row["id"] != alternate["id"]
    assert {row["pid"], alternate["pid"]} == {"agents:user", "codex:user"}


def test_portable_trials_use_explicit_marks_and_scope(isolated_home, capsys):
    home = isolated_home
    claude = home / ".claude"
    project = make_plugin(home, "project", {".agents/skills/demo/SKILL.md":
        "---\nname: demo\ndescription: Fixture skill\n---\n"})
    source = project / ".agents/skills/demo/SKILL.md"
    for scope in ("user", "workspace"):
        scav.install_skill(f"file:{source}", "gemini", scope, project, claude=claude, trial=True)
    capsys.readouterr()

    opts = dict(runtime="gemini", cwd=project, claude=claude)
    scav.trials(**opts, json_output=True)
    entries = json.loads(capsys.readouterr().out)
    assert {row["scope"] for row in entries} == {"user", "workspace"}
    assert all(row["source"] == f"file:{source}" and not row["used"] for row in entries)

    scav.update_trial("mark-used", "demo", scope="workspace", **opts)
    scav.update_trial("mark-used", "demo", scope="workspace", **opts)
    scav.update_trial("keep-trial", "demo", scope="workspace", **opts)
    capsys.readouterr()
    receipt = json.loads((project / ".gemini/skills/demo/.scav-install.json").read_text())
    assert receipt["used"] and not receipt["trial"]
    with pytest.raises(SystemExit, match="not a trial"):
        scav.update_trial("remove-trial", "demo", scope="workspace", **opts)
    scav.update_trial("remove-trial", "demo", scope="user", **opts)
    assert not (home / ".gemini/skills/demo").exists()
    assert (project / ".gemini/skills/demo/SKILL.md").is_file()
    assert source.is_file()


def test_claude_plugin_trials_keep_manual_marks_across_rebuilds(tmp_path, monkeypatch, capsys):
    claude, dest, _ = scav_setup(tmp_path, monkeypatch, {"p": {
        "skills/demo/SKILL.md": "---\nname: demo\ndescription: Fixture skill\n---\n",
    }})
    id_ = "skill:p@m:demo"
    scav.add([id_], [], claude=claude, dest=dest, trial=True)
    opts = dict(runtime="claude", scope="plugin", cwd=tmp_path, claude=claude)
    scav.update_trial("mark-used", id_, **opts)
    scav.apply({"keep": [id_]}, claude=claude, dest=dest)
    capsys.readouterr()
    scav.trials(**opts, json_output=True)
    row, = json.loads(capsys.readouterr().out)
    assert row["id"] == id_ and row["used"]
    scav.update_trial("keep-trial", id_, **opts)
    scav.trials(**opts, json_output=True)
    assert json.loads(capsys.readouterr().out.splitlines()[-1]) == []
    assert (dest / "skills/demo/SKILL.md").is_file()
    assert scav.load_pins()


def test_claude_plugin_remove_trial_keeps_other_trial_and_marks(tmp_path, monkeypatch, capsys):
    claude, dest, _ = scav_setup(tmp_path, monkeypatch, {"p": {
        "skills/first/SKILL.md": "---\nname: first\ndescription: First fixture skill\n---\n",
        "skills/second/SKILL.md": "---\nname: second\ndescription: Second fixture skill\n---\n",
    }})
    first, second = "skill:p@m:first", "skill:p@m:second"
    scav.add([first, second], [], claude=claude, dest=dest, trial=True)
    opts = dict(runtime="claude", scope="plugin", cwd=tmp_path, claude=claude)
    scav.update_trial("mark-used", second, **opts)
    scav.update_trial("remove-trial", first, **opts)
    capsys.readouterr()
    scav.trials(**opts, json_output=True)
    row, = json.loads(capsys.readouterr().out)
    assert row["id"] == second and row["used"]
    assert not (dest / "skills/first").exists()
    assert (dest / "skills/second/SKILL.md").is_file()

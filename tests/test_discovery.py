import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_scav import scav

import discovery as d  # noqa: E402


@pytest.fixture
def home(tmp_path):
    root = tmp_path / ".agents/skills"
    for name, desc in [
        ("review", "Review code"),
        ("accessibility", "Audit web accessibility"),
        ("slides", "Create presentations"),
        ("writer", "improve text"),
        ("review-copy", "Review code"),
    ]:
        p = root / name / "SKILL.md"
        p.parent.mkdir(parents=True)
        p.write_text(
            f"---\nname: {name}\ndescription: {desc}\n---\n"
            + (
                "Review code thoroughly. Verify errors and examples. " * 3
                if name.startswith("review")
                else "An OCR mention in an unrelated guide"
                if name == "writer"
                else "Steps"
            )
        )
    return tmp_path


def run(home, *args, ok=True):
    env = dict(
        os.environ,
        HOME=str(home),
        CODEX_HOME=str(home / ".codex"),
        GEMINI_CLI_HOME=str(home),
        CLAUDE_CONFIG_DIR=str(home / ".claude"),
    )
    p = subprocess.run(
        [sys.executable, scav.__file__, *map(str, args)],
        env=env,
        cwd=home,
        capture_output=True,
        text=True,
    )
    if not ok:
        assert p.returncode != 0
        return p.stderr
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout) if p.stdout.startswith(("[", "{")) else p.stdout.strip()


@pytest.mark.parametrize("runtime", scav.RUNTIMES)
@pytest.mark.parametrize(
    "query,expected",
    [
        ("ревью кода", "review"),
        ("проверить доступность сайта", "accessibility"),
        ("сделай презентацию", "slides"),
        ("распознать текст в PDF", None),
    ],
)
def test_queries(home, runtime, query, expected):
    rows = run(home, "private", query, "--runtime", runtime, "--json")
    assert [r["name"] for r in rows] == ([expected] if expected else [])
    assert not (home / ".scav").exists()
    if expected == "review":
        assert rows[0]["alternatives"][0]["id"].endswith("review-copy/SKILL.md")


def test_external_privacy_and_filter(home, monkeypatch):
    from types import SimpleNamespace

    a = SimpleNamespace(
        cmd="find",
        runtime="codex",
        model="",
        threshold=0.48,
        trusted=[],
        limit=4,
        cwd=home,
        root=[],
        active=[],
    )
    queries = []

    def github(q, *args, **kw):
        queries.append(q)
        return [
            dict(
                id="gh:" + name,
                name=name,
                kind="skill",
                pid="test/repo",
                status="github",
                desc="Review code",
                _text=body,
            )
            for name, body in [
                ("review", "x"),
                ("fresh", "new"),
                ("fork", "Review code thoroughly. Verify errors and examples. " * 3),
            ]
        ]

    monkeypatch.setattr(scav, "github_entries", github)
    from functools import partial

    monkeypatch.setattr(scav, "find", partial(scav.find, claude=home / ".claude"))
    monkeypatch.setattr(scav, "HOME", home)
    monkeypatch.setattr(scav, "CODEX", home / ".codex")
    monkeypatch.setattr(scav, "STATE", home / ".scav")
    monkeypatch.setattr(scav, "inventory", lambda *args, **kw: [])
    monkeypatch.setenv("GEMINI_CLI_HOME", str(home))
    with d.database(home / ".scav") as db:
        local = d.local_rows(scav, a, db)
        for mode in ("internal", "private", "auto"):
            assert d.search(scav, a, db, local, "ревью кода", mode)
        assert not queries
        result = d.search(scav, a, db, local, "ревью кода secretProject", "external")
        assert [r["name"] for r in result] == ["fresh"]
        assert queries == ["review code"]
        assert {
            r["source"] for r in d.search(scav, a, db, local, "ревью кода", "both")
        } == {"internal", "external"}


@pytest.mark.parametrize("runtime", scav.RUNTIMES)
def test_benchmark_and_revision(home, runtime):
    cases = home / "cases.json"
    cases.write_text(
        '[{"prompt":"Which color?","contains":["blue"],"exclude":["red"]}]'
    )
    args = [
        "benchmark",
        "code review",
        "--runtime",
        runtime,
        "--model",
        "m",
        "--cases",
        cases,
        "--skill",
        "review",
    ]
    plan = run(home, *args)
    assert plan["automatic_calls"] == 0 and plan["calls"] == 2
    answers = home / "answers.json"
    key = next(k for k in plan["arms"] if k != "baseline")
    answers.write_text(
        json.dumps(
            {
                "plan_id": plan["plan_id"],
                "answers": {"baseline": ["red blue"], key: ["blue"]},
            }
        )
    )
    for _ in range(2):
        result = run(home, *args, "--answers", answers, "--record")
        assert result[key]["delta"] == 1
    find = ["internal", "code review", "--runtime", runtime, "--model", "m", "--json"]
    assert run(home, *find)[0]["evidence"]["n"] == 1
    p = home / ".agents/skills/review/scripts/test.py"
    p.parent.mkdir()
    p.write_text("pass")
    assert run(home, *find)[0]["evidence"] is None
    assert "do not match" in run(home, *args, "--answers", answers, ok=False)


def test_lifecycle(home):
    path = home / ".agents/skills/review/SKILL.md"
    args = ["--runtime", "claude"]
    installed = Path(run(home, "install-skill", "file:" + str(path), *args))
    original = installed.read_bytes()
    path.write_text(path.read_text() + "\nChanged")
    (change,) = run(home, "updates", *args)
    assert change["changed"] == ["SKILL.md"]
    assert "Source changed" in run(
        home, "upgrade", "review", *args, "--source-hash", "bad", ok=False
    )
    run(home, "upgrade", "review", *args, "--source-hash", change["source_hash"])
    assert installed.read_bytes() == path.read_bytes()
    run(home, "rollback", "review", *args)
    assert installed.read_bytes() == original
    installed.write_text("edited")
    assert "Local edits" in run(
        home,
        "upgrade",
        "review",
        *args,
        "--source-hash",
        change["source_hash"],
        ok=False,
    )


def test_plan_and_gaps(home):
    assert [
        r["skill"]["name"] for r in run(home, "compose", "ревью кода; презентация")
    ] == ["review", "slides"]
    tasks = home / "tasks.json"
    tasks.write_text('["code review","unknown","unknown"]')
    assert run(home, "gaps", "--tasks", tasks) == [
        {"task": "unknown", "count": 2, "best": []}
    ]
    assert run(home, "index")["indexed"] == 5
    report = run(home, "doctor")
    assert report["issues"] and report["version"] == d.VERSION
    assert run(home, "better", "review", "--json") == []


def test_sync_roundtrip(home):
    path = home / ".agents/skills/review/SKILL.md"
    args = ["--runtime", "claude"]
    run(home, "install-skill", "file:" + str(path), *args)
    manifest = home / "manifest"
    run(home, "sync", *args, "--export", manifest)
    run(home, "remove-skill", "review", *args)
    check = ["sync", *args, "--manifest", manifest]
    assert run(home, *check)["status"]["review"] == "missing"
    assert run(home, *check, "--apply")["status"]["review"] == "installed"
    assert run(home, *check)["status"]["review"] == "same"


def test_semantic_vectors(home):
    vectors = home / "vec.json"
    vectors.write_text('{"inspection":[1,0],"review":[1,0],"code":[1,0]}')
    (home / ".scav").mkdir()
    (home / ".scav/config.toml").write_text(f'[search]\nvectors="{vectors}"\n')
    results = run(home, "internal", "inspection", "--json")
    assert results[0]["reason"]["similarity"] == 1


def test_transport(home):
    path = home / ".agents/skills/review/SKILL.md"
    run(home, "install-skill", "file:" + str(path), "--runtime", "claude")
    manifest = home / "manifest"
    bundle = home / "transport"
    run(home, "sync", "--runtime", "claude", "--export", manifest, "--bundle", bundle)
    elsewhere = home / "remote"
    elsewhere.mkdir()
    args = ["sync", "--runtime", "gemini", "--manifest", manifest, "--root", bundle]
    assert run(elsewhere, *args, "--apply")["status"]["review"] == "installed"
    assert run(elsewhere, *args)["status"]["review"] == "same"


def test_shared_link_prefers_current_client(home):
    claude = home / ".claude/skills"
    claude.mkdir(parents=True)
    (claude / "accessibility").symlink_to(home / ".agents/skills/accessibility")
    for client in ("codex", "gemini", "claude"):
        first = run(
            home, "internal", "web accessibility", "--runtime", client, "--json"
        )[0]
        assert first["pid"] == ("claude:user" if client == "claude" else "agents:user")
        assert first["action"] != "review_import"


@pytest.mark.parametrize("runtime", scav.RUNTIMES)
def test_blind_harness(home, runtime):
    cases = home / "cases.json"
    cases.write_text('[{"prompt":"color?","contains":["blue"]}]')
    runner = home / "harness"
    runner.write_text(f"""#!{sys.executable}
import json,sys
item=json.load(sys.stdin)
assert set(item)=={{"runtime","model","prompt","instructions"}}
assert item["runtime"]=="{runtime}"
print("blue" if item["instructions"] else "red")
""")
    runner.chmod(0o700)
    args = [
        "benchmark",
        "code review",
        "--runtime",
        runtime,
        "--model",
        "m",
        "--cases",
        cases,
        "--skill",
        "review",
        "--runner",
        runner,
    ]
    assert "budget" in run(home, *args, "--max-calls", "1", ok=False)
    assert sorted(
        r["delta"] for r in run(home, *args, "--max-calls", "2").values()
    ) == [0, 1]

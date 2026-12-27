"""Portable discovery and offline quality measurements. Never import candidate code."""

import collections
import contextlib
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

VERSION = "0.9.1"
MODES = ("internal", "external", "both", "auto", "private")
COMMANDS = (
    *MODES,
    "doctor",
    "compose",
    "better",
    "gaps",
    "benchmark",
    "record",
    "updates",
    "upgrade",
    "rollback",
    "sync",
    "index",
)
# The only terms eligible for automatic transmission. Never forward a raw prompt.
CONCEPTS = {
    "code": "код программир coding",
    "review": "ревью реценз reviewing",
    "audit": "аудит auditing",
    "accessibility": "доступност a11y wcag",
    "web": "сайт веб website webpage",
    "performance": "скорост производительн быстр оптимизац optimization optimize",
    "mobile": "мобил телефон smartphone",
    "presentation": "презент слайд pptx slides presentations",
    "ocr": "распоз сканир scanned tesseract",
    "pdf": "пдф",
    "spreadsheet": "таблиц excel xlsx spreadsheets",
    "text": "текст",
    "russian": "русск",
    "translation": "перевод перевест translate",
    "proofread": "вычит корректур proofreading",
    "edit": "редакт editing",
    "document": "документ docx documents",
    "security": "безопас уязвим vulnerability",
    "database": "базаданн databases",
    "postgres": "postgresql постгрес",
    "sql": "запрос queries query",
    "design": "дизайн макет проектиров",
    "frontend": "фронтенд интерфейс ui",
    "test": "тестир тесты testing tests",
    "deploy": "деплой разверт развёрт deployment",
    "network": "сетев сеть сети networking",
    "monitoring": "мониторинг наблюдаем observability",
    "debug": "отлад исправ debugging",
    "image": "изображ картин images",
    "video": "видео",
    "analysis": "анализ аналитик analytics",
    "search": "поиск найти",
    "contract": "договор контракт",
    "landing": "лендинг",
    "report": "отчет отчёт",
    "python": "питон",
    "react": "реакт",
    "typescript": "тайпскрипт",
    **dict.fromkeys(
        "javascript docker proxmox kubernetes git github linux ios android swift node api html css redis vue terraform rust java".split(),
        "",
    ),
}
IGNORE = set(
    "сделай сделайте проверь проверить проверка проведи провести создать создай нужен нужно найди для как мне мой моего на по из под сайтами the and for with this skill skills best check please".split()
)
ALIASES = {a: k for k, words in CONCEPTS.items() for a in words.split() if a.isascii()}
PREFIX = [
    (a, k) for k, words in CONCEPTS.items() for a in words.split() if not a.isascii()
]


def terms(text):
    out = set()
    for word in re.findall(r"[^\W\d_][^\W_]*", text.casefold()):
        if len(word) < 2 or word in IGNORE:
            continue
        if word.isascii():
            out.add(ALIASES.get(word, word))
        else:
            out.add(next((k for a, k in PREFIX if word.startswith(a)), word))
    return out


def digest(data):
    return hashlib.sha256(data).hexdigest()


def body(text):
    return re.sub(
        r"\A---\s*\n.*?\n---[ \t]*(?:\n|$)", "", text, count=1, flags=re.S
    ).strip()


def inspect_text(text):
    content = body(text)
    flags = {
        "steps": r"(?m)^\s*(?:\d+[.)]|## |[-*] )",
        "verification": r"verify|validate|test|провер",
        "exceptions": r"error|fail|fallback|ошиб|если",
        "examples": r"example|пример|```",
        "substance": r"(?s).{300}",
    }
    risks = {
        "shell": r"\b(?:sudo|bash|powershell|eval|chmod)\b",
        "network": r"https?://|\b(?:curl|wget)\b",
        "credentials": r"\.ssh/|\.env\b|api[_-]?key|access.token",
        "override": r"ignore (?:all |any )?(?:previous|prior)|игнорируй .*инструкц",
        "automatic_actions": r"(?m)^(?:hooks|allowed-tools):|\brm\s+-rf",
    }
    return {
        "terms": sorted(terms(content)),
        "revision": digest(text.encode()),
        "fingerprint": digest(
            " ".join((content if len(content) > 80 else text).split()).encode()
        ),
        "checks": [k for k, p in flags.items() if re.search(p, content, re.I)],
        "risks": [k for k, p in risks.items() if re.search(p, text, re.I)],
    }


@contextlib.contextmanager
def database(state, private=False):
    if not private:
        state.mkdir(mode=0o700, exist_ok=True)
    with contextlib.closing(
        sqlite3.connect(
            ":memory:" if private else state / "discovery.sqlite3", timeout=15
        )
    ) as db:
        with db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS docs(path TEXT PRIMARY KEY,stamp TEXT,data TEXT)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS results(runtime,model,revision,task,passed,tokens,fixes,delta,run UNIQUE)"
            )
            try:
                db.execute(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(path UNINDEXED,terms)"
                )
            except sqlite3.OperationalError:
                pass
            yield db


def analyze(db, row):
    if "_text" in row:
        return inspect_text(row["_text"])
    if row["kind"] != "skill" or not row.get("path"):
        return None
    path = Path(row["path"])
    try:
        if not path.is_absolute() or not path.is_file():
            return None
        stat = path.stat()
        if stat.st_size > 2_000_000:
            return None
        stamp = f"{VERSION}:{stat.st_mtime_ns}:{stat.st_ctime_ns}:{stat.st_size}"
        key = str(path.resolve())
        hit = db.execute(
            "SELECT data FROM docs WHERE path=? AND stamp=?", (key, stamp)
        ).fetchone()
        if hit:
            info = json.loads(hit[0])
        else:
            info = inspect_text(path.read_text(errors="replace"))
            db.execute(
                "INSERT OR REPLACE INTO docs VALUES(?,?,?)",
                (key, stamp, json.dumps(info)),
            )
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='words'").fetchone():
                db.execute("DELETE FROM words WHERE path=?", (key,))
                db.execute(
                    "INSERT INTO words VALUES(?,?)", (key, " ".join(info["terms"]))
                )
        if (path.parent / "scripts").is_dir():
            info["risks"].append("bundled_scripts")
        return info
    except (OSError, ValueError):
        return None


def evidence(db, runtime, model, revision, task):
    n, passed, delta, tokens, fixes = db.execute(
        "SELECT count(*),sum(passed),avg(delta),avg(tokens),avg(fixes) FROM results "
        "WHERE runtime=? AND model=? AND revision=? AND task=?",
        (runtime, model, revision, task),
    ).fetchone()
    if n:
        return dict(n=n, passed=passed, delta=delta, tokens=tokens, fixes=fixes)


def vector(words, vectors):
    # Optional local word embeddings, no model downloads or network provider.
    selected = [vectors[w] for w in sorted(words) if w in vectors]
    if not selected:
        return ()
    values = tuple(map(sum, zip(*selected, strict=True)))
    norm = math.sqrt(sum(x * x for x in values)) or 1
    return tuple(x / norm for x in values)


def rank(db, rows, need, runtime, model, threshold, trusted=(), vectors=None):
    query = terms(need)
    qv = vector(query, vectors or {})
    focus = query - {"text", "web", "document", "code", "audit", "review"}
    if "accessibility" in query:
        focus = {"accessibility"}
    if "ocr" in query:
        focus = {"ocr"}
    if "review" in query and "code" in query:
        focus.add("review")
    matches = set()
    if (
        query
        and db.execute("SELECT 1 FROM sqlite_master WHERE name='words'").fetchone()
    ):
        expr = " OR ".join(f'"{t}"' for t in sorted(query)[:32])
        matches = {
            r[0]
            for r in db.execute("SELECT path FROM words WHERE words MATCH ?", (expr,))
        }
    found = []
    for c in rows:
        meta = c.get("_info") or {}
        title, desc = terms(c["name"]), terms(c["desc"])
        content = set(meta.get("terms", []))
        exact = c["name"].casefold().replace(
            "-", " "
        ) == need.strip().casefold().replace("-", " ")
        similarity = 0
        if qv:
            doc = vector(title | desc, vectors)
            if doc:
                similarity = sum(x * y for x, y in zip(qv, doc, strict=True))
        semantic = similarity >= 0.83 and not query & {"ocr", "contract"}
        primary = query & (title | desc)
        secondary = (query & content) - primary
        if (
            not exact
            and not semantic
            and (
                not (primary or secondary)
                or (focus and not focus & (primary | secondary))
            )
        ):
            continue
        # Incidental mentions in a long manual are weak evidence of a capability.
        if not exact and not semantic and not primary and len(secondary) < 2:
            continue
        if (
            not exact
            and "ocr" in query
            and "ocr" not in primary
            and not ({"pdf", "image"} & primary and "ocr" in secondary)
        ):
            continue
        if (
            not exact
            and "contract" in query
            and "договор" in need.casefold()
            and not re.search(
                r"legal|lawyer|agreement|договор|юридич",
                c["desc"] + " " + c["name"],
                re.I,
            )
        ):
            continue
        coverage = (len(primary) + 0.58 * len(secondary)) / max(1, len(query))
        if (
            not exact
            and not semantic
            and (
                coverage < threshold
                or not primary
                and len(secondary) < 2
                and not focus & secondary
            )
        ):
            continue
        if semantic:
            coverage = max(coverage, 0.8 * similarity)
        ev = evidence(db, runtime, model, meta.get("revision"), task_key(need))
        score = (
            60 * coverage
            + 15 * len(query & title) / max(1, len(query))
            + 2 * len(meta.get("checks", []))
        )
        score += (
            5
            if c["availability"] == "confirmed"
            else 3
            if c["status"] in ("on", "in-scav", "local")
            else 0
        )
        if focus and focus == title:
            score += 5
        if title == query:
            score += 8
        if {"code", "review"} <= query:
            if title in ({"review"}, {"code", "review"}):
                score += 12
            if title & {"receiving", "requesting"} and not title & query & {
                "receiving",
                "requesting",
            }:
                score -= 15
        score += 2 if c["pid"].split("/")[0] in trusted else 0
        score += 1 if c.get("path") in matches and secondary else 0
        if ev:
            score += (
                10
                * max(
                    -1,
                    min(
                        1,
                        ev["delta"]
                        if ev["delta"] is not None
                        else 2 * ev["passed"] / ev["n"] - 1,
                    ),
                )
                * min(1, ev["n"] / 4)
            )
        c.update(
            score=round(min(100, score), 2),
            relevance=round(coverage, 3),
            evidence=ev,
            checks=meta.get("checks", []),
            risks=meta.get("risks", []),
            revision=meta.get("revision"),
            reason=dict(
                exact_name=exact,
                similarity=round(similarity, 3),
                name_terms=sorted(query & title),
                description_terms=sorted(query & desc),
                body_terms=sorted(secondary),
            ),
        )
        if c["risks"] and c["action"] == "invoke":
            c.update(
                action="review_risks",
                next_action="Review flagged instructions before use.",
            )
        found.append(c)
    return sorted(
        found, key=lambda c: (not c["reason"]["exact_name"], -c["score"], c["id"])
    )


def task_key(need):
    return digest(" ".join(sorted(terms(need))).encode())


def local_rows(s, a, db):
    rows = s.find(
        "",
        runtime="all",
        cwd=a.cwd,
        extra_roots=a.root,
        active=a.active,
        collect=True,
        preferred=a.runtime,
    )
    for c in rows:
        pid = c["pid"]
        if a.runtime != "all":
            native = (
                pid.startswith(a.runtime + ":")
                or pid.startswith("agents:")
                and a.runtime in ("gemini", "codex")
                or a.runtime == "claude"
                and not c["id"].startswith("file:")
            )
            if not native and c["status"] != "fetched":
                c["status"] = "candidate"
            c["availability"], c["action"], c["next_action"] = s.find_action(
                c, a.runtime, c["availability"] == "confirmed"
            )
        c["source"] = "internal"
        c["_info"] = analyze(db, c)
        if c["_info"] and c.get("path"):
            # Key measurements by all instructions and accompanying assets, including scripts.
            c["_info"]["document_hash"] = c["_info"]["revision"]
            parent = Path(c["path"]).parent
            if (parent / "scripts").is_dir():
                try:
                    c["_info"]["revision"] = digest(
                        (c["_info"]["revision"] + tree_id(parent / "scripts")).encode()
                    )
                except (OSError, SystemExit):
                    c["_info"]["risks"].append("unverified_assets")
    return rows


def public(c):
    keys = "id pid kind name path status source action next_action availability reason score relevance checks risks revision evidence alternatives alias applied_path desc"
    return {k: c[k] for k in keys.split() if k in c}


def identity(c):
    return (c["kind"], c["name"].casefold()), (c.get("_info") or {}).get("fingerprint")


def unique(ranked, pool, limit):
    names, fingerprints, hits = set(), set(), []
    for c in ranked:
        name, fp = identity(c)
        if name in names or fp and fp in fingerprints:
            continue
        names.add(name)
        if fp:
            fingerprints.add(fp)
        c["alternatives"] = [
            {
                k: r[k]
                for k in (
                    "id",
                    "pid",
                    "path",
                    "status",
                    "action",
                    "availability",
                    "desc",
                )
                if k in r
            }
            for r in pool
            if r["id"] != c["id"]
            and (identity(r)[0] == name or fp and identity(r)[1] == fp)
        ]
        hits.append(public(c))
        if len(hits) >= limit:
            break
    return hits


def search(s, a, db, local, need, mode):
    if a.runtime in ("codex", "gemini"):
        local = [c for c in local if c["kind"] == "skill"]
    pool = local
    if a.cmd == "better":
        ref = select(local, need)
        need = (
            ref["name"].replace("-", " ")
            + " "
            + " ".join(sorted(terms(ref["desc"]) & CONCEPTS.keys())[:4])
        )
        pool = [
            c
            for c in local
            if identity(c)[0] != identity(ref)[0] and identity(c)[1] != identity(ref)[1]
        ]
    score = lambda rows: rank(
        db,
        rows,
        need,
        a.runtime,
        a.model,
        a.threshold,
        a.trusted,
        getattr(a, "vectors", None),
    )
    ranked = score(pool)
    if (
        mode in ("external", "both")
        or mode == "auto"
        and (
            not ranked
            or ranked[0]["relevance"] < 0.75
            or ranked[0]["score"] < 60
            or ranked[0]["risks"]
            or ranked[0]["action"] in ("review_import", "review_install")
        )
    ):
        remote = s.catalog_entries() if a.runtime in ("claude", "all") else []
        words = sorted(
            terms(need) & CONCEPTS.keys(),
            key=lambda w: (w in ("text", "web", "code"), w),
        )[:4]
        if words:
            try:
                remote += s.github_entries(
                    " ".join(words), min(a.limit, 8), skills_only=True
                )
            except (
                OSError,
                RuntimeError,
                ValueError,
                KeyError,
                TimeoutError,
                subprocess.SubprocessError,
            ) as e:
                print(f"GitHub unavailable: {type(e).__name__}", file=sys.stderr)
        else:
            print(
                "No approved public terms. Supply a generic topic or extend CONCEPTS.",
                file=sys.stderr,
            )
        names = {identity(c)[0] for c in local}
        known = {identity(c)[1] for c in local} - {None}
        new = []
        for c in remote:
            c.update(source="external", _info=analyze(db, c))
            c["availability"], c["action"], c["next_action"] = s.find_action(
                c, a.runtime, False
            )
            name, fp = identity(c)
            if name not in names and fp not in known:
                new.append(c)
        external = score(new)
        if mode == "external":
            return unique(external, new, a.limit)
        pool = pool + new
        if ranked and external and a.limit >= 2:
            # Reserve one slot per source even if the top N all come from one.
            first = sorted([ranked[0], external[0]], key=lambda c: -c["score"])
            ranked = first + score(pool)
        else:
            ranked = score(pool)
    return unique(ranked, pool, a.limit)


def select(local, key):
    rows = [c for c in local if c["id"] == key]
    if not rows:
        rows = [c for c in local if c["name"] == key]
    if len(rows) != 1 or not rows[0].get("_info"):
        raise SystemExit("Select one readable skill by exact ID. Use internal first.")
    return rows[0]


def save_result(db, a, revision, passed, delta=None, run=None):
    if a.runtime == "all" or not a.model:
        raise SystemExit("Supply --runtime and --model for measurements.")
    db.execute(
        "INSERT OR IGNORE INTO results VALUES(?,?,?,?,?,?,?,?,?)",
        (
            a.runtime,
            a.model,
            revision,
            task_key(a.need),
            int(passed),
            a.tokens,
            a.fixes,
            delta,
            run,
        ),
    )


def benchmark(db, a, local):
    cases = json.loads(a.cases.read_text())
    if (
        not isinstance(cases, list)
        or not cases
        or not all(
            isinstance(c, dict)
            and isinstance(c.get("prompt"), str)
            and isinstance(c.get("contains"), list)
            and c["contains"]
            and all(isinstance(t, str) and t.strip() for t in c["contains"])
            for c in cases
        )
    ):
        raise SystemExit(
            'Cases require [{"prompt":"...", "contains":["expected"], "exclude":[]}]'
        )
    arms = {"baseline": None}
    for key in a.skill:
        c = select(local, key)
        arms[c["id"]] = c["_info"]["revision"]
    plan = dict(
        runtime=a.runtime, model=a.model, task=task_key(a.need), arms=arms, cases=cases
    )
    plan_id = digest(json.dumps(plan, sort_keys=True).encode())
    if a.runner:
        if not a.model or not a.max_calls or len(cases) * len(arms) > a.max_calls:
            raise SystemExit(
                "Supply --model and a sufficient explicit --max-calls budget."
            )
        # Only an explicitly selected harness is executed. Do not pass the answer key.
        harness = a.runner.resolve(strict=True)
        responses = {key: [] for key in arms}
        for case in cases:
            for key, rev in arms.items():
                instructions = ""
                if rev:
                    c = select(local, key)
                    instructions = Path(c["path"]).read_text()
                    if digest(instructions.encode()) != c["_info"]["document_hash"]:
                        raise SystemExit("Instructions changed during comparison.")
                request = dict(
                    runtime=a.runtime,
                    model=a.model,
                    prompt=case["prompt"],
                    instructions=instructions,
                )
                with tempfile.TemporaryDirectory() as work:
                    proc = subprocess.run(
                        [str(harness)],
                        cwd=work,
                        input=json.dumps(request),
                        text=True,
                        capture_output=True,
                        timeout=180,
                    )
                if proc.returncode:
                    raise SystemExit("Benchmark harness failed. No outcomes recorded.")
                responses[key].append(proc.stdout)
        data = dict(plan_id=plan_id, answers=responses)
    elif not a.answers:
        return dict(
            plan_id=plan_id, **plan, calls=len(arms) * len(cases), automatic_calls=0
        )
    else:
        data = json.loads(a.answers.read_text())
    if data.get("plan_id") != plan_id or set(data["answers"]) != set(arms):
        raise SystemExit("Answers do not match this plan or revision.")
    scores = {}
    for arm, answers in data["answers"].items():
        if (
            len(answers) != len(cases)
            or not isinstance(answers, list)
            or not all(isinstance(x, str) for x in answers)
        ):
            raise SystemExit("One text answer per case and arm required.")
        scores[arm] = [
            int(
                all(t.casefold() in ans.casefold() for t in c["contains"])
                and not any(
                    t.casefold() in ans.casefold() for t in c.get("exclude", [])
                )
            )
            for c, ans in zip(cases, answers)
        ]
    result = {}
    for arm, rev in arms.items():
        deltas = [x - y for x, y in zip(scores[arm], scores["baseline"])]
        result[arm] = dict(
            passed=sum(scores[arm]), cases=len(cases), delta=sum(deltas) / len(cases)
        )
        if a.record and rev:
            for i, delta in enumerate(deltas):
                save_result(db, a, rev, scores[arm][i], delta, f"{plan_id}:{rev}:{i}")
    return result


def files(root):
    hashes = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if (
            any(x in (".git", "__pycache__", "node_modules") for x in rel.parts)
            or str(rel) == ".scav-install.json"
        ):
            continue
        if p.is_symlink() or not (p.is_file() or p.is_dir()):
            raise SystemExit(f"Review non-regular entry: {rel}")
        if p.is_file():
            hashes[str(rel)] = digest(p.read_bytes())
    return hashes


def tree_id(root):
    return digest(json.dumps(files(root), sort_keys=True).encode())


def managed(s, a):
    root = s.install_root(a.runtime, a.scope, a.cwd.resolve(), s.CLAUDE)
    for target in sorted(root.glob("*")):
        receipt = s.install_receipt(target, a.runtime)
        if receipt and (target / "SKILL.md").is_file():
            yield target, receipt


def candidate(s, a, local, receipt):
    key = receipt["source"]
    if key == "scav:helper":
        return None, None
    row = next((c for c in local if c["id"] == key), None)
    if not row or not row.get("_info"):
        return None, None
    rev = None
    if row["pid"].startswith("github:"):
        rev = subprocess.check_output(
            ["git", "-C", str(row["root"]), "rev-parse", "HEAD"], text=True
        ).strip()
    return Path(row["path"]).resolve().parent, rev


def updates(s, a, local):
    changes = []
    for target, receipt in managed(s, a):
        if receipt["source"] == "scav:helper":
            continue
        source, rev = candidate(s, a, local, receipt)
        row = dict(
            name=target.name,
            source=receipt["source"],
            installed=receipt.get("revision"),
            revision=rev,
        )
        if not source:
            changes.append(dict(row, status="source unavailable"))
            continue
        before, after = files(target), files(source)
        changed = sorted(
            k for k in before.keys() | after.keys() if before.get(k) != after.get(k)
        )
        if receipt.get("content_hash") and receipt["content_hash"] != tree_id(target):
            row["local_changes"] = True
        if rev and rev == receipt.get("revision") and not row.get("local_changes"):
            changed = []  # fetched copies have sanitized frontmatter
        changes.append(
            dict(
                row,
                changed=changed,
                source_hash=tree_id(source),
                risks=select(local, receipt["source"])["_info"]["risks"],
                status="review"
                if changed or rev != receipt.get("revision")
                else "current",
            )
        )
    return changes


def replace(s, a, local):
    root = s.install_root(a.runtime, a.scope, a.cwd.resolve(), s.CLAUDE)
    target = root / s.portable_name(a.name)
    receipt = s.install_receipt(target, a.runtime)
    if not receipt or receipt["source"] == "scav:helper":
        raise SystemExit("Choose a managed portable skill.")
    backups = root.parent / ".scav-backups" / a.runtime / target.name
    if backups.is_symlink():
        raise SystemExit("Refusing symlink backup directory.")
    backups.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        if a.cmd == "rollback":
            choices = sorted(
                p for p in backups.iterdir() if s.install_receipt(p, a.runtime)
            )
            if not choices:
                raise SystemExit("No backup.")
            stage = choices[-1]
        else:
            src, rev = candidate(s, a, local, receipt)
            if (
                receipt.get("content_hash")
                and tree_id(target) != receipt["content_hash"]
            ):
                raise SystemExit(
                    "Local edits detected. Preserve them before upgrading."
                )
            if not src or a.revision != rev or tree_id(src) != a.source_hash:
                raise SystemExit("Source changed. Review updates again.")
            with contextlib.redirect_stdout(None):
                s.install_skill(
                    receipt["source"],
                    a.runtime,
                    "workspace",
                    Path(tmp),
                    trial=receipt.get("trial", False),
                    extra_roots=[*a.root, src],
                    revision=rev,
                )
            stage = (
                s.install_root(a.runtime, "workspace", Path(tmp), s.CLAUDE)
                / target.name
            )
            if not stage.is_dir() or tree_id(src) != a.source_hash:
                raise SystemExit("Staged source changed or was renamed.")
        import time

        backup = backups / str(time.time_ns())
        os.rename(target, backup)
        try:
            os.rename(stage, target)
        except BaseException:
            os.rename(backup, target)
            raise
        return dict(installed=str(target), backup=str(backup))


def sync(s, a, local):
    # Exchange hashes by default. File transport requires explicit export and import.
    current = {t.name: tree_id(t) for t, _ in managed(s, a)}
    if a.export:
        if a.bundle:
            a.bundle.mkdir(mode=0o700)
            for target, _ in managed(s, a):
                if target.name == "find-missing-skill":
                    continue
                dest = a.bundle / target.name
                for rel in files(target):
                    (dest / rel).parent.mkdir(exist_ok=True, parents=True)
                    shutil.copy2(target / rel, dest / rel, follow_symlinks=False)
                if tree_id(dest) != current[target.name]:
                    raise SystemExit("Source changed during export.")
        with a.export.open("x") as f:
            json.dump(current, f, indent=2)
        return current
    expected = json.loads(a.manifest.read_text())
    report = {}
    for name, value in expected.items():
        s.portable_name(name)
        if name in current:
            report[name] = "same" if current[name] == value else "conflict"
            continue
        report[name] = "missing"
        if not a.apply or name == "find-missing-skill":
            continue
        matches = [
            c
            for c in local
            if c["kind"] == "skill"
            and c["name"] == name
            and c.get("_info")
            and c["id"].startswith("file:")
            and (c["pid"] == "extra" or c["pid"].endswith((":user", ":workspace")))
            and tree_id(Path(c["path"]).parent) == value
        ]
        if a.root:
            explicit = [
                c
                for c in matches
                if any(
                    Path(c["path"]).resolve().is_relative_to(root.resolve())
                    for root in a.root
                )
            ]
            if explicit:
                matches = explicit
        if len(matches) == 1:
            with contextlib.redirect_stdout(None):
                s.install_skill(
                    matches[0]["id"], a.runtime, a.scope, a.cwd, extra_roots=a.root
                )
            report[name] = "installed"
        else:
            report[name] = "review source"
    return dict(status=report, extra=sorted(current.keys() - expected.keys()))


def doctor(s, a, local):
    issues = []
    copies = {}
    for runtime in s.RUNTIMES:
        root = s.install_root(runtime, "user", a.cwd, s.CLAUDE)
        if runtime == "gemini" and not (root / "find-missing-skill").exists():
            root = s.HOME / ".agents/skills"
        folder = root / "find-missing-skill"
        copies[runtime] = str(folder)
        for name in ("scav.py", "discovery.py"):
            script = folder / "scripts" / name
            if (
                not script.is_file()
                or script.read_bytes() != Path(__file__).with_name(name).read_bytes()
            ):
                issues.append(f"{runtime}: stale or missing {name}")
        if not shutil.which(runtime):
            issues.append(f"{runtime}: CLI absent from PATH")
        if root.exists():
            issues.extend(
                f"broken link: {p}"
                for p in root.iterdir()
                if p.is_symlink() and not p.exists()
            )
    try:
        config = tomllib.loads((s.CODEX / "config.toml").read_text())
        if config.get("plugins", {}).get("scav@scav", {}).get("enabled"):
            issues.append("Codex Scav plugin overlaps shared helper")
    except (OSError, ValueError):
        issues.append("Codex config unavailable")
    try:
        entry = json.loads((s.CLAUDE / "plugins/installed_plugins.json").read_text())[
            "plugins"
        ]["scav@scav"][0]
        if (
            entry["version"] != VERSION
            or not (Path(entry["installPath"]) / "commands/scav.md").is_file()
        ):
            issues.append("Claude plugin version or command mismatch")
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        issues.append("Claude plugin missing")
    if not shutil.which("gh"):
        issues.append("gh unavailable for public search")
    dup = collections.Counter(c["name"] for c in local if c["kind"] == "skill")
    catalog = {}
    if a.live:
        for name, cmd in {
            "codex": ["codex", "debug", "prompt-input", "test"],
            "gemini": ["gemini", "skills", "list"],
            "claude": ["claude", "plugin", "list", "--json"],
        }.items():
            try:
                with tempfile.TemporaryDirectory() as td:
                    res = subprocess.run(
                        cmd,
                        cwd=td,
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        text=True,
                        timeout=60,
                    )
                if name == "claude":
                    ok = any(
                        p.get("id") == "scav@scav"
                        and p.get("enabled")
                        and p.get("version") == VERSION
                        for p in json.loads(res.stdout)
                    )
                elif name == "codex":
                    ok = (
                        "find-missing-skill" in res.stdout
                        and "scav:find-missing-skill" not in res.stdout
                    )
                else:
                    ok = bool(
                        re.search(r"find-missing-skill\s+\[Enabled\]", res.stdout)
                    )
                catalog[name] = bool(ok and not res.returncode)
            except (OSError, ValueError, subprocess.TimeoutExpired, AttributeError):
                catalog[name] = False
            if not catalog[name]:
                issues.append(name + ": catalog check failed")
    return dict(
        version=VERSION,
        helpers=copies,
        issues=issues,
        duplicates={k: v for k, v in dup.items() if v > 1},
        catalog=catalog or "Use doctor --live for native catalog checks",
        indexed=len(local),
    )


def register(sub, f, runtimes):
    for cmd in ("find", *COMMANDS):
        p = f if cmd == "find" else sub.add_parser(cmd)
        if cmd != "find":
            if cmd in (*MODES, "compose", "better", "benchmark", "record"):
                p.add_argument("need")
            p.add_argument("--runtime", choices=(*runtimes, "all"), default="all")
            p.add_argument("--cwd", type=Path, default=Path.cwd())
            p.add_argument("--root", type=Path, action="append", default=[])
            p.add_argument("--active", action="append", default=[])
            p.add_argument("--limit", type=int, default=8)
            p.add_argument("--json", action="store_true")
        p.add_argument("--model", default="")
        p.add_argument("--threshold", type=float)
        if cmd in ("find", "better", "compose"):
            p.add_argument("--mode", choices=MODES)
        if cmd in ("record", "benchmark"):
            p.add_argument(
                "--skill",
                required=True,
                action="append" if cmd == "benchmark" else "store",
            )
            p.add_argument("--tokens", type=int)
            p.add_argument("--fixes", type=int)
            if cmd == "record":
                p.add_argument("--result", choices=("pass", "fail"), required=True)
            else:
                p.add_argument("--cases", type=Path, required=True)
                source = p.add_mutually_exclusive_group()
                source.add_argument("--answers", type=Path)
                source.add_argument(
                    "--runner",
                    type=Path,
                    help="trusted executable reading one JSON request from stdin and returning text",
                )
                p.add_argument("--max-calls", type=int)
                p.add_argument("--record", action="store_true")
        if cmd == "doctor":
            p.add_argument("--live", action="store_true")
        if cmd == "gaps":
            p.add_argument("--tasks", type=Path, required=True)
        if cmd in ("updates", "upgrade", "rollback", "sync"):
            p.add_argument("--scope", choices=("workspace", "user"), default="user")
            if cmd in ("upgrade", "rollback"):
                p.add_argument("name")
            if cmd == "upgrade":
                p.add_argument("--source-hash", required=True)
                p.add_argument("--revision")
            if cmd == "sync":
                group = p.add_mutually_exclusive_group(required=True)
                group.add_argument("--export", type=Path)
                group.add_argument("--manifest", type=Path)
                p.add_argument("--apply", action="store_true")
                p.add_argument(
                    "--bundle",
                    type=Path,
                    help="export reviewed portable files alongside the manifest",
                )


def dispatch(s, a):
    config = s.STATE / "config.toml"
    opts = (
        tomllib.loads(config.read_text()).get("search", {}) if config.exists() else {}
    )
    mode = (
        a.cmd
        if a.cmd in MODES
        else getattr(a, "mode", None) or opts.get("mode", "internal")
    )
    if a.cmd == "sync" and ((a.bundle and not a.export) or (a.apply and a.export)):
        raise SystemExit("Use --bundle with --export, --apply with --manifest.")
    a.trusted = opts.get("trusted", [])
    a.vectors = (
        json.loads(Path(opts["vectors"]).expanduser().read_text())
        if opts.get("vectors")
        else {}
    )
    if a.threshold is None:
        a.threshold = opts.get("threshold", 0.48)
    if not 0 < a.threshold <= 1 or not 1 <= a.limit <= 100 or mode not in MODES:
        raise SystemExit("Check mode, threshold (0,1] and limit [1,100].")
    if (
        a.cmd in ("sync", "updates", "upgrade", "rollback", "record", "benchmark")
        and a.runtime == "all"
    ):
        raise SystemExit("Specify one --runtime.")
    with database(
        s.STATE, mode == "private" and a.cmd in (*MODES, "find", "compose", "better")
    ) as db:
        local = local_rows(s, a, db)
        if a.cmd == "doctor":
            result = doctor(s, a, local)
        elif a.cmd == "index":
            result = dict(indexed=sum(bool(c.get("_info")) for c in local))
        elif a.cmd == "record":
            rev = select(local, a.skill)["_info"]["revision"]
            save_result(db, a, rev, a.result == "pass")
            result = evidence(db, a.runtime, a.model, rev, task_key(a.need))
        elif a.cmd == "benchmark":
            result = benchmark(db, a, local)
        elif a.cmd == "gaps":
            tasks = json.loads(a.tasks.read_text())
            if not isinstance(tasks, list) or not all(
                isinstance(x, str) for x in tasks
            ):
                raise SystemExit("Provide a JSON list of selected task summaries.")
            result = []
            for task, n in collections.Counter(tasks).most_common():
                hits = search(s, a, db, local, task, "internal")
                if not hits or hits[0]["score"] < 60:
                    result.append(dict(task=task, count=n, best=hits[:1]))
        elif a.cmd == "sync":
            result = s.exclusive(sync)(s, a, local)
        elif a.cmd == "updates":
            result = updates(s, a, local)
        elif a.cmd in ("upgrade", "rollback"):
            result = s.exclusive(replace)(s, a, local)
        elif a.cmd == "compose":
            result = []
            used = set()
            for step in re.split(r"\s*(?:;|→|\+)\s*", a.need):
                hits = search(s, a, db, local, step, mode)
                pick = next((h for h in hits if h["name"] not in used), None)
                if pick:
                    used.add(pick["name"])
                result.append(
                    dict(
                        step=step,
                        skill=pick,
                        overlap=[
                            h["name"] for h in hits if h["name"] in used and h != pick
                        ],
                    )
                )
        else:
            if a.runtime != "claude":
                local = [c for c in local if c["kind"] == "skill" or a.runtime == "all"]
            result = search(s, a, db, local, a.need, mode)
            if not a.json:
                for c in result:
                    print(
                        c["score"],
                        c["source"],
                        c["id"],
                        c["action"],
                        ",".join(c["risks"]),
                        sep="\t",
                    )
                if not result:
                    print("No suitable match.")
                return
        print(json.dumps(result, ensure_ascii=False, indent=2))

#!/usr/bin/env python3
"""Markdown is the source of truth. Replay review events; draw study targets."""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import random
import re
import shutil
import subprocess
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, unquote
from uuid import UUID

import yaml

JST = timezone(timedelta(hours=9))
INTERVALS = [0, 1, 3, 7, 14, 30, 60]
RESULTS = {"correct", "wrong", "assisted", "skipped"}
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
RAW_LEAF = re.compile(r"^(?P<day>[0-9]{2})-[A-Za-z0-9][A-Za-z0-9_-]*-(?P<sha8>[0-9a-f]{8})$")
RAW_FIELDS = {"url", "author", "published", "fetched_at", "sha256", "license", "origin", "note"}
# These four existing AI starting cards retain active status during migration.
LEGACY_DRAFTED_IDS = {"CHEM-MOL-001", "CHEM-DENSITY-001", "BIO-NA-001", "BIO-DNA-002"}
ATLAS_MAX_LINES = 400
ATLAS_MAX_BYTES = 60_000
ATLAS_STALE = "atlas 过期，请运行 python tools/vault.py atlas"
GAPS_STALE = "gaps 过期，请运行 python tools/vault.py gap"
SYLLABUS_ID = re.compile(r"^(?:CH|BIO)-[0-9]{2,}$")
SELFCHECK_FIELDS = {"id", "type", "at", "knowledge_id", "knowledge_revision",
                    "questions", "correct", "mode"}
# Only these exact, continuously active starting versions predate selfchecks.
SELFCHECK_BASE = "4ad52d84fcd68f407b740d346fed102574b95eef"
LEGACY_SELFCHECK_FINGERPRINTS = {
    "BIO-DNA-002": "db09bcebce6d2192c3984ed0b31a0146d34b2647affaedfc3a1c394e6429f219",
    "BIO-NA-001": "a1b396e7eec1c1a654e0d07e2af1e456dbb790704d4fb31968b1ff79202521c3",
    "CHEM-DENSITY-001": "05566e744d56e4f7054614579f77a83edb24439f5583eac82269fd641a763edf",
    "CHEM-MOL-001": "e7f02f3df3d25b2d8e335543ebf833c5c1b18d8f6765ac57c79a8fdd6b5936df",
}


class UniqueLoader(yaml.SafeLoader):
    pass


def unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise ValueError(f"Duplicate YAML key: {key}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def read_note(path):
    text = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
    return parse_note(text, path)


def parse_note(text, label):
    match = re.match(r"\A---\n(.*?)\n---(?:\n|$)", text, re.S)
    if not match:
        raise ValueError(f"Missing YAML frontmatter: {label}")
    meta = yaml.load(match[1], Loader=UniqueLoader)
    if not isinstance(meta, dict):
        raise ValueError(f"Frontmatter must be a mapping: {label}")
    return meta, text[match.end():]


def write_note(path, meta, body):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False) + "---\n" + body
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(path)


def timestamp(value):
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    if dt.tzinfo is None:
        raise ValueError("Timestamp must include timezone, for example +09:00")
    return dt.astimezone(JST)


def safe_id(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError(f"Invalid stable ID: {value!r}")
    return value


def load_syllabus(root, required=False):
    """Read the human-owned Markdown tables without rewriting them."""
    path = Path(root) / "vault/system/Syllabus.md"
    if not path.is_file():
        if required:
            raise ValueError("Missing vault/system/Syllabus.md")
        return {}  # Standalone old-format/empty fixtures may omit the syllabus.
    nodes = {}
    header = ["ID", "节点", "适用年度", "重要度 1-5", "备注"]
    in_table = False
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip().startswith("|"):
            in_table = False
            continue
        cells = [c.strip().replace(r"\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if cells == header:
            in_table = True
            continue
        if not in_table or len(cells) != 5:
            raise ValueError(f"Invalid syllabus table/header at line {number}")
        if all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
            continue
        key, title, years, importance, note = cells
        if not SYLLABUS_ID.fullmatch(key) or key in nodes:
            raise ValueError(f"Invalid/duplicate syllabus ID: {key}")
        if not title or not years or not re.fullmatch(r"[1-5]", importance):
            raise ValueError(f"Invalid syllabus fields: {key}")
        nodes[key] = dict(id=key, title=title, years=years, importance=int(importance), note=note,
                          subject="chemistry" if key.startswith("CH-") else "biology")
    if not nodes:
        raise ValueError("Syllabus must contain at least one node")
    return nodes


def load_knowledge(root):
    notes = {}
    syllabus = load_syllabus(root)
    for path in sorted((root / "vault/knowledge").rglob("*.md")):
        meta, body = read_note(path)
        if meta.get("type") != "knowledge":
            continue
        key = safe_id(meta.get("id"))
        if key in notes:
            raise ValueError(f"Duplicate knowledge ID: {key}")
        if not isinstance(meta.get("title"), str) or not meta["title"].strip():
            raise ValueError(f"Missing title: {key}")
        if meta.get("status") not in {"active", "draft", "archived"}:
            raise ValueError(f"Invalid status: {key}")
        if type(meta.get("priority")) is not int or not 1 <= meta["priority"] <= 5:
            raise ValueError(f"Priority must be 1..5: {key}")
        if type(meta.get("revision")) is not int or meta["revision"] < 1:
            raise ValueError(f"Revision must be positive: {key}")
        refs = meta.get("syllabus", [])
        if not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs):
            raise ValueError(f"syllabus must be a list of IDs: {key}")
        if len(set(refs)) != len(refs) or any(ref not in syllabus for ref in refs):
            raise ValueError(f"Unknown/duplicate syllabus reference: {key}: {refs}")
        notes[key] = (path, meta, body)
    return notes


def load_events(root, notes=None):
    events = {}
    for path in sorted((root / "vault/practice/events").glob("*.md")):
        meta, body = read_note(path)
        key = safe_id(meta.get("id"))
        if key in events:
            raise ValueError(f"Duplicate event ID: {key}")
        kind = meta.get("type")
        if kind not in {"question", "review", "void", "selfcheck"}:
            raise ValueError(f"Invalid event type: {path}")
        timestamp(meta.get("at"))
        if kind == "void" and not str(meta.get("reason", "")).strip():
            raise ValueError(f"Void requires reason: {key}")
        if kind == "selfcheck":
            if notes is None:
                notes = load_knowledge(root)
            if set(meta) != SELFCHECK_FIELDS or not body.strip():
                raise ValueError(f"Invalid selfcheck fields/body: {key}")
            try:
                valid_uuid = key.startswith("SC-") and str(UUID(key[3:])) == key[3:]
            except ValueError:
                valid_uuid = False
            if not valid_uuid:
                raise ValueError(f"selfcheck ID must be SC-<uuid>: {key}")
            kid = meta.get("knowledge_id")
            if not isinstance(kid, str) or kid not in notes:
                raise ValueError(f"Unknown knowledge ID in selfcheck: {key}")
            revision = meta.get("knowledge_revision")
            if type(revision) is not int or not 1 <= revision <= notes[kid][1]["revision"]:
                raise ValueError(f"Invalid selfcheck knowledge revision: {key}")
            questions, correct = meta.get("questions"), meta.get("correct")
            if type(questions) is not int or not 2 <= questions <= 5:
                raise ValueError(f"selfcheck questions must be 2..5: {key}")
            if type(correct) is not int or not 0 <= correct <= questions:
                raise ValueError(f"Invalid selfcheck correct count: {key}")
            if meta.get("mode") != "closed-book":
                raise ValueError(f"selfcheck requires closed-book mode: {key}")
        events[key] = meta
    voided = set()
    for event in events.values():
        if event["type"] == "void":
            target = events.get(event.get("target_id"))
            if not target or target["type"] == "void":
                raise ValueError(f"Invalid void target: {event['id']}")
            if timestamp(event["at"]) < timestamp(target["at"]):
                raise ValueError(f"Void predates target: {event['id']}")
            if target["id"] in voided:
                raise ValueError(f"Target voided twice: {target['id']}")
            voided.add(target["id"])
    return {key: value for key, value in events.items()
            if key not in voided and value["type"] != "void"}


def latest_selfchecks(notes, events):
    latest = {}
    for event in sorted(events.values(), key=lambda e: (timestamp(e["at"]), e["id"])):
        if event["type"] == "selfcheck":
            key = event["knowledge_id"]
            if event["knowledge_revision"] == notes[key][1]["revision"]:
                latest[key] = event
    return latest


def selfcheck_passed(event):
    return event is not None and 3 * event["correct"] >= 2 * event["questions"]


def knowledge_fingerprint(meta, body):
    payload = {key: meta.get(key) for key in ("id", "title", "subject", "revision")}
    payload["body"] = body
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def legacy_selfcheck_allowed(root, note):
    """Fail closed without the baseline/history; never exempt reactivated cards."""
    path, meta, body = note
    expected = LEGACY_SELFCHECK_FINGERPRINTS.get(meta["id"])
    if expected is None or meta["status"] != "active" or knowledge_fingerprint(meta, body) != expected:
        return False
    relative = path.relative_to(root).as_posix()

    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)

    try:
        if git("merge-base", "--is-ancestor", SELFCHECK_BASE, "HEAD").returncode:
            return False
        history = git("rev-list", "--full-history", f"{SELFCHECK_BASE}..HEAD", "--", relative)
        if history.returncode:
            return False
        for revision in [SELFCHECK_BASE, *history.stdout.splitlines()]:
            result = git("show", f"{revision}:{relative}")
            if result.returncode:
                return False
            old, old_body = parse_note(result.stdout, relative)
            if old.get("status") != "active" or knowledge_fingerprint(old, old_body) != expected:
                return False
    except (OSError, ValueError, yaml.YAMLError):
        return False
    return True


def validate_activation(root, notes, events):
    latest = latest_selfchecks(notes, events)
    for key, note in notes.items():
        if note[1]["status"] != "active":
            continue
        event = latest.get(key)
        if event is None and legacy_selfcheck_allowed(root, note):
            continue
        if not selfcheck_passed(event):
            raise ValueError(f"Active knowledge requires a passing current-revision selfcheck: {key}; "
                             "use draft until closed-book score >= 2/3 (legacy exemption requires continuous baseline history)")


def empty_state():
    return dict(asked_count=0, answered_count=0, correct_count=0, wrong_count=0,
                assisted_count=0, skipped_count=0, pending_count=0,
                qualified_count=0, stage=0, next_review=None, last_review=None,
                last_qualified=None, last_variant=None, recent_results=[], mastery="new")


def compute(root):
    notes = load_knowledge(root)
    events = load_events(root, notes)
    states = {key: empty_state() for key in notes}
    questions = {key: e for key, e in events.items() if e["type"] == "question"}
    for key, q in questions.items():
        if q.get("knowledge_id") not in notes:
            raise ValueError(f"Unknown knowledge ID in {key}")
        safe_id(q.get("variant_id"))
        if type(q.get("knowledge_revision")) is not int or not 1 <= q["knowledge_revision"] <= notes[q["knowledge_id"]][1]["revision"]:
            raise ValueError(f"Invalid knowledge revision: {key}")
        states[q["knowledge_id"]]["asked_count"] += 1
    reviewed = set()
    reviews = sorted((e for e in events.values() if e["type"] == "review"),
                     key=lambda e: (timestamp(e["at"]), e["id"]))
    for event in reviews:
        qid = event.get("question_id")
        if qid not in questions:
            raise ValueError(f"Review needs an active question: {event['id']}")
        if qid in reviewed:
            raise ValueError(f"Two active grades for question {qid}; void incorrect grade first")
        reviewed.add(qid)
        q = questions[qid]
        when = timestamp(event["at"])
        if when < timestamp(q["at"]):
            raise ValueError(f"Answer predates question: {event['id']}")
        result = event.get("result")
        if result not in RESULTS:
            raise ValueError(f"Invalid result: {event['id']}")
        s = states[q["knowledge_id"]]
        if result == "skipped":
            s["skipped_count"] += 1
            continue
        s["answered_count"] += 1
        s[result + "_count"] += 1
        s["last_review"] = when.isoformat()
        s["recent_results"] = (s["recent_results"] + [result])[-3:]
        if result == "wrong":
            s.update(stage=0, next_review=when.date().isoformat(),
                     last_qualified=None, last_variant=None)
        elif result == "assisted":
            s["stage"] = max(0, s["stage"] - 1)
            s["next_review"] = (when.date() + timedelta(days=1)).isoformat()
        else:
            last = timestamp(s["last_qualified"]) if s["last_qualified"] else None
            spaced = last is None or when - last >= timedelta(hours=24)
            due = not s["next_review"] or when.date() >= date.fromisoformat(s["next_review"])
            fresh = s["last_variant"] != q["variant_id"]
            if spaced and due and fresh:
                s["qualified_count"] += 1
                s["stage"] = min(len(INTERVALS) - 1, s["stage"] + 1)
                s["last_qualified"] = when.isoformat()
                s["last_variant"] = q["variant_id"]
                s["next_review"] = (when.date() + timedelta(days=INTERVALS[s["stage"]])).isoformat()
        s["mastery"] = "maintaining" if s["stage"] >= 4 else "learning"
    for qid, q in questions.items():
        if qid not in reviewed:
            states[q["knowledge_id"]]["pending_count"] += 1
    return notes, states


def weight(meta, state, today):
    due = date.fromisoformat(state["next_review"]) if state["next_review"] else today
    overdue = max(0, (today - due).days)
    due_factor = 1 + min(overdue, 14) / 7 if due <= today else 0.1
    errors = state["recent_results"].count("wrong")
    return max(0.01, meta["priority"] * due_factor * (1 + errors) / (1 + state["stage"]) ** 1.5)


def draw(root, count, today, subject=None, seed=None):
    if count < 1:
        raise ValueError("Count must be positive")
    notes, states = compute(root)
    pool = [key for key, (_, meta, _) in notes.items()
            if meta["status"] == "active" and not states[key]["pending_count"]
            and (not subject or meta.get("subject") == subject)]
    validate_activation(root, notes, load_events(root, notes))
    rng = random.Random(seed)
    chosen = []
    for _ in range(min(count, len(pool))):
        weights = [weight(notes[key][1], states[key], today) for key in pool]
        selected = rng.choices(pool, weights=weights, k=1)[0]
        pool.remove(selected)
        path, meta, _ = notes[selected]
        chosen.append(dict(id=selected, title=meta["title"], path=path.relative_to(root).as_posix(),
                           weight=round(weight(meta, states[selected], today), 4),
                           stage=states[selected]["stage"], next_review=states[selected]["next_review"]))
    return chosen


def render_review(root, notes, states):
    """Render the dashboard without changing files or derived properties."""
    rows = []
    for key, (path, meta, _) in notes.items():
        state = states[key]
        relative = path.relative_to(root / "vault").as_posix()
        title = meta["title"].replace("|", "\\|")
        rows.append(f"| [{title}]({relative}) | {state['asked_count']} | {state['correct_count']} | {state['wrong_count']} | {state['assisted_count']} | {state['pending_count']} | {state['stage']} | {state['next_review'] or '未测'} |")
    return ("# 复习看板\n\n[返回知识库首页](Home.md)\n\n"
            "由事件记录重建；正确数不等于掌握度。阶段 4 及以上进入低频保持。\n\n"
            "| 知识点 | 出题 | 独立正确 | 错误 | 提示或猜测 | 待答 | 阶段 | 下次复测 |\n"
            "|---|---:|---:|---:|---:|---:|---:|---|\n" + "\n".join(rows) + "\n")


def rebuild(root):
    notes, states = compute(root)
    for key, (path, meta, body) in notes.items():
        state = states[key]
        if "review" in meta or any(meta.get("review_" + field) != value for field, value in state.items()):
            # Obsidian Properties works best with flat fields; keep derived keys flat.
            for field, value in state.items():
                meta["review_" + field] = value
            meta.pop("review", None)
            write_note(path, meta, body)
    dashboard = root / "vault/Review.md"
    dashboard.write_text(render_review(root, notes, states), encoding="utf-8")
    return len(notes)


def atlas_sentence(body):
    """First sentence of the first paragraph under the first level-two heading."""
    paragraph = []
    section = False
    fence = None
    for line in body.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence:
            if re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}\s*", line):
                fence = None
            continue
        if marker:
            fence = marker[1]
            continue
        if not section:
            if re.match(r"^ {0,3}##(?:[ \t]+|$)", line):
                section = True
            continue
        if re.match(r"^ {0,3}#{1,6}(?:[ \t]+|$)", line):
            break
        if line.strip():
            paragraph.append(re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+|>\s*)", "", line))
        elif paragraph:
            break
    text = " ".join(" ".join(paragraph).split())
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"`+([^`]+)`+", r"\1", text)
    text = re.sub(r"(\*\*|__)(.*?)\1", r"\2", text)
    end = re.search(r"[。！？!?]|\.(?=\s|$)", text)
    if end:
        text = text[:end.end()]
    return text[:60] or "—"


def atlas_cell(value):
    """Keep each cell on one line, without creating links or table delimiters."""
    text = html.escape(" ".join(str(value).split()), quote=False)
    for char in "\\|[]`*_":
        text = text.replace(char, f"&#{ord(char)};")
    return text


def render_atlas(root, atlas_date=None):
    """Render from knowledge and events without writing or consulting the clock."""
    root = Path(root)
    if atlas_date is not None and type(atlas_date) is not date:
        raise ValueError("atlas --date must be YYYY-MM-DD")
    notes, states = compute(root)
    # load_events intentionally omits voided facts; the atlas counts all history.
    history = [read_note(path)[0] for path in sorted((root / "vault/practice/events").glob("*.md"))]
    latest = max((timestamp(event["at"]) for event in history), default=None)
    generated = atlas_date or (latest.date() if latest else None)
    counts = {status: sum(meta["status"] == status for _, meta, _ in notes.values())
              for status in ("active", "draft", "archived")}
    header = [
        "# 全库地图", "",
        f"<!-- atlas-date: {atlas_date.isoformat() if atlas_date else 'auto'} -->",
        f"生成日期（Asia/Tokyo）：{generated.isoformat() if generated else '未指定（无事件）'}",
        f"知识总数：{len(notes)} · active：{counts['active']} · draft：{counts['draft']} · archived：{counts['archived']}",
        f"事件总数：{len(history)} · 待答数：{sum(s['pending_count'] for s in states.values())}",
        f"AI 自检事件：{sum(e['type'] == 'selfcheck' for e in history)}（含作废历史，不计入用户复习）",
        "", "atlas 是派生物，可随时重建，不要手改。",
    ]
    ranked = sorted(notes, key=lambda key: (-notes[key][1]["priority"], states[key]["stage"],
                                           states[key]["next_review"] or "", key))
    rows = {}
    for key in ranked:
        path, meta, body = notes[key]
        state = states[key]
        target = quote(path.relative_to(root / "vault").as_posix(), safe="/-._~")
        subject = str(meta.get("subject") or "未分类")
        cells = [f"[{key}]({target})", atlas_cell(meta["title"]), meta["status"],
                 str(state["stage"]), state["next_review"] or "未测", str(meta["priority"]),
                 atlas_cell(atlas_sentence(body))]
        rows[key] = (subject, "| " + " | ".join(cells) + " |")

    def compose(limit):
        groups = {}
        for key in ranked[:limit]:
            subject, row = rows[key]
            groups.setdefault(subject, []).append(row)
        lines = list(header)
        for subject in sorted(groups):
            lines.extend(["", f"## {atlas_cell(subject)}", "",
                          "| ID | 标题 | 状态 | 阶段 | 下次复测 | 优先级 | 一句话 |",
                          "|---|---|---|---:|---|---:|---|"])
            lines.extend(groups[subject])
        omitted = len(notes) - limit
        if omitted:
            lines.extend(["", f"…另有 {omitted} 条未列出，见 [vault/knowledge/Index.md](knowledge/Index.md)"])
        return "\n".join(lines) + "\n"

    def fits(text):
        return len(text.splitlines()) <= ATLAS_MAX_LINES and len(text.encode("utf-8")) <= ATLAS_MAX_BYTES

    text = compose(len(notes))
    if fits(text):
        return text
    # Select a global priority prefix before grouping it by subject. Include the
    # headings and omitted-count footer in both limits, even for a zero-row map.
    low, high = 0, len(notes) - 1
    while low < high:
        middle = (low + high + 1) // 2
        if fits(compose(middle)):
            low = middle
        else:
            high = middle - 1
    text = compose(low)
    if not fits(text):
        raise ValueError("atlas header exceeds size limits")
    return text


def atlas(root, atlas_date=None):
    payload = render_atlas(root, atlas_date).encode("utf-8")
    path = Path(root) / "vault/_atlas.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_bytes() != payload:
        temporary = path.with_suffix(".md.tmp")
        temporary.write_bytes(payload)
        temporary.replace(path)
    return "vault/_atlas.md"


def validate_atlas(root):
    path = Path(root) / "vault/_atlas.md"
    try:
        actual = path.read_bytes()
        parameters = re.findall(r"^<!-- atlas-date: (auto|[0-9]{4}-[0-9]{2}-[0-9]{2}) -->$",
                                actual.decode("utf-8"), flags=re.M)
        if len(parameters) != 1:
            raise ValueError("Missing or ambiguous atlas date parameter")
        atlas_date = None if parameters[0] == "auto" else date.fromisoformat(parameters[0])
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError(ATLAS_STALE) from exc
    if actual != render_atlas(root, atlas_date).encode("utf-8"):
        raise ValueError(ATLAS_STALE)


def coverage(root):
    """One row per syllabus node; only human review replay supplies stages."""
    root = Path(root)
    syllabus = load_syllabus(root, required=True)
    notes, states = compute(root)
    events = load_events(root, notes)
    validate_activation(root, notes, events)
    rows = []
    for key, node in sorted(syllabus.items()):
        cards = {status: [] for status in ("active", "draft", "archived")}
        for kid, (_, meta, _) in sorted(notes.items()):
            if key in meta.get("syllabus", []):
                cards[meta["status"]].append(kid)
        stage = max((states[kid]["stage"] for kid in cards["active"]), default=None)
        if cards["active"]:
            status, priority = ("有 active 且 stage≥2", "—") if stage >= 2 else ("有 active", "P2")
        elif cards["draft"]:
            status, priority = "仅 draft", "P1"
        else:
            status, priority = "无卡片", "P0" if node["importance"] >= 4 else "—"
        rows.append(dict(node, cards=cards, stage=stage, status=status, priority=priority))
    summary = {}
    for subject in ("chemistry", "biology", "total"):
        subset = [r for r in rows if subject == "total" or r["subject"] == subject]
        summary[subject] = dict(total=len(subset),
                               covered=sum(bool(r["cards"]["active"] or r["cards"]["draft"]) for r in subset),
                               active=sum(bool(r["cards"]["active"]) for r in subset),
                               stage2=sum(r["stage"] is not None and r["stage"] >= 2 for r in subset))
    orphans = [key for key, (_, meta, _) in sorted(notes.items()) if not meta.get("syllabus", [])]
    return dict(rows=rows, summary=summary, orphans=orphans, notes=notes,
                selfchecks=latest_selfchecks(notes, events))


def render_gaps(root):
    root = Path(root)
    report = coverage(root)
    notes = report["notes"]

    def link(key):
        relative = notes[key][0].relative_to(root / "vault").as_posix()
        return f"[{key}](../{quote(relative, safe='/-._~')})"

    def ratio(count, total):
        return f"{count}/{total}（{count / total:.2%}）" if total else "0/0（不适用）"

    lines = ["# 大纲覆盖与学习缺口", "",
             "[大纲（人类所有）](Syllabus.md) · [全库地图](../_atlas.md)", "",
             "由 `python tools/vault.py gap` 生成，不要手改；同一输入产生相同内容。",
             "按节点去重。archived 不算有效覆盖；有卡不等于整章齐全或已经掌握。",
             "stage 只来自用户的真实 review；AI 自检不改变任何复习计数、阶段或日期。", "",
             "| 学科 | 有卡覆盖（active/draft） | active 覆盖 | 有 active 且 stage≥2 |",
             "|---|---|---|---|"]
    for subject, label in (("chemistry", "化学"), ("biology", "生物"), ("total", "合计")):
        s = report["summary"][subject]
        lines.append("| " + " | ".join([label, *(ratio(s[k], s["total"]) for k in ("covered", "active", "stage2"))]) + " |")
    lines += ["", "## 节点覆盖", "",
              "P0：无有效卡且重要度≥4；P1：仅 draft；P2：有 active 但均 stage<2。",
              "只有 archived 的节点按无卡片处理；低重要度无卡节点仍展示，但不进入 P0。", "",
              "| ID | 节点 | 适用年度 | 重要度 | 状态 | 优先级 | active / draft / archived | active 最高 stage | 知识卡 |",
              "|---|---|---|---:|---|---|---|---:|---|"]
    for row in report["rows"]:
        cards = row["cards"]
        keys = sorted(k for group in cards.values() for k in group)
        cells = [row["id"], atlas_cell(row["title"]), atlas_cell(row["years"]), str(row["importance"]),
                 row["status"], row["priority"], " / ".join(str(len(cards[s])) for s in ("active", "draft", "archived")),
                 str(row["stage"]) if row["stage"] is not None else "—", "、".join(map(link, keys)) or "—"]
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "## 待办队列", ""]
    for priority in ("P0", "P1", "P2"):
        queue = sorted((r for r in report["rows"] if r["priority"] == priority),
                       key=lambda r: (-r["importance"], r["id"]))
        lines.append(f"- {priority}（{len(queue)}）：" + ("、".join(r["id"] for r in queue) or "无"))
    lines += ["", "## 孤儿知识（无任何 syllabus 归属）", "",
              "这里按大纲归属判断，与 check 的“未被索引或 atlas 引用”警告不同。", ""]
    lines += [f"- {link(key)}（{notes[key][1]['status']}）" for key in report["orphans"]] or ["无。"]
    lines += ["", "## AI 自检与待补内容", "",
              "仅展示当前 revision 最新的未作废 selfcheck；分数属于 AI 内容检查。缺少或未达标时补证据、修卡后重测，不生成用户 review。", "",
              "| 知识卡 | revision | 自检 | 记录 | 评分与错因摘要 |", "|---|---:|---|---|---|"]
    for key, (_, meta, _) in sorted(notes.items()):
        if meta["status"] == "archived":
            continue
        event = report["selfchecks"].get(key)
        score, record_link, detail = "未自检", "—", "待执行真实自检；迁移起始卡不补造历史事件"
        if event:
            score = f"{event['correct']}/{event['questions']}（{'通过' if selfcheck_passed(event) else '待补'}）"
            record_link = f"[{event['id']}](../practice/events/{event['id']}.md)"
            _, body = read_note(root / "vault/practice/events" / (event["id"] + ".md"))
            section = body.partition("## 评分与错因")[2]
            detail = atlas_cell(" ".join(section.split()).split("##", 1)[0][:120]) or "见自检正文"
        lines.append(f"| {link(key)} | {meta['revision']} | {score} | {record_link} | {detail} |")
    return "\n".join(lines) + "\n"


def gap(root):
    root = Path(root)
    text = render_gaps(root)
    path = root / "vault/system/gaps.md"
    if not path.is_file() or path.read_bytes() != text.encode("utf-8"):
        path.write_text(text, encoding="utf-8")
    return path.relative_to(root).as_posix()


def validate_gaps(root):
    root = Path(root)
    # Isolated pre-syllabus/empty vaults need no report. A configured syllabus
    # or an existing report must always be validated, including missing inputs.
    path = root / "vault/system/gaps.md"
    if not (root / "vault/system/Syllabus.md").exists() and not path.exists():
        return
    expected = render_gaps(root).encode("utf-8")
    if not path.is_file() or path.read_bytes() != expected:
        raise ValueError(GAPS_STALE)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def raw_root(root):
    root = Path(root).resolve()
    vault = root / "vault"
    raw = vault / "raw"
    if vault.is_symlink() or raw.is_symlink() or not raw.resolve().is_relative_to(root):
        raise ValueError("raw must be inside the repository, without symlink directories")
    return raw


def unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def read_raw_source(directory, raw):
    parts = directory.relative_to(raw).parts
    leaf = RAW_LEAF.fullmatch(parts[-1]) if len(parts) == 3 else None
    if not leaf or not re.fullmatch(r"[0-9]{4}", parts[0]) or not re.fullmatch(r"[0-9]{2}", parts[1]):
        raise ValueError(f"Invalid raw source directory: {directory}")
    stored_date = date(int(parts[0]), int(parts[1]), int(leaf["day"]))
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f"raw source must be a real directory: {directory}")
    meta_path = directory / "meta.json"
    if meta_path.is_symlink() or not meta_path.is_file():
        raise ValueError(f"Missing meta.json or invalid metadata file: {directory}")
    entries = list(directory.iterdir())
    sources = [p for p in entries if p.name.startswith("source.") and len(p.name) > len("source.")]
    if len(sources) != 1 or sources[0].is_symlink() or not sources[0].is_file():
        raise ValueError(f"raw requires exactly one source file: {directory}")
    if len(entries) != 2:
        raise ValueError(f"Unexpected files in raw source directory: {directory}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"), object_pairs_hook=unique_json)
    if not isinstance(meta, dict) or not RAW_FIELDS <= meta.keys():
        raise ValueError(f"Missing required raw metadata fields: {directory}")
    if meta.keys() - RAW_FIELDS - {"voided", "reason"}:
        raise ValueError(f"Unknown raw metadata fields: {directory}")
    for field in ("url", "author", "published", "license"):
        if meta[field] is not None and (not isinstance(meta[field], str) or not meta[field].strip()):
            raise ValueError(f"raw {field} must be a nonempty string or null: {directory}")
    if not isinstance(meta["origin"], str) or not meta["origin"].strip() or not isinstance(meta["note"], str):
        raise ValueError(f"Invalid raw origin or note: {directory}")
    if not isinstance(meta["fetched_at"], str) or timestamp(meta["fetched_at"]).date() != stored_date:
        raise ValueError(f"raw fetched_at must match its Japan-time directory date: {directory}")
    if not isinstance(meta["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", meta["sha256"]):
        raise ValueError(f"Invalid SHA256 metadata: {directory}")
    if sha256_file(sources[0]) != meta["sha256"]:
        raise ValueError(f"SHA256 mismatch: {directory}")
    if leaf["sha8"] != meta["sha256"][:8]:
        raise ValueError(f"SHA256 directory prefix mismatch: {directory}")
    if "voided" in meta:
        if meta["voided"] is not True or not isinstance(meta.get("reason"), str) or not meta["reason"].strip():
            raise ValueError(f"raw void requires voided: true and a nonempty reason: {directory}")
    elif "reason" in meta:
        raise ValueError(f"raw reason requires voided: true: {directory}")
    return meta


def validate_raw(root):
    raw = raw_root(root)
    sources = {}
    if not raw.exists():
        return sources
    if not raw.is_dir():
        raise ValueError("vault/raw must be a directory")
    for year in sorted(raw.iterdir()):
        if year.name == "README.md" and year.is_file() and not year.is_symlink():
            continue
        if year.is_symlink() or not year.is_dir() or not re.fullmatch(r"[0-9]{4}", year.name):
            raise ValueError(f"Invalid raw year directory: {year}")
        date(int(year.name), 1, 1)
        for month in sorted(year.iterdir()):
            if month.is_symlink() or not month.is_dir() or not re.fullmatch(r"[0-9]{2}", month.name):
                raise ValueError(f"Invalid raw month directory: {month}")
            date(int(year.name), int(month.name), 1)
            for directory in sorted(month.iterdir()):
                meta = read_raw_source(directory, raw)
                sources[directory.relative_to(raw.parent).as_posix()] = meta
    return sources


def validate_provenance(notes, sources):
    for key, (_, meta, _) in notes.items():
        provenance = meta.get("provenance", "drafted")
        if provenance not in {"drafted", "sourced", "verified"}:
            raise ValueError(f"Invalid provenance: {key}")
        refs = meta.get("source_refs", [])
        if not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs):
            raise ValueError(f"source_refs must be a list of raw paths: {key}")
        if "provenance_note" in meta and not isinstance(meta["provenance_note"], str):
            raise ValueError(f"provenance_note must be a string: {key}")
        for ref in refs:
            if ref not in sources:
                raise ValueError(f"Source reference does not exist in raw: {key}: {ref}")
        has_evidence = any(not sources[ref].get("voided", False) for ref in refs)
        legacy = (key in LEGACY_DRAFTED_IDS and provenance == "drafted"
                  and "AI 整理起始卡" in meta.get("provenance_note", ""))
        if provenance in {"sourced", "verified"} and not has_evidence:
            raise ValueError(f"{provenance} requires a non-voided source: {key}")
        if meta["status"] == "active" and not has_evidence and not legacy:
            raise ValueError(f"Active knowledge requires a non-voided source: {key}")


def ingest(root, file, slug, url=None, author=None, published=None, license=None):
    safe_id(slug)
    original = Path(file)
    if not original.is_file():
        raise ValueError(f"Source file does not exist: {original}")
    supplied = dict(url=url, author=author, published=published, license=license)
    for field, value in supplied.items():
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f"{field} must be a nonempty string or omitted")
    root = Path(root).resolve()
    raw = raw_root(root)
    # Publish a complete directory; temporary copies are outside raw.
    with tempfile.TemporaryDirectory(prefix=".raw-ingest-", dir=root) as temporary:
        staged = Path(temporary) / "entry"
        staged.mkdir()
        suffix = "".join(original.suffixes) or ".bin"
        source = staged / ("source" + suffix)
        with original.open("rb") as incoming, source.open("xb") as outgoing:
            shutil.copyfileobj(incoming, outgoing)
        digest = sha256_file(source)
        fetched_at = datetime.now(JST)
        parent = raw / fetched_at.strftime("%Y") / fetched_at.strftime("%m")
        for part in (parent.parent, parent):
            if part.is_symlink():
                raise ValueError(f"raw cannot contain symlink directories: {part}")
        destination = parent / f"{fetched_at:%d}-{slug}-{digest[:8]}"
        reference = destination.relative_to(raw.parent).as_posix()
        if destination.exists() or destination.is_symlink():
            existing = read_raw_source(destination, raw)
            if existing["sha256"] != digest or existing.get("voided"):
                raise ValueError(f"Existing raw source conflicts or is voided: {reference}")
            if any(value is not None and existing[field] != value for field, value in supplied.items()):
                raise ValueError(f"Existing raw metadata conflicts; no overwrite: {reference}")
            return reference
        meta = dict(url=url, author=author, published=published,
                    fetched_at=fetched_at.isoformat(), sha256=digest, license=license,
                    origin="local-file", note=f"原文件名：{original.name}")
        (staged / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        parent.mkdir(parents=True, exist_ok=True)
        staged.rename(destination)
    return reference


def markdown_targets(text):
    """Read inline/image and reference-style destinations, ignoring code."""
    lines, fence, list_indent = [], None, None
    for line in text.splitlines():
        item = re.match(r"^( *)(?:[-+*]|\d+[.)])[ \t]+", line)
        if item:
            list_indent = len(item[0])
        elif line.strip() and list_indent is not None and len(line) - len(line.lstrip()) < list_indent:
            list_indent = None
        content = line[list_indent:] if list_indent is not None and line.startswith(" " * list_indent) else line
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", content)
        if fence:
            if re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}\s*", content):
                fence = None
            continue
        if marker:
            fence = marker[1]
        elif not content.startswith(("    ", "\t")) or item:
            lines.append(content)
    text = re.sub(r"<!--.*?-->", "", "\n".join(lines), flags=re.S)
    text = re.sub(r"(?<!`)(`+)(?!`)(.*?)\1(?!`)", "", text, flags=re.S)

    def destination(start):
        if start < len(text) and text[start] == "<":
            end = text.find(">", start + 1)
            return (text[start + 1:end], end + 1) if end >= 0 else ("", start)
        end, depth = start, 0
        while end < len(text):
            char = text[end]
            if char == "\\" and end + 1 < len(text):
                end += 2
                continue
            if char.isspace() or (char == ")" and depth == 0):
                break
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            end += 1
        return text[start:end], end

    for match in re.finditer(r"(?<!\\)\]\([ \t\n]*", text):
        target, end = destination(match.end())
        # A bare space is not part of a Markdown URL; only an optional title
        # may precede the closing parenthesis. Do not report partial URLs.
        if re.match(r'''\s*(?:(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\((?:\\.|[^)\\])*\))\s*)?\)''', text[end:]):
            yield target
    normalize = lambda label: " ".join(label.split()).casefold()
    references = {}
    for match in re.finditer(r"^ {0,3}\[([^\]\n]+)\]:[ \t]*", text, re.M):
        references.setdefault(normalize(match[1]), destination(match.end())[0])
    for match in re.finditer(r"(?<!\\)\[([^\]\n]+)\](?:[ \t]*\[([^\]\n]*)\])?", text):
        if text[match.end():match.end() + 1] in {"(", ":"}:
            continue
        label = normalize(match[2] or match[1])
        if label in references:
            yield references[label]


def local_markdown_links(root):
    """Yield (document, destination, resolved path); raw source bytes are data."""
    for path in sorted(root.rglob("*.md")):
        relative = path.relative_to(root).parts
        if ".git" in relative:
            continue
        if relative[:2] == ("vault", "raw") and path.name.startswith("source."):
            continue
        for target in markdown_targets(path.read_text(encoding="utf-8")):
            target = html.unescape(target.strip())
            if not target or target.startswith(("#", "//")) or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target):
                continue
            target = unquote(re.split(r"[?#]", target, maxsplit=1)[0])
            target = re.sub(r"\\([!\"#$%&'()*+,\-./:;<=>?@\[\]\\^_`{|}~])", r"\1", target)
            if target:
                yield path, target, (path.parent / target).resolve()


def link_errors(root, links):
    return [f"Broken or external local link: {path.relative_to(root)}: {target}"
            for path, target, resolved in links
            if not resolved.is_relative_to(root.resolve()) or not resolved.exists()]


def validate(root):
    notes, states = compute(root)
    validate_provenance(notes, validate_raw(root))
    validate_activation(root, notes, load_events(root, notes))
    for key, (_, meta, _) in notes.items():
        for field, value in states[key].items():
            if meta.get("review_" + field) != value:
                raise ValueError(f"Stale derived field {key}: review_{field}; run rebuild")
    validate_atlas(root)
    validate_gaps(root)
    broken = link_errors(root, local_markdown_links(root))
    if broken:
        raise ValueError(broken[0])
    return len(notes)


def current_memory_warnings(root, today=None):
    """Warn only when an old dated memory is followed by a newer HEAD commit."""
    path = root / "chat/current.md"
    if not path.exists():
        return ["chat/current.md 缺失，无法检查工作记忆日期"]
    match = re.search(r"更新日期[：:][ \t]*(\d{4}-\d{2}-\d{2})", path.read_text(encoding="utf-8"))
    try:
        updated = date.fromisoformat(match[1]) if match else None
    except ValueError:
        updated = None
    if updated is None:
        return ["chat/current.md 缺少有效更新日期，无法检查工作记忆是否过期"]
    today = today or datetime.now(JST).date()
    if (today - updated).days <= 14:
        return []
    try:
        top = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, check=True, timeout=10)
        if Path(top.stdout.strip()).resolve() != root.resolve():
            raise ValueError("Not this repository")
        result = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%cI"],
                                capture_output=True, text=True, check=True, timeout=10)
        latest = timestamp(result.stdout.strip()).date()
    except (OSError, ValueError, subprocess.SubprocessError):
        return ["chat/current.md 更新日期已超过 14 天；无可用 Git 提交历史，未验证是否有新提交"]
    if latest > updated:
        return [f"chat/current.md 更新日期 {updated} 已超过 14 天，且有更新的提交（HEAD 东京日期 {latest}）"]
    return []


def check(root, today=None):
    """Read-only superset of validate; collect errors and non-blocking warnings."""
    root = Path(root).resolve()
    errors, warnings = [], []
    expected = (ValueError, KeyError, TypeError, OSError, yaml.YAMLError)
    count = 0
    try:
        count = validate(root)
    except expected as exc:
        errors.append(str(exc))
    notes = None
    try:
        notes, states = compute(root)
        count = len(notes)
        dashboard = root / "vault/Review.md"
        if not dashboard.is_file() or dashboard.read_bytes() != render_review(root, notes, states).encode("utf-8"):
            errors.append("Review.md 过期，请运行 python tools/vault.py rebuild")
    except expected as exc:
        errors.append(str(exc))
    paths = sorted((root / "vault/knowledge").rglob("*.md"))
    paths += sorted((root / "vault/practice/events").rglob("*.md"))
    for path in paths:
        try:
            meta, _ = read_note(path)
            if meta.get("type") not in {"knowledge", "question", "review", "void", "selfcheck"}:
                continue
            relative = path.relative_to(root)
            if path.stem != meta.get("id"):
                errors.append(f"文件名与 id 不一致：{relative}；id={meta.get('id')}")
            if meta.get("type") == "knowledge":
                parts = relative.parts
                if len(parts) < 4 or parts[:2] != ("vault", "knowledge") or meta.get("subject") != parts[2]:
                    errors.append(f"subject 与目录不一致：{relative}；subject={meta.get('subject')}")
        except expected as exc:
            errors.append(str(exc))
    try:
        links = list(local_markdown_links(root))
        errors.extend(link_errors(root, links))
        referenced = {resolved for path, _, resolved in links
                      if path.name.casefold() == "index.md" or path == root / "vault/_atlas.md"}
        if notes is not None:
            for key, (path, _, _) in notes.items():
                if path.resolve() not in referenced:
                    warnings.append(f"孤儿知识卡 {key}：{path.relative_to(root)} 未被任何 Index 或 atlas 引用")
    except expected as exc:
        errors.append(str(exc))
    try:
        warnings.extend(current_memory_warnings(root, today))
    except expected as exc:
        warnings.append(f"无法检查工作记忆日期：{exc}")
    return dict(errors=list(dict.fromkeys(errors)), warnings=list(dict.fromkeys(warnings)),
                knowledge_notes=count)


def record(root, event, body):
    key = safe_id(event.get("id"))
    if timestamp(event.get("at")) > datetime.now(JST) + timedelta(minutes=5):
        raise ValueError("Cannot record future evidence")
    path = root / "vault/practice/events" / (key + ".md")
    if path.exists():
        old, old_body = read_note(path)
        if old == event and old_body == body:
            return "unchanged (idempotent retry)"
        raise ValueError("Event IDs are immutable; use a void event to correct evidence")
    write_note(path, event, body)
    try:
        compute(root)
    except Exception:
        path.unlink()
        raise
    rebuild(root)
    return "recorded"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    commands.add_parser("check", help="Read-only validation, links, identity, dashboard and warnings")
    commands.add_parser("rebuild")
    commands.add_parser("gap", help="Build the deterministic syllabus coverage and gaps report")
    mapping = commands.add_parser("atlas", help="Build the deterministic knowledge map")
    mapping.add_argument("--date", type=date.fromisoformat, help="Generation date in Asia/Tokyo; otherwise use latest event")
    choose = commands.add_parser("draw")
    choose.add_argument("--count", type=int, default=5)
    choose.add_argument("--subject")
    choose.add_argument("--date", type=date.fromisoformat)
    choose.add_argument("--seed", type=int)
    add = commands.add_parser("record")
    add.add_argument("file", type=Path, help="Markdown event with YAML frontmatter")
    raw_add = commands.add_parser("ingest", help="Archive source bytes and provenance metadata")
    raw_add.add_argument("--file", type=Path, required=True)
    raw_add.add_argument("--slug", required=True)
    for field in ("url", "author", "published", "license"):
        raw_add.add_argument("--" + field)
    args = parser.parse_args()
    try:
        if args.command == "check":
            result = check(args.root)
            for severity in ("error", "warning"):
                for message in result[severity + "s"]:
                    print(f"{severity}: {message}")
            print(f"check: {len(result['errors'])} error(s), {len(result['warnings'])} warning(s); "
                  f"{result['knowledge_notes']} knowledge notes")
            if result["errors"]:
                parser.exit(1)
            return
        elif args.command == "draw":
            result = draw(args.root, args.count, args.date or datetime.now(JST).date(), args.subject, args.seed)
        elif args.command == "record":
            meta, body = read_note(args.file)
            result = record(args.root, meta, body)
        elif args.command == "rebuild":
            result = {"rebuilt_knowledge_notes": rebuild(args.root)}
        elif args.command == "atlas":
            result = atlas(args.root, args.date)
        elif args.command == "gap":
            result = gap(args.root)
        elif args.command == "ingest":
            result = ingest(args.root, args.file, args.slug, args.url, args.author, args.published, args.license)
        else:
            result = {"valid_knowledge_notes": validate(args.root)}
        print(result if args.command in {"ingest", "atlas", "gap"} else json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError) as exc:
        parser.exit(1, f"{'error' if args.command == 'check' else 'Error'}: {exc}\n")


if __name__ == "__main__":
    main()

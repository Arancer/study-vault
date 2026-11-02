#!/usr/bin/env python3
"""Markdown is the source of truth. Replay review events; draw study targets."""
from __future__ import annotations

import argparse
import json
import random
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote

import yaml

JST = timezone(timedelta(hours=9))
INTERVALS = [0, 1, 3, 7, 14, 30, 60]
RESULTS = {"correct", "wrong", "assisted", "skipped"}
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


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
    match = re.match(r"\A---\n(.*?)\n---(?:\n|$)", text, re.S)
    if not match:
        raise ValueError(f"Missing YAML frontmatter: {path}")
    meta = yaml.load(match[1], Loader=UniqueLoader)
    if not isinstance(meta, dict):
        raise ValueError(f"Frontmatter must be a mapping: {path}")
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


def load_knowledge(root):
    notes = {}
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
        notes[key] = (path, meta, body)
    return notes


def load_events(root):
    events = {}
    for path in sorted((root / "vault/practice/events").glob("*.md")):
        meta, _ = read_note(path)
        key = safe_id(meta.get("id"))
        if key in events:
            raise ValueError(f"Duplicate event ID: {key}")
        kind = meta.get("type")
        if kind not in {"question", "review", "void"}:
            raise ValueError(f"Invalid event type: {path}")
        timestamp(meta.get("at"))
        if kind == "void" and not str(meta.get("reason", "")).strip():
            raise ValueError(f"Void requires reason: {key}")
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


def empty_state():
    return dict(asked_count=0, answered_count=0, correct_count=0, wrong_count=0,
                assisted_count=0, skipped_count=0, pending_count=0,
                qualified_count=0, stage=0, next_review=None, last_review=None,
                last_qualified=None, last_variant=None, recent_results=[], mastery="new")


def compute(root):
    notes = load_knowledge(root)
    events = load_events(root)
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


def rebuild(root):
    notes, states = compute(root)
    rows = []
    for key, (path, meta, body) in notes.items():
        state = states[key]
        if "review" in meta or any(meta.get("review_" + field) != value for field, value in state.items()):
            # Obsidian Properties works best with flat fields; keep derived keys flat.
            for field, value in state.items():
                meta["review_" + field] = value
            meta.pop("review", None)
            write_note(path, meta, body)
        relative = path.relative_to(root / "vault").as_posix()
        title = meta["title"].replace("|", "\\|")
        rows.append(f"| [{title}]({relative}) | {state['asked_count']} | {state['correct_count']} | {state['wrong_count']} | {state['assisted_count']} | {state['pending_count']} | {state['stage']} | {state['next_review'] or '未测'} |")
    dashboard = root / "vault/Review.md"
    dashboard.write_text("# 复习看板\n\n[返回知识库首页](Home.md)\n\n"
                         "由事件记录重建；正确数不等于掌握度。阶段 4 及以上进入低频保持。\n\n"
                         "| 知识点 | 出题 | 独立正确 | 错误 | 提示或猜测 | 待答 | 阶段 | 下次复测 |\n"
                         "|---|---:|---:|---:|---:|---:|---:|---|\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return len(notes)


def validate(root):
    notes, states = compute(root)
    for key, (_, meta, _) in notes.items():
        for field, value in states[key].items():
            if meta.get("review_" + field) != value:
                raise ValueError(f"Stale derived field {key}: review_{field}; run rebuild")
    for path in root.rglob("*.md"):
        if ".git" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        # Only validate local Markdown file links; ignore code fences and external URLs.
        text = re.sub(r"```.*?```", "", text, flags=re.S)
        for target in re.findall(r"\]\(([^\s)]+)\)", text):
            target = unquote(target.split("#", 1)[0])
            if not target or "://" in target or target.startswith("mailto:"):
                continue
            resolved = (path.parent / target).resolve()
            if not resolved.is_relative_to(root.resolve()) or not resolved.exists():
                raise ValueError(f"Broken or external local link: {path}: {target}")
    return len(notes)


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
    commands.add_parser("rebuild")
    choose = commands.add_parser("draw")
    choose.add_argument("--count", type=int, default=5)
    choose.add_argument("--subject")
    choose.add_argument("--date", type=date.fromisoformat, default=datetime.now(JST).date())
    choose.add_argument("--seed", type=int)
    add = commands.add_parser("record")
    add.add_argument("file", type=Path, help="Markdown event with YAML frontmatter")
    args = parser.parse_args()
    try:
        if args.command == "draw":
            result = draw(args.root, args.count, args.date, args.subject, args.seed)
        elif args.command == "record":
            meta, body = read_note(args.file)
            result = record(args.root, meta, body)
        elif args.command == "rebuild":
            result = {"rebuilt_knowledge_notes": rebuild(args.root)}
        else:
            result = {"valid_knowledge_notes": validate(args.root)}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()

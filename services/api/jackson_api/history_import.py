"""ADR-243: bring Steady's years of talks with "Jackson" in ChatGPT and Claude into Jackson's
own memory.

Reads three kinds of export:
- claude.ai memory export: a zip of markdown notes (profile, preferences, areas, people,
  projects, topics), one fact per bullet line;
- ChatGPT data export: conversations.json (conversations with a `mapping` of messages);
- Claude data export: conversations.json (conversations with `chat_messages`).

From chats it keeps only Steady's own messages, and from those only sentences that state
something lasting (who he is, what he owns or runs, what he wants, how he likes things
done). It never keeps what the assistant said as his fact.

Rules, every time:
- Secrets are never stored: keys and tokens, passwords and PINs, card, bank account and
  routing numbers, SSNs and EINs. The line is dropped whole and counted.
- Personal notes (health, gambling, family, money troubles, legal matters) are kept,
  because Steady asked for Jackson to know everything about him, but stored as
  `owner_only`: only the owner sees them, and Jackson's agents never recall them, so they
  can't end up in anything sent to other people.
- Duplicates are dropped (same words, or nearly the same words about the same subject).
- Every memory says where it came from (source, file or chat, and the date he said it when
  the note gives one) and carries a stable key, so importing the same file twice adds
  nothing.

`plan()` is the dry run: it writes nothing and returns what would be stored and what was
skipped and why. `apply()` writes a plan through memory.write_memory.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

MAX_ENTRIES = 25_000
MAX_UNPACKED = 600 * 2**20
MIN_LEN, MAX_LEN = 25, 600

# --- secrets: drop the whole line ---------------------------------------------------------
_SECRET_RES = [
    re.compile(p, re.I) for p in (
        r"\bsk-(ant-|proj-|or-)?[A-Za-z0-9_\-]{16,}",
        r"\b(ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{20,}",
        r"\bxox[abprs]-[A-Za-z0-9\-]{10,}",
        r"\bAKIA[0-9A-Z]{16}\b",
        r"\bAIza[0-9A-Za-z_\-]{30,}",
        r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.",
        r"\b(whsec|rk_live|sk_live|pk_live|sk_test|rk_test)_[A-Za-z0-9]{8,}",
        r"\b(api[ _-]?key|secret|token|bearer)\b\s*[:=]\s*\S{12,}",
        r"\b(password|passcode|passwd|pwd|pin)\b\s*(is|was|=|:)\s*\S+",
        r"\b\d{3}-\d{2}-\d{4}\b",  # SSN
        r"\b(ein|tax id|ssn|social security)\b[^.\n]{0,20}\d{2}-?\d{7}",
        r"\b(account|acct|routing|aba)\s*(number|no\.?|#)?\s*(is|:)?\s*\d{6,17}\b",
        r"\b[A-Za-z0-9+/]{40,}={0,2}(?![A-Za-z0-9+/=])",  # long opaque token
        r"\b[0-9a-f]{32,}\b",
    )
]
_CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


def secret_reason(text: str) -> str | None:
    for r in _SECRET_RES:
        if r.search(text):
            return "secret"
    for m in _CARD_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and _luhn(digits):
            return "secret"
    return None


# --- personal: keep, but owner_only -------------------------------------------------------
PERSONAL_FILES = re.compile(
    r"(^|/)(topics/(health|gambling|family|money|legal)|people/(child|kids?|family))\.md$",
    re.I)
# A note about a family member: its whole file is private, whatever each line says.
FAMILY_FILE_RE = re.compile(
    r"\b(son|daughter|wife|husband|girlfriend|boyfriend|child|kid|mother of|father of|"
    r"mom|dad|sister|brother|family)\b", re.I)
_PERSONAL_RE = re.compile(
    r"\b(my health|health (issue|condition|problem)s?|medical|medication|meds|diagnos\w*|"
    r"therapy|therapist|doctor|surgery|"
    r"supplement\w*|anxiety|depress\w*|adhd|poker|casino|blackjack|gambl\w*|draftkings|"
    r"sportsbook|bet(s|ting)?|my (son|daughter|wife|girlfriend|kids?|mom|dad|mother|father)|"
    r"his son|her son|custody|divorce|pregnan\w*|arrest\w*|court date|probation|lawsuit|"
    r"debt|credit score|bankrupt\w*|salary)\b", re.I)


def is_personal(text: str, file: str = "", about: str = "") -> bool:
    """about: the note file's own description; a people/ note about family is private."""
    if "people/" in file and about and FAMILY_FILE_RE.search(about):
        return True
    return bool(PERSONAL_FILES.search(file) or _PERSONAL_RE.search(text))


# --- dates said in a note: "Dec 16 2026:", "Nov 2026 —" ------------------------------------
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_DATE_RE = re.compile(
    r"^\s*(?P<m>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+"
    r"(?:(?P<d>\d{1,2})\s*,?\s+)?(?P<y>20\d\d)\s*[:\-—–]?\s*", re.I)


def said_on(text: str) -> tuple[str | None, str]:
    m = _DATE_RE.match(text)
    if not m:
        return None, text
    month = _MONTHS.index(m.group("m").lower()[:3]) + 1
    day = int(m.group("d")) if m.group("d") else None
    when = f"{m.group('y')}-{month:02d}" + (f"-{day:02d}" if day else "")
    return when, text[m.end():].strip()


def norm(text: str) -> str:
    _, rest = said_on(text)
    t = re.sub(r"[^a-z0-9 ]+", " ", rest.lower())
    return re.sub(r"\s+", " ", t).strip()


def _tokens(text: str) -> set[str]:
    return {w for w in norm(text).split() if len(w) > 2}


# --- what kind of memory ----------------------------------------------------------------
_DECISION_RE = re.compile(r"\b(decided|going with|chose|we('| a)re using|will use|agreed)\b",
                          re.I)
_PREF_RE = re.compile(r"\b(wants?|prefers?|never|always|doesn'?t want|don'?t|likes?|hates?|"
                      r"rule|standing)\b", re.I)


def kind_of(text: str, file: str) -> str:
    if _DECISION_RE.search(text):
        return "decision"
    if file.endswith("preferences.md") or (file.endswith("profile.md") and _PREF_RE.search(text)):
        return "preference"
    if _PREF_RE.search(text) and re.search(r"\b(steady|he|his|i|me|my|wants jackson)\b",
                                           text, re.I):
        return "preference"
    return "business_fact"


@dataclass
class Item:
    content: str
    kind: str
    source: str  # claude-memory | chatgpt | claude-chat
    file: str
    subject: str
    said_on: str | None
    private: bool
    confidence: float
    key: str = ""
    extra: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.key:
            self.key = "import:" + hashlib.sha1(norm(self.content).encode()).hexdigest()[:24]


@dataclass
class Plan:
    items: list[Item] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    files: int = 0
    sources: dict[str, int] = field(default_factory=dict)

    def skip(self, why: str) -> None:
        self.skipped[why] = self.skipped.get(why, 0) + 1

    def summary(self, samples: int = 3) -> dict:
        by_kind: dict[str, int] = {}
        by_subject: dict[str, int] = {}
        for it in self.items:
            by_kind[it.kind] = by_kind.get(it.kind, 0) + 1
            by_subject[it.subject] = by_subject.get(it.subject, 0) + 1
        top = sorted(by_subject.items(), key=lambda kv: -kv[1])
        ex: list[dict] = []
        seen: set[str] = set()
        for it in self.items:
            if it.subject in seen or it.private:
                continue
            seen.add(it.subject)
            ex.append({"subject": it.subject, "kind": it.kind, "content": it.content[:200]})
            if len(ex) >= samples * 3:
                break
        return {
            "would_store": len(self.items),
            "private_owner_only": sum(1 for i in self.items if i.private),
            "by_kind": by_kind,
            "by_source": self.sources,
            "subjects": len(by_subject),
            "top_subjects": top[:15],
            "skipped": self.skipped,
            "files_read": self.files,
            "examples": ex,
        }


# --- parsers -----------------------------------------------------------------------------
def _frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    meta = {}
    for line in text[3:end].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, text[end + 4:]


def _subject(meta: dict, path: str) -> str:
    parts = path.split("/")
    if path.endswith("profile.md"):
        base = "About Steady"
    elif path.endswith("preferences.md"):
        base = "How Steady wants things done"
    else:
        d = (meta.get("description") or "").replace('\\"', '"')
        d = re.split(r"\s+[—–-]\s+|;\s|\s\(|,\s", d, maxsplit=1)[0].strip()
        if len(d) > 70:
            d = d[:70].rsplit(" ", 1)[0]
        base = d or (meta.get("name") or parts[-1].removesuffix(".md")).replace("-", " ").title()
    if "projects" in parts:
        i = parts.index("projects")
        if i + 1 < len(parts) - 1:
            proj = parts[i + 1]
            if base in ("About Steady", "How Steady wants things done"):
                return f"{base} ({proj})"
    return base[:120]


def claude_memory(files: dict[str, str], plan: Plan) -> list[Item]:
    out = []
    for path, text in sorted(files.items()):
        if not path.endswith(".md"):
            continue
        plan.files += 1
        meta, body = _frontmatter(text)
        subj = _subject(meta, path)
        for raw in body.splitlines():
            line = raw.strip()
            if not re.match(r"^[-*]\s+", line):
                continue
            line = re.sub(r"^[-*]\s+", "", line)
            line = re.sub(r"^\[(stated|inferred|confirmed)\]\s*", "", line, flags=re.I).strip()
            if len(line) < MIN_LEN:
                plan.skip("too short")
                continue
            if secret_reason(line):
                plan.skip("secret (key, password, card, account or ID number)")
                continue
            when, _ = said_on(line)
            out.append(Item(content=f"{subj}: {line[:MAX_LEN]}", kind=kind_of(line, path),
                            source="claude-memory", file=path, subject=subj, said_on=when,
                            private=is_personal(line, path, meta.get("description", "")),
                            confidence=0.9))
    return out


_DURABLE_RE = re.compile(
    r"\b(i am|i'm|im|i own|i have|i run|i started|i sold|i built|i'm building|i am building|"
    r"my (business|businesses|company|companies|llc|partner|goal|goals|plan|brand|site|"
    r"website|app|course|store|team|clients?|investor|son|wife|kid|name)|"
    r"we (own|run|have|are building|sell|built)|our (business|company|goal|plan|brand)|"
    r"i want (jackson|you|him|it) to|jackson (should|needs to|has to|will)|"
    r"i (always|never|prefer|like|hate|don't like|do not like|need)|from now on)\b", re.I)


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if p.strip()]


def _chat_items(convs: list[tuple[str, list[tuple[str, str | None]]]], source: str,
                plan: Plan, per_conv: int = 40) -> list[Item]:
    out = []
    for title, msgs in convs:
        kept = 0
        for text, when in msgs:
            for s in _sentences(text):
                if kept >= per_conv:
                    break
                if s.endswith("?") or len(s) < MIN_LEN + 10:
                    continue
                if not _DURABLE_RE.search(s):
                    continue
                if secret_reason(s):
                    plan.skip("secret (key, password, card, account or ID number)")
                    continue
                subj = (title or "Untitled chat").strip()[:120]
                label = "ChatGPT" if source == "chatgpt" else "Claude"
                date = f", {when}" if when else ""
                out.append(Item(content=f"Steady said ({label}{date}, \"{subj}\"): {s[:MAX_LEN]}",
                                kind=kind_of(s, ""), source=source, file=subj, subject=subj,
                                said_on=when, private=is_personal(s), confidence=0.7))
                kept += 1
    return out


def _day(ts) -> str | None:
    if ts in (None, ""):
        return None
    try:
        if isinstance(ts, (int, float)):
            return datetime.fromtimestamp(float(ts), UTC).date().isoformat()
        return str(ts)[:10]
    except (ValueError, OverflowError, OSError):
        return None


def chatgpt(data: list, plan: Plan) -> list[Item]:
    convs = []
    for c in data:
        msgs = []
        for node in (c.get("mapping") or {}).values():
            m = (node or {}).get("message") or {}
            if ((m.get("author") or {}).get("role")) != "user":
                continue
            parts = (m.get("content") or {}).get("parts") or []
            text = "\n".join(p for p in parts if isinstance(p, str))
            if text.strip():
                msgs.append((m.get("create_time") or 0, text, _day(m.get("create_time"))))
        msgs.sort(key=lambda t: t[0] or 0)
        convs.append((c.get("title") or "", [(t, d) for _, t, d in msgs]))
    plan.files += len(convs)
    return _chat_items(convs, "chatgpt", plan)


def claude_chats(data: list, plan: Plan) -> list[Item]:
    convs = []
    for c in data:
        msgs = []
        for m in c.get("chat_messages") or []:
            if m.get("sender") != "human":
                continue
            text = m.get("text") or "\n".join(
                b.get("text", "") for b in m.get("content") or []
                if isinstance(b, dict) and b.get("type") == "text")
            if text.strip():
                msgs.append((text, _day(m.get("created_at"))))
        convs.append((c.get("name") or "", msgs))
    plan.files += len(convs)
    return _chat_items(convs, "claude-chat", plan)


def _conversations(raw: bytes, plan: Plan) -> list[Item]:
    data = json.loads(raw)
    if not isinstance(data, list) or not data:
        return []
    first = data[0] if isinstance(data[0], dict) else {}
    if "mapping" in first:
        return chatgpt(data, plan)
    if "chat_messages" in first:
        return claude_chats(data, plan)
    plan.skip("conversations.json in a format I don't know")
    return []


def read_zip(blob: bytes) -> dict[str, bytes]:
    """Every regular file in the zip, within the size limits; no links or climbing out."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > MAX_ENTRIES:
            raise ValueError(f"zip has {len(infos)} files, over {MAX_ENTRIES}")
        if sum(i.file_size for i in infos) > MAX_UNPACKED:
            raise ValueError("zip would unpack to over 600 MB")
        out = {}
        for i in infos:
            name = i.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/") or \
                    any(p.lower() == ".git" for p in name.split("/")):
                continue
            if (i.external_attr >> 16) & 0o170000 == 0o120000:  # symlink
                continue
            out[name] = z.read(i)
        return out


def plan(blobs: dict[str, bytes]) -> Plan:
    """Dry run over named files (zips are opened). Writes nothing."""
    p = Plan()
    items: list[Item] = []
    files: dict[str, bytes] = {}
    for name, blob in blobs.items():
        if name.lower().endswith(".zip"):
            files.update({f"{name}/{k}": v for k, v in read_zip(blob).items()})
        else:
            files[name] = blob
    md = {}
    for name, blob in files.items():
        base = name.rsplit("/", 1)[-1].lower()
        if base == "conversations.json":
            found = _conversations(blob, p)
            items += found
            src = found[0].source if found else "unknown"
            p.sources[src] = p.sources.get(src, 0) + len(found)
        elif base.endswith(".md"):
            # path inside the memory export: from the first known folder on
            parts = name.split("/")
            for i, part in enumerate(parts):
                if part in ("areas", "people", "projects", "topics") or \
                        part in ("profile.md", "preferences.md"):
                    md["/".join(parts[i:])] = blob.decode("utf-8", "replace")
                    break
    if md:
        found = claude_memory(md, p)
        items += found
        p.sources["claude-memory"] = len(found)
    p.items = dedupe(items, p)
    return p


def dedupe(items: list[Item], p: Plan, near: float = 0.85) -> list[Item]:
    keep: list[Item] = []
    seen: set[str] = set()
    by_subject: dict[str, list[set[str]]] = {}
    for it in items:
        n = norm(it.content.split(": ", 1)[-1])
        if n in seen:
            p.skip("duplicate")
            continue
        toks = _tokens(it.content.split(": ", 1)[-1])
        bucket = by_subject.setdefault(it.subject.split(" (")[0], [])
        if toks and any(len(toks & o) / len(toks | o) >= near for o in bucket):
            p.skip("near-duplicate")
            continue
        seen.add(n)
        bucket.append(toks)
        keep.append(it)
    return keep


def apply(db, tenant_id, p: Plan, *, user_id=None, import_id: str) -> dict:
    """Write a plan. Same stable keys, so a second run of the same file adds nothing."""
    from .memory import write_memory

    added = same = 0
    for it in p.items:
        rec = write_memory(
            db, tenant_id=tenant_id, kind=it.kind, epistemic="fact", content=it.content,
            source_type="import", source_ref=f"{it.source}:{it.file}"[:500],
            source_detail={"source": it.source, "file": it.file, "subject": it.subject,
                           "said_on": it.said_on, "import_id": import_id},
            key=it.key, confidence=it.confidence,
            access_scope="owner_only" if it.private else "tenant", user_id=user_id)
        if (rec.source_detail or {}).get("import_id") == import_id:
            added += 1
        else:
            same += 1
    return {"stored": added, "already_there": same}


def items_json(p: Plan) -> list[dict]:
    return [asdict(i) for i in p.items]


def main(argv: list[str] | None = None) -> int:
    """python -m jackson_api.history_import FILE [FILE...]  -> dry-run summary as JSON."""
    import sys
    from pathlib import Path

    args = argv if argv is not None else sys.argv[1:]
    out_items = "--items" in args
    paths = [a for a in args if not a.startswith("--")]
    p = plan({Path(a).name: Path(a).read_bytes() for a in paths})
    print(json.dumps(items_json(p) if out_items else p.summary(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

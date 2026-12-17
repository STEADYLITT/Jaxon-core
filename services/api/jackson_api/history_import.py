"""ADR-243: bring Steady's years of talks with "Jackson" in ChatGPT and Claude into Jackson's
own memory.

Reads three kinds of export:
- claude.ai memory export: a zip of markdown notes (profile, preferences, areas, people,
  projects, topics), one fact per bullet line;
- ChatGPT data export: conversations.json (conversations with a `mapping` of messages);
- Claude data export: conversations.json (conversations with `chat_messages`);
- a written history archive (.txt, .md, or .pdf where the server has pdftotext): a long
  document in parts, with dated notes ("2025-09-21 | User report / request — ...") and
  saved documents. From dated notes it keeps only what he reported, never what an
  assistant suggested; whole parts about his personal life are private.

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
    r"debt|credit score|bankrupt\w*|salary|payroll|paystubs?|cys|child services|"
    r"work[- ]release|jail|born (on |in )?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*|"
    r"date of birth|dob|"
    r"incarcerat\w*|rehab|relaps\w*|addict\w*|subutex|suboxone|buprenorphine|seizures?|"
    r"overdos\w*|sobriety|recovery from)\b", re.I)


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


# --- written history archive -------------------------------------------------------------
_DOT_LEADER = re.compile(r"(\s\.){3,}\s*\d*\s*$")
_PART_RE = re.compile(r"^PART\s+([IVX]+)\b")
_SECTION_RE = re.compile(r"^(\d{1,2}[A-H]?)\.\s+(\S.{2,90})$")
_DOC_RE = re.compile(r"^Document\s+(\d+)\.\s+(.{3,100})$")
_ENTRY_RE = re.compile(r"^(?P<d>(?:19|20)\d\d-\d\d-\d\d)\s*\|\s*(?P<who>[^—–|]{3,60}?)\s*[—–-]\s+"
                       r"(?P<t>.*)$")
_TAG_RE = re.compile(r"^\[[A-Z_]+\]")
# A group of dated notes about his personal life: every note under it is private.
_PERSONAL_GROUP_RE = re.compile(
    r"\b(health|longevity|living (longer|forever)|relationship|family|legal|personal|"
    r"reconciliation|recovery|fitness|consciousness|immortal\w*)\b", re.I)
_ARCHIVE_MIN_LINES = 40


def _archive_lines(text: str) -> list[str]:
    lines = [ln.strip() for ln in text.replace("\f", "\n").splitlines()]
    lines = [ln for ln in lines if ln and not ln.isdigit()]
    # running page headers: a short line that repeats on many pages
    counts: dict[str, int] = {}
    for ln in lines:
        if len(ln) < 80:
            counts[ln] = counts.get(ln, 0) + 1
    headers = {ln for ln, n in counts.items() if n >= 5 and not _ENTRY_RE.match(ln)}
    return [ln for ln in lines if ln not in headers and not _DOT_LEADER.search(ln)]


def is_archive(text: str) -> bool:
    """At least five dated notes ("2025-09-21 | User report — ...") in the first lines."""
    dated = sum(1 for ln in text.splitlines()[:20_000] if _ENTRY_RE.match(ln.strip()))
    return dated >= 5


def archive(text: str, name: str, plan: Plan) -> list[Item]:
    """A long written history: parts, numbered sections, dated notes, saved documents.

    Part II-style personal parts (a PART heading about personal history, health or
    relationships) are private whole. Dated notes keep only what he reported himself.
    """
    lines = _archive_lines(text)
    if len(lines) < _ARCHIVE_MIN_LINES:
        return []
    plan.files += 1
    out: list[Item] = []
    part, part_private = "", False
    section = ""
    group, group_private = "", False
    doc = ""
    entry: dict | None = None
    para: list[str] = []
    started = False
    title_open = False  # the line after a heading may finish its title

    def add(content: str, subject: str, private: bool, when: str | None, conf: float,
            kind: str | None = None) -> None:
        content = re.sub(r"\s+", " ", content).strip()
        if len(content) < MIN_LEN + 10:
            plan.skip("too short to be a fact")
            return
        if secret_reason(content):
            plan.skip("secret (key, password, card, account or ID number)")
            return
        if "[" in content and "omitted]" in content and len(content) < 120:
            plan.skip("only a redacted detail")
            return
        out.append(Item(
            content=f"{subject}: {content[:MAX_LEN]}", kind=kind or kind_of(content, ""),
            source="history-archive", file=name, subject=subject[:120], said_on=when,
            private=private or is_personal(content), confidence=conf))

    def flush_entry() -> None:
        nonlocal entry
        if entry:
            who = entry["who"].lower()
            if "user" in who or "owner" in who:
                add(entry["text"], f"Steady said ({entry['d']}, {group or 'history'})",
                    part_private or group_private, entry["d"], 0.7)
            else:
                plan.skip("assistant suggestion, not his own words")
        entry = None

    def flush_para() -> None:
        nonlocal para
        if not para:
            return
        text_ = " ".join(para)
        para = []
        if doc:
            subject, conf, kind = f"Saved doc: {doc}", 0.5, "business_fact"
        else:
            subject, conf, kind = f"History archive: {section or part or 'summary'}", 0.6, None
        # one item per two or three sentences, so each memory stays one idea
        chunk = ""
        for s in _sentences(text_):
            if chunk and len(chunk) + len(s) > 420:
                add(chunk, subject, part_private, None, conf, kind)
                chunk = ""
            chunk = f"{chunk} {s}".strip()
        if chunk:
            add(chunk, subject, part_private, None, conf, kind)

    for ln in lines:
        m = _PART_RE.match(ln)
        if m:
            flush_entry()
            flush_para()
            started = True
            part = f"Part {m.group(1)}"
            part_private = bool(_PERSONAL_GROUP_RE.search(ln))
            section, group, group_private, doc = "", "", False, ""
            title_open = False
            continue
        if part == "Part V":
            continue  # notes about the archive itself, not about him
        if not started or _TAG_RE.match(ln):
            continue
        m = _DOC_RE.match(ln)
        if m:
            flush_entry()
            flush_para()
            doc = m.group(2).strip()
            title_open = True
            continue
        if title_open and entry is None and len(ln) < 45 and not ln.endswith("."):
            if doc:
                doc = f"{doc} {ln}"
            elif section:
                section = f"{section} {ln}"
            title_open = False
            continue
        title_open = False
        m = _ENTRY_RE.match(ln)
        if m:
            flush_entry()
            flush_para()
            entry = {"d": m.group("d"), "who": m.group("who"), "text": m.group("t")}
            continue
        m = _SECTION_RE.match(ln)
        if m and not doc and not entry and not ln.endswith("."):
            flush_para()
            section = m.group(2).strip()
            title_open = True
            continue
        if entry is not None:
            # a short line with no full stop after a note is the next group's heading
            if len(ln) < 70 and not ln.endswith((".", ",", ";", ":", "”", "\"", ")")) \
                    and ln[:1].isupper() \
                    and entry["text"].rstrip().endswith((".", ")", "”", "\"")):
                flush_entry()
                group = ln
                group_private = bool(_PERSONAL_GROUP_RE.search(ln))
                continue
            entry["text"] += " " + ln
            continue
        if part.startswith("Part III") and len(ln) < 70 and not ln.endswith("."):
            group = ln
            group_private = bool(_PERSONAL_GROUP_RE.search(ln))
            continue
        if not section and not doc:
            continue  # a part's own heading lines and introduction: about the archive
        para.append(ln)
    flush_entry()
    flush_para()
    return out


def _pdf_text(blob: bytes, plan: Plan) -> str:
    """Text of a PDF with the poppler pdftotext tool, where the server has it."""
    import shutil
    import subprocess
    import tempfile

    exe = shutil.which("pdftotext")
    if not exe:
        plan.skip("PDF (this server can't read PDFs: send the text version)")
        return ""
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(blob)
        f.flush()
        try:
            res = subprocess.run([exe, "-enc", "UTF-8", f.name, "-"], capture_output=True,
                                 timeout=120, check=False)
        except subprocess.TimeoutExpired:
            plan.skip("PDF took too long to read")
            return ""
    if res.returncode != 0:
        plan.skip("PDF could not be read")
        return ""
    return res.stdout.decode("utf-8", "replace")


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
        elif base.endswith((".txt", ".pdf")) or (base.endswith(".md") and "/" not in name):
            text = _pdf_text(blob, p) if base.endswith(".pdf") else blob.decode("utf-8",
                                                                                "replace")
            if text and is_archive(text):
                found = archive(text, name.rsplit("/", 1)[-1], p)
                items += found
                p.sources["history-archive"] = p.sources.get("history-archive", 0) + len(found)
            elif text:
                p.skip("text file that isn't a history archive")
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

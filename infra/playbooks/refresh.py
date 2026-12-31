"""Rebuild services/api/jackson_api/playbooks/ from a checkout of Marketing Skills (ADR-261).

    git clone https://github.com/coreyhaines31/marketingskills /tmp/ms
    python -I infra/playbooks/refresh.py /tmp/ms

Keeps the know-how and drops what Jackson's workers can't use: the front matter, "ask the
user first" steps, tool and partner lists, links to other skills, and code blocks. Read the
diff before committing: these words go into every worker's instructions.
"""

import re
import subprocess
import sys
from pathlib import Path

SKILLS = ["ab-testing", "ad-creative", "ads", "ai-seo", "cold-email", "competitor-profiling",
          "content-strategy", "copywriting", "cro", "customer-research", "emails", "offers",
          "pricing", "social"]
DROP = re.compile(
    r"^(before |initial assessment|how to use|reference|related skills|tool |tools |"
    r"task-specific|questions to ask|saving raw|output format|deliverable|data & bench|"
    r"sender setup|platform setup|how this skill|generating ad visuals|agent-native|"
    r"ai avatars|editing & repurposing|implementation$|batch generation|updating profiles|"
    r"iteration log|google rsa|raw data|scheduling best|agentic exp|run it as|"
    r"research process|quick scan|handling multiple|modern meta|programmatic|"
    r"pricing page teardown|pricing checklist|treat content)", re.I)
# lines that ask someone a question, open a file, or quote a statistic a draft might repeat
SKIP = re.compile(r"references/|see \*\*|\.agents/|\.md\b|npx |https?://|inputs/|ask the user|"
                  r"the user provides|user says|\*\* skill|\[\[#|firecrawl|web_fetch|cites clearer|"
                  r"skills-marketing-library|the repo|this skill", re.I)
MAX = 9000
OUT = Path(__file__).resolve().parents[2] / "services/api/jackson_api/playbooks"


def trim(text: str) -> str:
    text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)
    text = re.sub(r"```.*?```\n?", "", text, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)  # links to files that aren't here
    parts = re.split(r"(?m)^(?=## )", text)
    keep = [p for p in parts[1:] if not DROP.match(p[3:].split("\n", 1)[0].strip())]
    lines = [ln for ln in "".join(keep).splitlines()
             if not SKIP.search(ln)]
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if len(out) > MAX:  # whole sections only, never cut mid-sentence
        got = ""
        for p in re.split(r"(?m)^(?=##+ )", out):
            if len(got) + len(p) > MAX:
                break
            got += p
        out = got.strip()
    return out + "\n"


def main(src: Path) -> None:
    sha = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"], check=True,
                         capture_output=True, text=True).stdout.strip()
    OUT.mkdir(exist_ok=True)
    for name in SKILLS:
        body = trim((src / "skills" / name / "SKILL.md").read_text(encoding="utf-8"))
        (OUT / f"{name}.md").write_text(body, encoding="utf-8")
        print(f"{name}: {len(body)}")
    lic = (src / "LICENSE").read_text(encoding="utf-8")
    (OUT / "LICENSE.md").write_text(
        f"# Marketing Skills by Corey Haines (MIT)\n\nShortened from "
        f"coreyhaines31/marketingskills, commit {sha}, by infra/playbooks/refresh.py.\n\n"
        f"{lic}", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

"""ADR-160: Steady's house rules for every draft Jackson writes.

- No hype, no get-rich language, no fake urgency, no income, profit or win-rate claims.
- Steady's plain, direct voice. For Steady Trades University (stock trading education):
  price action, entries and exits, execution practice; members are scored on execution,
  not profit. Education only, with the risk line added by code.

The rules are checked by code (`hype()`, part of `connectors.claims.check_claims`, so
every gate and the Post button enforce them) and given to the model in every prompt.
"""

import re

STU_WHAT = ("stock trading education from Steady: reading price action, planning entries "
            "and exits, managing risk and practising execution on market replay with an AI "
            "coach. Members are scored on how well they execute their plan, not on profit.")
STU_AUDIENCE = ("people learning to trade stocks and options, from beginners to traders who "
                "keep breaking their own rules and want to practise execution")
STU_OFFER = "stock trading education: price action, entries and exits, practice on replay"
DISCLAIMER = "Education only, not financial advice. Trading involves risk of loss."

VOICE = (
    "Voice: write like Steady talks: plain, direct, short sentences, one trader talking to "
    "another. No hype, no get-rich language, no fake urgency (only a real date from the "
    "facts), no income, profit, account-growth or win-rate claims, no 'secret strategy', no "
    "guru talk, no emojis. Teach one concrete thing (price action, an entry or exit, risk, "
    "sticking to a plan) and invite people to practise. Results are about execution, never "
    "money made.")

# (pattern, plain reason). Phrases that are about NOT chasing profit are removed first.
_OK = re.compile(r"\bnot (on |for |about )?(profits?|p&l|pnl|money made)\b", re.I)
_RULES = [
    (r"\b(make|making|earn|earning)\s+(real\s+)?(money|income|profits?|cash|\$)"
     r"|\b(passive|side|extra|full[- ]time) income\b|\breplace your (job|income|salary)\b"
     r"|\bquit your (day )?job\b|\bfinancial freedom\b|\b(six|seven|6|7)[- ]figures?\b"
     r"|\bconsistent(ly)? profit|\bprofitable trader|\bgrow your account\b"
     r"|\b(double|triple|10x|\d+x) your (money|account|portfolio)\b",
     "income or profit claim (not allowed: no promises of money)"),
    (r"\bwin[- ]?rate\b|\b\d{2,3}\s?%\s*(win|accura|success|hit rate)|\bnever lose\b"
     r"|\bcan'?t lose\b|\bwinning trades?\b|\bsure thing\b|\b(high|insane) accuracy\b",
     "win-rate or accuracy claim (not allowed)"),
    (r"\bget(ting)? rich\b|\brich quick\b|\bmillionaire\b|\blambo\b|\beasy money\b"
     r"|\blife[- ]changing (money|income|wealth)\b|\bmoney printer\b|\bgenerational wealth\b",
     "get-rich language (not allowed)"),
    (r"\bact now\b|\bhurry\b|\bdon'?t miss (out|this)\b|\bbefore it'?s too late\b"
     r"|\blimited time\b|\blast chance\b|\bnow or never\b|\bselling (fast|out)\b"
     r"|\b\d+\s+(spots|seats|places)\s+(left|remaining)\b|\bspots? (are )?(filling|limited)\b"
     r"|\bfomo\b|\bwhile (it|they) lasts?\b",
     "fake urgency (only a real date from the facts is allowed)"),
    (r"\bsecret (strategy|formula|system|method)\b|\bthe only strategy\b|\bholy grail\b"
     r"|\bgame[- ]?changer\b|\bcrush(ing)? (it|the market)\b|\binsane (gains|results|profits?)"
     r"|\bexplosive (gains|growth|profits?)\b|\bguru\b|\bunlock your (potential|wealth)\b"
     r"|\bbeat the market\b",
     "hype or guru talk (say the concrete thing instead)"),
]


def hype(text: str) -> list[str]:
    """Problems with the house rules (empty = clean)."""
    t = _OK.sub(" ", text or "")
    out = []
    for pattern, reason in _RULES:
        m = re.search(pattern, t, re.IGNORECASE)
        if m:
            out.append(f"'{m.group(0)}': {reason}")
    return out


def is_trading(name: str | None, kind: str | None = None) -> bool:
    """Steady Trades University (and anything else marked as trading education)."""
    n = (name or "").lower()
    return "steady trades" in n or (kind or "").lower() in ("trading_education", "trading")


def with_disclaimer(text: str) -> str:
    """The risk line, once, at the end (added by code, never by the model)."""
    t = (text or "").rstrip()
    return t if DISCLAIMER.lower() in t.lower() else f"{t}\n\n{DISCLAIMER}"

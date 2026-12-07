"""ADR-182: objection answers for custom builds and the AI sales coach.

The founder-led call script (ADR-164) answers objections for the missed-call bundle only.
These cover the other two offers, in the same plain style: agree, answer with what is
true, offer the free 15-minute consult. No prices are named (they stay [PRICE] in the
proposal), and no results, clients or guarantees are claimed.
"""

SHEETS = [
    {"offer": "custom-builds", "name": "Custom builds", "objections": [
        {"they": "Custom sounds expensive.",
         "you": "It can be, so the price is written down before any work: a fixed scope, "
                "and you see it working before you pay the rest. If it's not worth it, "
                "I'll say so in the 15 minutes."},
        {"they": "We already use an app for that.",
         "you": "Then keep it. Often the fix is a small piece that connects what you "
                "already use. Show me the step you still do by hand."},
        {"they": "I don't have time for a project.",
         "you": "Your part is a 15-minute call, one person who answers questions, and "
                "testing it at the end. I do the rest."},
        {"they": "What if it breaks after you're done?",
         "you": "That's in the proposal: who fixes what, and an optional monthly plan. "
                "You own your accounts and your data either way."},
        {"they": "Can I see something you built?",
         "you": "Yes: {real_build_or_demo_url}. If it's a demo it says DEMO; I only show "
                "work I really did."},
        {"they": "Send me some information.",
         "you": "I will. To send the right thing: what's the one task you'd fix first? "
                "Or grab 15 minutes here: {booking_link}"},
    ]},
    {"offer": "sales-coach", "name": "AI sales coach", "objections": [
        {"they": "My reps won't use it.",
         "you": "Ten minutes a day on your own script. You see who practised and which "
                "steps they skip, so it's easy to ask."},
        {"they": "AI can't sell like a person.",
         "you": "Agreed. It doesn't sell; it's the practice partner. The reps still make "
                "the real calls."},
        {"they": "We already do role-plays.",
         "you": "Then you know they work. This lets each rep practise any time, scored "
                "the same way, without pulling a manager off the floor."},
        {"they": "Does it work?",
         "you": "I'm piloting it with my own calls first. I won't quote numbers until "
                "they're real. Try a practice call yourself in the 15 minutes."},
        {"they": "Our calls are confidential.",
         "you": "Practice calls are role-plays, not customer calls. Reviewing real "
                "recordings is optional and only with your say-so."},
        {"they": "What does it cost?",
         "you": "Per rep, per month, and the first owner trial is free. I'll put the "
                "exact price in writing after we talk."},
    ]},
]

RULES = ["Agree first, then answer with what's true.",
         "Never name a number you can't back: no results, no close rates.",
         "End every answer with the next step: the free 15-minute consult."]


def sheet_md() -> str:
    out = ["# Steady Ventures: objection answers (custom builds, AI sales coach)", "",
           "The missed-call bundle's answers are in the pilot call script.", "",
           "## Rules", "", *[f"- {r}" for r in RULES], ""]
    for s in SHEETS:
        out += [f"## {s['name']}", ""]
        out += [f"- **\"{o['they']}\"** {o['you']}" for o in s["objections"]]
        out.append("")
    return "\n".join(out)

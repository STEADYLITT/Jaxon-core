"""ADR-257: GO tells the truth, the class plan has no webinar, LinkedIn drafts can be saved."""

import json

from jackson_api import content, preview
from jackson_api.marketing_plans import CLASSES
from jackson_api.models import CHANNELS


def test_class_plan_has_no_webinar():
    words = json.dumps({k: v for k, v in CLASSES.items() if k not in ("key", "sources")})
    assert "webinar" not in words.lower().replace("no webinar", "")
    assert all(s["kind"] != "human" or "webinar" not in s["title"].lower()
               for s in CLASSES["steps"])


def test_linkedin_is_a_draft_channel_everywhere():
    assert "linkedin" in CHANNELS
    assert set(preview.LOOK) == set(CHANNELS)
    assert set(content.LIMITS) == set(CHANNELS)

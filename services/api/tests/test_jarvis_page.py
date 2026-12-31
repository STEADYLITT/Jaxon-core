"""ADR-262: the Jarvis screen. Real Chromium against the real API, on a TV and a laptop."""

from contextlib import contextmanager

import pytest
from conftest import auth
from test_console_ui import EXE
from test_jarvis_launch import lane, out  # noqa: F401 - fixtures

GL = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]


@contextmanager
def jarvis(client, world, token, w=1920, h=1080, film=False, keep=None, **more):
    from playwright.sync_api import sync_playwright

    def proxy(route, request):
        r = client.request(request.method, request.url.removeprefix("http://console.test"),
                           content=request.post_data_buffer,
                           headers={k: v for k, v in request.headers.items()
                                    if k.lower() in ("authorization", "content-type")})
        keep = ("content-type", "content-security-policy", "permissions-policy")
        route.fulfill(status=r.status_code, body=r.content,
                      headers={k: v for k, v in r.headers.items() if k.lower() in keep})

    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=EXE, args=[
            *(["--no-sandbox"] if EXE else []), *(GL if keep else [])])
        page = b.new_page(viewport={"width": w, "height": h}, **more)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.route("**/*", proxy)
        if film:
            page.add_init_script("localStorage.setItem('jarvis.film', '1')")
        for k, v in (keep or {}).items():
            page.add_init_script(f"localStorage.setItem('jarvis.{k}', '{v}')")
        page.goto("http://console.test/jarvis")
        page.fill("#token", token)
        page.fill("#tenant", str(world.tenant_a))
        page.click("#manual button")
        page.wait_for_selector("#groups .g", state="attached")
        try:
            yield page, errors
        finally:
            b.close()


def say(page, text):
    with page.expect_response("**/jarvis/say"):
        page.fill("#say", text)
        page.press("#say", "Enter")
    page.wait_for_timeout(300)


@pytest.fixture()
def loaded(client, world, make_token):
    h = auth(make_token, world.alice)
    base = f"/tenants/{world.tenant_a}/jarvis"
    client.get(f"{base}/board", headers=h)
    client.post(f"{base}/names", headers=h, json={"names": [
        {"match": ["Jo Sample"], "say": "a client"}]})
    r = client.post(f"{base}/work", headers=h, json={"source": "test", "items": [
        {"key": "k1", "title": "Site for Jo Sample", "work": "builds", "state": "building",
         "steps": [3, 8]},
        {"key": "k2", "title": "<b>Shop</b> page", "film_title": "Shop page", "work": "builds",
         "state": "waiting", "needs": "pick a color"},
        {"key": "k3", "title": "Old site", "work": "builds", "state": "finished"}]})
    assert r.status_code == 200, r.text
    return make_token(world.alice)


def test_talk_moves_the_board(client, world, loaded):
    with jarvis(client, world, loaded) as (page, errors):
        assert page.evaluate("document.featurePolicy.allowsFeature('microphone')")
        say(page, "open builds")
        page.wait_for_selector("#group .cols h3")
        assert [h.inner_text().split("\n")[0] for h in page.query_selector_all(".cols h3")] == [
            "Finished", "Being built", "Not started"]
        assert "<b>Shop</b> page" in page.inner_text("#group")  # text, never markup
        say(page, "fix the booking page")
        page.wait_for_selector(".w.ask")
        assert "Saved, not started" in page.inner_text(".w.ask")
        assert "Saved in Builds" in page.inner_text("#log")
        page.click(".w.ask button:has-text('Start it')")
        page.wait_for_selector(".w.ask:has-text('Started, waiting its turn')")
        say(page, "go back")
        page.wait_for_selector("#home:not([hidden])")
        assert errors == []


@pytest.mark.parametrize("w, h", [(3840, 2160), (1366, 768)])
def test_filming_hides_names_and_nothing_spills(client, world, loaded, w, h):
    with jarvis(client, world, loaded, w, h, film=True) as (page, errors):
        say(page, "good morning")
        assert "Shop page: pick a color" in page.inner_text("#a")
        assert "Jo Sample" not in page.content()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth && "
                             "document.documentElement.scrollHeight <= innerHeight")
        assert errors == []


@pytest.mark.parametrize("w, h", [(3840, 2160), (1920, 1080), (1366, 768)])
def test_the_launch_line_reads_back_then_goes_on_okay(client, world, make_token, owner_db, maker,
                                                      drain, lane, w, h):  # noqa: F811
    lane.limits()
    lane.ad()
    lane.email()
    for ch in ("x", "facebook", "linkedin"):
        lane.post_item(ch)
    fits = ("document.documentElement.scrollHeight <= innerHeight && ['lane','read'].every(i => {"
            "const e = document.getElementById(i); return e.scrollHeight <= e.clientHeight + 2})")
    with jarvis(client, world, make_token(world.alice), w, h) as (page, errors):
        page.click("#groups .g:has-text('A biz')")
        page.click("#outb")
        page.wait_for_selector("#clock:not([hidden])", timeout=45000)
        assert "Say okay and your phrase" in page.inner_text("#clock")
        assert len(page.query_selector_all(".lb.ready")) == 5 and page.evaluate(fits)
        page.fill("#say", "hold the ads")
        page.press("#say", "Enter")
        page.wait_for_selector(".lb.held:has-text('Google ads')")
        page.wait_for_selector("#clock:not([hidden])", timeout=45000)
        page.fill("#say", "okay")
        page.press("#say", "Enter")
        page.wait_for_selector(".lb.going:has-text('Email')")
        assert "Going out now: Email, X, Facebook and LinkedIn." in page.inner_text("#la")
        lane.work()
        page.wait_for_selector(".lb.out:has-text('LinkedIn')")
        assert not lane.w.to("googleads.googleapis.com") and errors == []


def test_agents_screen_names_keys_never_values(client, world, make_token, monkeypatch):
    monkeypatch.setenv("INSTANTLY_API_KEY", "never-show-this-1234567890")
    with jarvis(client, world, make_token(world.alice)) as (page, errors):
        say(page, "show me Jackson's agents")
        page.wait_for_selector(".desk")
        assert "never-show" not in page.content()
        assert page.query_selector(".desk.miss p.no") and errors == []


def test_page_is_static_and_only_it_may_listen(client):
    r = client.get("/jarvis")
    assert "microphone=(self)" in r.headers["permissions-policy"]
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert "microphone=()" in client.get("/console").headers["permissions-policy"]
    for bad in ("..%2Fmodels.py", "saira-OFL.txt", "nope.js"):
        assert client.get(f"/jarvis/{bad}").status_code == 404


EARS = """() => { window.said = []; window.played = []; const blobs = {};
  const make = URL.createObjectURL.bind(URL);
  URL.createObjectURL = b => { const u = make(b); blobs[u] = b; return u; };
  const speak = u => { said.push(u.text); setTimeout(() => u.onend && u.onend(), 5); };
  Object.defineProperty(window, 'speechSynthesis',
    {value: {speak, cancel() {}, getVoices: () => []}});
  window.SpeechSynthesisUtterance = function (t) { this.text = t; };
  window.Audio = function (url) { this.pause = () => {}; this.play = async () => {
    played.push(await blobs[url].text()); setTimeout(() => this.onended(), 5); }; }; }"""


@pytest.mark.parametrize("fails_at", [None, 0, 2])
def test_premium_voice_says_every_word_and_falls_back_free(client, world, make_token,
                                                           fails_at):
    text = " ".join(f"Box {i} sends forty emails today to people who asked about a new site."
                    for i in range(1, 13))
    with jarvis(client, world, make_token(world.alice)) as (page, errors):
        page.evaluate(EARS)
        got = page.evaluate("""async ([text, failsAt]) => { const asked = [], states = [];
            const v = JarvisVoice({onHeard() {}, onState: (s, why) => states.push(why || s),
                fetchAudio: async t => { asked.push(t); if (asked.length - 1 === failsAt)
                    throw new Error('409'); return new Blob([t]); }});
            v.usePremium(true); await v.say(text);
            return {asked, states, said, played}; }""", [text, fails_at])
        assert max(len(a) for a in got["asked"]) <= 300 and errors == []
        assert " ".join(got["played"] + got["said"]) == text
        assert bool(got["said"]) is (fails_at is not None)
        assert any("free one" in s for s in got["states"]) is (fails_at is not None)
        assert got["states"][-1] == "idle"


def test_picking_the_premium_voice(client, world, make_token, monkeypatch):
    from jackson_api.connectors import voice as V

    class Fake:
        def speak(self, vid, text):
            assert vid == "voice-1"
            return b"ID3" + text.encode()
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k-never-shown")
    monkeypatch.setenv("JARVIS_VOICE_ID", "voice-1")
    monkeypatch.setattr(V, "voice_backend", Fake)
    with jarvis(client, world, make_token(world.alice)) as (page, _):
        page.evaluate(EARS)
        page.click("#srcb")
        page.select_option("#voice", "premium")
        say(page, "stop the browsers")
        page.wait_for_timeout(500)
        assert page.evaluate("played") == ["ID3The browsers aren't running."]
        assert page.evaluate("said") == [] and "k-never-shown" not in page.content()


def test_the_page_may_really_play_the_voice(client, world, make_token):
    """A real sound through the real page rules: a blob the policy blocks would never start."""
    import base64
    import io
    import wave

    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\0\0" * 800)
    with jarvis(client, world, make_token(world.alice)) as (page, errors):
        got = page.evaluate("""async b64 => { const states = [];
            const raw = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
            const v = JarvisVoice({onHeard() {}, onState: (s, why) => states.push(why || s),
                fetchAudio: async () => new Blob([raw], {type: 'audio/wav'})});
            v.usePremium(true); await v.say('Good morning.'); return states; }""",
                            base64.b64encode(b.getvalue()).decode())
        assert "speaking" in got and not any("free one" in s for s in got), (got, errors)


# --- the 3D world (ADR-266) --------------------------------------------------------------------

STEP = "s => { for (let i = 0; i < s * 20; i += 1) jarvisWorld.sim(0.05); jarvisWorld.step(0.001) }"


def test_the_world_wakes_follows_the_work_and_steps_aside(client, world, loaded):
    keep = {"look": "force", "clock": "1", "opening": "always"}
    with jarvis(client, world, loaded, 1366, 768, film=True, keep=keep) as (page, errors):
        page.wait_for_function("window.jarvisWorld && board.groups.length")
        assert page.evaluate("jarvisWorld.waking && document.body.classList.contains('waking')")
        page.keyboard.press("a")  # any key ends the opening, and types nothing
        assert not page.evaluate("jarvisWorld.waking || document.body.classList.contains('waking')")
        assert page.input_value("#say") == ""
        page.evaluate(STEP, 2)
        # what the screens are painted from is already without names while filming
        assert "Jo Sample" not in page.evaluate("JSON.stringify(board)")
        r = client.post(f"/tenants/{world.tenant_a}/jarvis/work", json={"source": "test", "items": [
            {"key": "k1", "title": "Site for Jo Sample", "work": "builds", "state": "finished"},
            {"key": "k9", "title": "New lesson", "work": "builds", "state": "building"}]},
            headers={"Authorization": f"Bearer {loaded}"})
        assert r.status_code == 200, r.text
        page.evaluate("refresh()")
        page.wait_for_function("jarvisWorld.events.includes('finished') && "
                               "jarvisWorld.events.includes('started')")
        page.evaluate(STEP, 2)
        say(page, "wake up")
        assert page.evaluate("jarvisWorld.waking")
        page.evaluate(STEP, 8)
        page.wait_for_selector("#a:has-text('What are we working on')")
        say(page, "open builds")  # flies to that screen, then the group opens
        page.evaluate(STEP, 1)
        page.wait_for_selector("#group .cols h3")
        assert page.evaluate("document.getElementById('sky').hidden")
        assert errors == []


@pytest.mark.parametrize("more, why", [
    ({}, "no graphics card"), ({"reduced_motion": "reduce"}, "less motion")])
def test_a_computer_that_should_not_run_it_gets_the_plain_one(client, world, loaded, more, why):
    with jarvis(client, world, loaded, **more) as (page, errors):
        page.click("#srcb")
        page.wait_for_selector(f"#rows:has-text('{why}')")
        assert page.evaluate("document.getElementById('cv').offsetParent !== null && "
                             "!document.body.classList.contains('world')")
        assert errors == []


def test_a_pasted_work_list_lands_on_the_board(client, world, make_token):
    with jarvis(client, world, make_token(world.alice)) as (page, errors):
        page.click("#srcb")
        page.fill("#worklist", "not a list")
        page.click("#bring button")
        page.wait_for_selector("#bringsaid:has-text('whole thing')")
        page.fill("#worklist", '{"source": "Claude", "names": [{"match": ["Jo Sample"], "say": '
                  '"a client"}], "items": [{"key": "a1", "title": "Site for Jo Sample", '
                  '"work": "builds", "state": "waiting"}]}')
        page.click("#bring button")
        page.wait_for_selector("#bringsaid:has-text('Added 1, updated 0.')")
        page.wait_for_selector("#lists .w:has-text('Site for Jo Sample')")
        assert errors == []

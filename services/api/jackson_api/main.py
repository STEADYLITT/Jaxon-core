"""FastAPI entrypoint.

Phases 03-05: hosted-provider auth, tenant isolation, Postgres + migrations,
typed commands and the run API. No external service calls. Nothing executes
runs yet: durable workers arrive in phase 06.
"""

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import text

from . import __version__
from .contracts import AutonomyLevel, CommandType, EntityName, TaskState
from .db import get_engine
from .routes import router
from .routes_ads import router as ads_router
from .routes_agents import router as agents_router
from .routes_analytics import router as analytics_router
from .routes_browser import router as browser_router
from .routes_ceo import router as ceo_router
from .routes_city import router as city_router
from .routes_clips import router as clips_router
from .routes_community import router as community_router
from .routes_company import router as company_router
from .routes_connections import router as connections_router
from .routes_content import router as content_router
from .routes_courses import router as courses_router
from .routes_crm import router as crm_router
from .routes_dashboard import router as dashboard_router
from .routes_delivery_team import router as delivery_team_router
from .routes_factory_repos import router as factory_repos_router
from .routes_flip import router as flip_router
from .routes_galaxy import router as galaxy_router
from .routes_jackson import router as jackson_router
from .routes_jarvis import router as jarvis_router
from .routes_jarvis_board import router as jarvis_board_router
from .routes_jarvis_browsers import router as jarvis_browsers_router
from .routes_jarvis_launch import router as jarvis_launch_router
from .routes_jobs import router as jobs_router
from .routes_launches import router as launches_router
from .routes_launchkit import router as launchkit_router
from .routes_lines import router as lines_router
from .routes_marketing import router as marketing_router
from .routes_marketplaces import router as marketplaces_router
from .routes_memory import router as memory_router
from .routes_n8n import router as n8n_router
from .routes_offers import router as offers_router
from .routes_opportunities import router as opportunities_router
from .routes_org import router as org_router
from .routes_payouts import router as payouts_router
from .routes_pilot import router as pilot_router
from .routes_policy import router as policy_router
from .routes_portal import router as portal_router
from .routes_preview import router as preview_router
from .routes_re import router as re_router
from .routes_realestate import router as realestate_router
from .routes_reality import router as reality_router
from .routes_research_web import router as web_research_router
from .routes_retention_team import router as retention_team_router
from .routes_runs import router as runs_router
from .routes_safeguards import router as safeguards_router
from .routes_sales_team import router as sales_team_router
from .routes_shop import router as shop_router
from .routes_signal import router as signal_router
from .routes_simple import router as simple_router
from .routes_sites import router as sites_router
from .routes_team import router as team_router
from .routes_tools import router as tools_router
from .routes_voice import router as voice_router
from .routes_whop import router as whop_router
from .security import SecurityMiddleware, is_production
from .settings import cors_origins, load_settings

# ADR-086: crash-safe start-up. An unsafe production config still serves no tenant data
# (fail closed), but the app starts and every route says exactly which variable to fix.
from .system_health import startup_problems  # noqa: E402

STARTUP_PROBLEMS = startup_problems()

# ADR-148: secrets never logged (httpx request lines off; keys, tokens and capability links
# redacted on every handler, uvicorn's access log included)
from .redact import install as _redact_logs  # noqa: E402
from .runs import CommandError  # noqa: E402

_redact_logs()
app = FastAPI(title="Jackson OS API", version=__version__,
              **({"docs_url": None, "redoc_url": None, "openapi_url": None}
                 if is_production() else {}))
app.add_middleware(SecurityMiddleware)
if cors_origins():  # ADR-260: Jackson's Lovable board reads this API; bearer tokens, no cookies
    from fastapi.middleware.cors import CORSMiddleware

    app.add_middleware(CORSMiddleware, allow_origins=cors_origins(), allow_credentials=False,
                       allow_methods=["GET", "POST"],
                       allow_headers=["Authorization", "Content-Type"], max_age=600)
app.include_router(router)
app.include_router(runs_router)
app.include_router(policy_router)
app.include_router(memory_router)
app.include_router(tools_router)
app.include_router(browser_router)
app.include_router(agents_router)
app.include_router(opportunities_router)
app.include_router(shop_router)
app.include_router(content_router)
app.include_router(preview_router)
app.include_router(marketing_router)
app.include_router(flip_router)  # ADR-186
app.include_router(portal_router)  # ADR-209
app.include_router(re_router)  # ADR-192
app.include_router(pilot_router)
app.include_router(reality_router)
app.include_router(crm_router)
app.include_router(dashboard_router)
app.include_router(launches_router)
app.include_router(lines_router)
app.include_router(courses_router)
app.include_router(whop_router)
app.include_router(delivery_team_router)  # ADR-251
app.include_router(n8n_router)
app.include_router(voice_router)
app.include_router(web_research_router)
app.include_router(community_router)
app.include_router(realestate_router)
app.include_router(payouts_router)
app.include_router(analytics_router)
app.include_router(jackson_router)
app.include_router(jarvis_router)
app.include_router(jarvis_launch_router)  # ADR-263
app.include_router(jarvis_browsers_router)  # ADR-265
app.include_router(jarvis_board_router)  # ADR-262
app.include_router(offers_router)
app.include_router(company_router)
app.include_router(signal_router)
app.include_router(ads_router)
app.include_router(factory_repos_router)
app.include_router(clips_router)
app.include_router(marketplaces_router)
app.include_router(sites_router)
app.include_router(city_router)
app.include_router(connections_router)
app.include_router(launchkit_router)
app.include_router(ceo_router)
app.include_router(jobs_router)
app.include_router(simple_router)  # ADR-223
app.include_router(team_router)  # ADR-224
app.include_router(safeguards_router)  # ADR-243
app.include_router(sales_team_router)  # ADR-248
app.include_router(galaxy_router)  # ADR-254
app.include_router(org_router)  # ADR-259
app.include_router(retention_team_router)  # ADR-252


def _start_autopilot() -> None:
    """ADR-223: the daily real-estate run, in this process (never with an unsafe config)."""
    from . import simple

    if not STARTUP_PROBLEMS:
        simple.start()


app.router.on_startup.append(_start_autopilot)


def _start_kit_sweep() -> None:
    """ADR-240: Jackson checks the hands already connected on open launch kits."""
    from . import idea_launch
    from .mode import marketing_only

    if not STARTUP_PROBLEMS and not marketing_only():  # ADR-258: kits are parked
        idea_launch.start_sweep()


app.router.on_startup.append(_start_kit_sweep)


@app.get("/", include_in_schema=False)
def root(request: Request) -> RedirectResponse:
    """The site root opens the owner console. The query string is kept: Clerk returns
    here with ?__clerk_handshake=... and the console must receive it to finish sign-in."""
    q = request.url.query
    return RedirectResponse("/console" + (f"?{q}" if q else ""), status_code=307)


@app.middleware("http")
async def not_ready_guard(request: Request, call_next):
    """ADR-086: while a production check fails, only health answers; everything else gets
    a clear 503 naming the check and the variable names (never values)."""
    if STARTUP_PROBLEMS and request.url.path not in ("/health", "/ready", "/startup"):
        from fastapi.responses import HTMLResponse, JSONResponse

        if request.url.path.startswith("/console") or request.url.path in ("/", "/city"):
            items = "".join(f"<li><b>{p['check']}</b>: {p['detail']} (set: "
                            f"{', '.join(p['variables'])})</li>" for p in STARTUP_PROBLEMS)
            return HTMLResponse(f"<!doctype html><meta charset=utf-8><title>Jackson isn't "
                                f"ready</title><h1>Jackson isn't ready yet</h1><p>Fix these "
                                f"in Railway, Jaxon-core, Variables, then redeploy:</p>"
                                f"<ul>{items}</ul>", status_code=503)
        return JSONResponse({"error": "Jackson isn't ready: fix these variables and redeploy",
                             "problems": STARTUP_PROBLEMS}, status_code=503)
    return await call_next(request)


@app.get("/startup")
def startup() -> dict:
    """ADR-086: is the start-up config complete? Names only."""
    return {"ready": not STARTUP_PROBLEMS, "problems": STARTUP_PROBLEMS}


@app.get("/health")
def health() -> dict:
    # Honest health: we report only what this process can verify about itself.
    from .system_health import STARTED_AT, deploy_info

    return {
        "status": "not_ready" if STARTUP_PROBLEMS else "ok",
        "started_at": STARTED_AT.isoformat(), **deploy_info(),
        "service": "jackson-api",
        "version": __version__,
        "phase": "21-launch-approvals",
        "integrations": _integrations(),
        "sales_check": _sales_check(),
        "autopilot": _autopilot(),
    }


def _autopilot() -> dict:
    """ADR-223: whether the daily deal run is on and when it last checked. Times only."""
    from .simple import health as autopilot_health

    return autopilot_health()


def _sales_check() -> str:
    """ADR-155: how Whop sales reach Jackson, from settings only (no names, no values)."""
    from .whop_sync import POLL_MINUTES, mode

    return {"off": "off (Whop not connected)",
            "poll": f"every {POLL_MINUTES} min (Whop webhook secret not set)",
            "webhook": "instant (Whop webhook) plus a daily check"}[mode()]


def _integrations() -> str:
    """How many connectors have their Railway variables set. A count only: /health is public,
    so names live behind sign-in on Console -> More -> Connections (tests run there)."""
    from .connections import CONNECTORS, missing

    built = [c for c in CONNECTORS if c.needs or c.any_of]
    n = sum(1 for c in built if not missing(c))
    if not n:
        return "none (no external connectors are configured)"
    return f"{n} of {len(built)} connectors configured (see Console > Connections)"


@app.get("/contracts")
def contracts() -> dict:
    return {
        "task_states": [s.value for s in TaskState],
        "command_types": [c.value for c in CommandType],
        "autonomy_levels": {lvl.name: lvl.value for lvl in AutonomyLevel},
        "entities": [e.value for e in EntityName],
    }


@app.get("/ready")
def ready() -> dict:
    """Reports whether auth and the database are configured and reachable. No secrets."""
    s = load_settings()
    db_state = "not_configured"
    if s.database_url:
        try:
            with get_engine(s.database_url).connect() as conn:
                conn.execute(text("SELECT 1"))
            db_state = "ok"
        except Exception:
            db_state = "unreachable"
    return {
        "auth": "configured" if s.auth_configured else "not_configured",
        "database": db_state,
    }


@app.exception_handler(CommandError)
def _command_refused(request, exc: CommandError):
    """ADR-148: a refusal from deep inside a feature (Global Stop is on, a cap is reached)
    is a plain answer with its own status (423, 409, ...), never a crash (500)."""
    from fastapi.responses import JSONResponse

    return JSONResponse({"detail": {"code": exc.code, "message": exc.message}},
                        status_code=exc.status)

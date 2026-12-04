// Shapes of GET /tenants/{t}/city/state and the /city/stream events (ADR-037).

export type AgentStatus =
  | "idle" | "working" | "done" | "waiting" | "failed" | "offline" | "paused" | "killed";

export interface Endpoint { kind: string; id: string }

export interface CityEvent {
  id: number;
  ts: string;
  type: string;
  from: Endpoint | null;
  to: Endpoint | null;
  run_id: string | null;
  task_id: string | null;
  agent_id: string | null;
  payload: Record<string, unknown>;
}

export interface Floor { id: string; key: string; name: string; level: number; agents: string[] }

export interface Department {
  id: string; key: string; name: string; color: string; slot: number; staffed: boolean;
  floors: Floor[];
}

export interface CurrentTask {
  id: string; title: string; status: string; started_at: string | null; run_id: string;
  command: string | null;
}

export interface Meeting { run_id: string; topic: string; status: string; agents: string[]; last_at: string }

export interface Agent {
  id: string; name: string; role: string; key: string;
  department_id: string | null; floor_id: string | null;
  status: AgentStatus; online: boolean; model: string | null;
  last_heartbeat_at: string | null; status_changed_at: string | null;
  current_task: CurrentTask | null;
  cost_today_usd: number; daily_limit_usd?: number; done_today: number; failed_today: number;
  success_rate_7d: number | null;
}

export interface InboxApproval {
  id: string; question: string; category: string; amount_cents: number; reason: string;
  task_id: string; run_id: string; agent_id: string | null; created_at: string | null;
}

export interface Snapshot {
  generated_at: string;
  demo: boolean;
  last_event_id: number;
  jaxon: { events_per_minute: number; agents: string[] };
  departments: Department[];
  agents: Agent[];
  meetings?: Meeting[]; // ADR-118: runs two or more department agents worked on (last 15 min)
  connected?: { id: string; name: string }[]; // LIVE outside services (owner view, ADR-077)
  ai_spend?: { today_usd: number; month_usd: number; budget_usd: number | null;
                pct: number | null; guard_on: boolean }; // ADR-087
  system?: { commit: string | null; alive: boolean; worker_started_at: string | null;
             unexpected: boolean; unexpected_7d: number; not_ready: number }; // ADR-086
  // ADR-140: the ONE next thing for Steady (owner view), from the same rows as Home
  next_action?: { text: string; who: "steady" | "jackson" | "wait"; key: string;
                  track: string | null; done: number; total: number; url: string;
                  where: string | null } | null;
  hud: {
    agents_online: number; agents_total: number; tasks_in_flight: number;
    done_today: number; failed_today: number; spend_today_usd: number;
    revenue_today_usd: number | null;
    waiting_on_yes?: number; // owner view only, always on screen (ADR-073)
  };
  inbox: { approvals: InboxApproval[]; alerts: { level: string; kind: string; message?: string }[];
           letters?: CityEvent[] };
  sirens?: string[];
  client?: { business: string; read_only: boolean; label?: string; expires_at?: string | null };
  ticker: CityEvent[];
  ideas?: BoardIdea[]; // the plaza's Opportunities board (owner view only)
  factory?: { drafts: DraftAgent[]; active: number; cap: number }; // ADR-062
  ventures?: Venture[]; // ADR-066: Jackson's ventures, proposed or being built
  // ADR-159: the first provider-verified sale (owner view; null until there is one)
  first_sale?: { event_id: number; amount_cents: number; source: string; at: string | null;
                 business_id: string | null } | null;
  companies?: CompanyDistrict[]; // ADR-070: each business is a company district
}

export interface CompanyDistrict {
  id: string; name: string; line: string | null; brain: string; running: number;
  revenue_30d: number | null; waiting_on_yes: number;
  chiefs: Record<string, { ready: number; total: number }>;
}

/** One company agent's desk (ADR-078): every field filled, KPIs from real rows only. */
export interface AgentDesk {
  key: string; name: string; chief: string; chief_title: string; role: string;
  company: string; company_id: string; playbook: string[]; triggers: string[];
  escalation: string; escalates: string[]; autonomy: number; autonomy_label: string;
  effective_standing: number; status: string; gap: string; shared_service: string;
  hands: { id: string; name: string; mode: string; missing: string[] }[];
  kpis: { label: string; value: number | null; unit: string; source: string; note: string }[];
}

/** ADR-089: a company's daily page (last 24 hours, real rows; MOCK shown apart). */
export interface CompanyToday {
  name: string; date: string;
  came_in: { sales_usd: number; new_leads: number; tickets: number };
  went_out: { posts: number; posts_mock: number; emails: number; emails_mock: number;
              drafts_waiting: number; tasks_done: number };
  numbers: { revenue_30d: { value: number | null; note: string };
             members_active: { value: number | null; note: string } };
  waiting_on_yes: number; interrupts: string[];
}

export interface CompanyView {
  name: string; brain: { key: string; name: string; status: string; role: string };
  chiefs: { key: string; title: string; focus: string;
            agents: { key: string; name: string; status: string; role: string }[] }[];
}

/** ADR-084: what unblocks each Launch step and connection. */
export interface Fix { connector: string; variables: string[]; instructions: string[] }
export interface Readiness {
  summary: { live: number; mock: number; error: number; steps_ready: number;
             steps_drafts_only: number; steps_blocked: number };
  steps: { kind: string; what: string; state: string; why: string; missing: string[]; fix: Fix[] }[];
  connectors: { id: string; name: string; mode: string; missing: string[]; note: string;
                instructions: string[] }[];
}

export interface Venture {
  id: string; title: string; status: "proposed" | "active" | "paused"; line: string | null;
  steps: number; done: number; failed: number; skipped: number; waiting: number;
  ask: string | null; next: string | null;
}

export interface DraftAgent {
  id: string; name: string; role: string; version: number; line: string;
  upgrade: boolean; created_by: string; evaluated: boolean; tools: string[];
  card?: ProposalCard; // ADR-145
}

/** ADR-145: a proposed agent in plain words, from the server (nothing computed here). */
export interface ProposalCard {
  what: string; makes: string; reads: string[];
  cost: { per_run_micros: number | null; basis: "real" | "estimate" | "unknown"; words: string; test_words: string };
  risk: { level: "low" | "medium"; why: string };
  blockers: string[];
  state: "approved" | "testing" | "test_failed" | "blocked" | "ready" | "untested";
  state_words: string; source: string;
}

export interface BoardIdea {
  id: string; title: string; line: string | null; probability: number;
  monthly_profit_usd: number | null; sources: number;
  thesis?: string; evidence?: string[]; has_plan?: boolean; research_only?: boolean;
}

export interface AgentDetail extends Agent {
  trace: { command?: string; run_id?: string; type?: string; issued_at?: string | null;
           id?: string; title?: string; kind?: string; status?: string }[];
  time_on_task_s: number | null;
  log: CityEvent[]; tools: CityEvent[]; recent: CityEvent[];
  controls: { pause: boolean; resume: boolean; kill: boolean; reassign: boolean };
}

export interface JaxonView {
  commands: {
    run_id: string; command: string; type: string; status: string; at: string | null;
    routed_to: { task: string; status: string; agent: string; agent_id: string; department: string }[];
    routing_reasons: CityEvent[];
    memory: { offered: number | null; cited: unknown[] | null }[];
  }[];
}

export interface TraceView {
  command: { run_id: string; text: string; type: string; status: string; issued_at: string | null };
  routing: CityEvent[];
  tasks: { task_id: string; title: string; kind: string; status: string; agent: string;
           agent_id: string; started_at: string | null; finished_at: string | null;
           result: Record<string, unknown> | null; error: string | null }[];
  cost_usd: number;
  approvals: CityEvent[];
  events: CityEvent[];
}

export interface LineView {
  key: string; name: string; summary: string; staffed: boolean;
  businesses: { id: string; name: string; kind: string }[];
  agents: { id: string; name: string; role: string; status: string }[];
  proposed_agents: { id: string; name: string; role: string }[];
  playbook: { version: number; summary?: string; steps?: string[]; rules?: string[] };
  kpis: { name: string; value: number | null; unit: string; source: string; note: string | null }[];
  connectors: { id: string; name: string; mode: string; missing: string[]; built: boolean }[];
  missing_variables: string[];
  budget: { monthly_cents: number; spent_this_month_usd: number };
  launch: { how: string; active: number; template: Record<string, unknown> };
}

export interface CourseSummary {
  id: string; title: string; status: string; mode: string; modules: number; lessons: number;
  price: string | null; platform_passed: boolean | null; sales_passed: boolean | null;
  launch: { id: string; status: string } | null;
}

import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  Activity, AlertTriangle, ArrowDownRight, ArrowUpRight, Bell, BrainCircuit,
  ChevronDown, ChevronRight, Clock3, Command, Crosshair, ExternalLink,
  Flame, LayoutDashboard, LifeBuoy, MapPinned, Menu, Plus, Radio,
  Search, Settings2, ShieldCheck, Siren, Users, Waves, Wind, X
} from "lucide-react";
import {
  Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis
} from "recharts";
import "./styles.css";

type Incident = {
  id: number; title: string; category?: string; severity?: string; priority?: number;
  location?: string; status?: string; created_at?: string; latitude?: number | string;
  longitude?: number | string; assigned_to?: string | null;
};
type Stats = { total: number; critical: number; pending: number; resolved: number };
type Team = { id: number; team_name: string; team_type?: string; status?: string };
type DashboardPayload = {
  incidents?: Incident[];
  stats?: Partial<Stats>;
  status_counts?: Record<string, number>;
  escalations?: Incident[];
};

const navItems = [
  { label: "Overview", icon: LayoutDashboard },
  { label: "Incidents", icon: Siren },
  { label: "Operations map", icon: MapPinned },
  { label: "Response teams", icon: Users },
  { label: "AI intelligence", icon: BrainCircuit },
  { label: "Disaster simulations", icon: Waves },
  { label: "Analytics", icon: Activity }
];

const trendData = [
  { day: "Mon", reports: 18, resolved: 12 }, { day: "Tue", reports: 24, resolved: 17 },
  { day: "Wed", reports: 19, resolved: 15 }, { day: "Thu", reports: 31, resolved: 22 },
  { day: "Fri", reports: 26, resolved: 20 }, { day: "Sat", reports: 35, resolved: 27 },
  { day: "Sun", reports: 22, resolved: 18 }
];

const fmt = (value: unknown) => value === null || value === undefined ? "—" : String(value);
const severityClass = (value = "") => value.toLowerCase().replaceAll(" ", "-");

function App() {
  const [active, setActive] = useState("Overview");
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [teams, setTeams] = useState<Team[]>([]);
  const [stats, setStats] = useState<Stats>({ total: 0, critical: 0, pending: 0, resolved: 0 });
  const [connected, setConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const [dashboardResponse, teamsResponse] = await Promise.all([
          fetch("/api/dashboard-data", { credentials: "include", cache: "no-store" }),
          fetch("/api/teams", { credentials: "include", cache: "no-store" })
        ]);
        if (!dashboardResponse.ok) throw new Error(dashboardResponse.status === 401 || dashboardResponse.status === 403 ? "Sign in to view live operations." : "Backend unavailable");
        const payload = await dashboardResponse.json() as DashboardPayload;
        const teamPayload = teamsResponse.ok ? await teamsResponse.json() as Team[] : [];
        if (!alive) return;
        setIncidents(payload.incidents || []);
        setTeams(Array.isArray(teamPayload) ? teamPayload : []);
        setStats({
          total: Number(payload.stats?.total ?? payload.incidents?.length ?? 0),
          critical: Number(payload.stats?.critical ?? 0),
          pending: Number(payload.stats?.pending ?? 0),
          resolved: Number(payload.stats?.resolved ?? 0)
        });
        setConnected(true);
        setLastUpdated(new Date());
      } catch {
        if (alive) setConnected(false);
      } finally {
        if (alive) setLoading(false);
      }
    };
    load();
    const timer = window.setInterval(load, 10000);
    return () => { alive = false; window.clearInterval(timer); };
  }, []);

  const filteredIncidents = useMemo(() => incidents.filter((item) =>
    [item.title, item.category, item.location, item.severity, item.status]
      .some((field) => String(field || "").toLowerCase().includes(query.toLowerCase()))
  ), [incidents, query]);

  const activeIncidents = incidents.filter((item) => item.status !== "Resolved");
  const availableTeams = teams.filter((team) => (team.status || "").toLowerCase() === "available").length;

  const choose = (label: string) => { setActive(label); setMobileOpen(false); };

  return (
    <div className="app-shell">
      <AnimatePresence>
        {mobileOpen && <motion.button className="mobile-scrim" aria-label="Close navigation" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setMobileOpen(false)} />}
      </AnimatePresence>
      <aside className={`sidebar ${mobileOpen ? "sidebar-open" : ""}`}>
        <a className="brand" href="#" onClick={(event) => { event.preventDefault(); choose("Overview"); }}>
          <span className="brand-symbol"><Crosshair size={21} strokeWidth={2.2} /></span>
          <span className="brand-name">RESCUE<span>IQ</span><small>EMERGENCY INTELLIGENCE</small></span>
        </a>
        <div className="workspace-switch">
          <div className="workspace-avatar">HQ</div>
          <div><b>Command HQ</b><small>Hyderabad · Sindh</small></div>
          <ChevronDown size={15} />
        </div>
        <div className="nav-caption">WORKSPACE</div>
        <nav className="primary-nav">
          {navItems.map(({ label, icon: Icon }) => (
            <button key={label} className={`nav-item ${active === label ? "active" : ""}`} onClick={() => choose(label)}>
              <Icon size={17} /><span>{label}</span>{label === "Incidents" && stats.critical > 0 && <em>{stats.critical}</em>}
            </button>
          ))}
        </nav>
        <div className="nav-caption nav-caption-lower">SYSTEM</div>
        <nav className="primary-nav">
          <a className="nav-item" href="/butterfly-effect"><Wind size={17} /><span>Butterfly Effect</span><ExternalLink size={13} className="nav-external" /></a>
          <a className="nav-item" href="/drone-rescue"><LifeBuoy size={17} /><span>Drone Rescue</span><ExternalLink size={13} className="nav-external" /></a>
          <button className="nav-item" onClick={() => choose("Settings")}><Settings2 size={17} /><span>Settings</span></button>
        </nav>
        <div className="sidebar-bottom">
          <div className="safety-card"><div className="safety-icon"><ShieldCheck size={17} /></div><div><b>Human oversight active</b><small>AI suggestions require verification.</small></div></div>
          <a className="profile-row" href="/logout"><div className="profile-avatar">RQ</div><div><b>RescueIQ Operator</b><small>Sign out / switch account</small></div><ChevronRight size={15} /></a>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button className="icon-button mobile-menu" aria-label="Open menu" onClick={() => setMobileOpen(true)}><Menu size={19} /></button>
            <div className="breadcrumb">Workspace <ChevronRight size={13} /> <b>{active}</b></div>
          </div>
          <div className="topbar-actions">
            <div className="system-status"><i className={connected ? "status-dot online" : "status-dot"} />{connected ? "Backend connected" : "Backend not connected"}</div>
            <button className="icon-button" aria-label="Notifications"><Bell size={17} /><i className="notification-dot" /></button>
            <div className="top-avatar">RQ</div>
          </div>
        </header>

        <div className="content-wrap">
          <div className="page-heading">
            <div>
              <div className="eyebrow"><span className="eyebrow-line" /> LIVE RESPONSE ENVIRONMENT <span className="eyebrow-date">/ {new Intl.DateTimeFormat("en", { weekday: "long", month: "short", day: "numeric" }).format(new Date())}</span></div>
              <h1>{active === "Overview" ? <>Situational <span>awareness.</span></> : active + "."}</h1>
              <p>{active === "Overview" ? "A clear, real-time picture of incidents, resources and response readiness." : "Operational intelligence and response coordination in one workspace."}</p>
            </div>
            <div className="heading-actions">
              <span className="updated-label"><i className={connected ? "status-dot online" : "status-dot"} />{lastUpdated ? "Updated " + lastUpdated.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "Awaiting live data"}</span>
              <a className="button-primary" href="/report"><Plus size={16} /> New incident</a>
            </div>
          </div>

          {!connected && !loading && <motion.div className="connection-banner" initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }}>
            <AlertTriangle size={17} /><div><b>Live backend connection unavailable</b><span>Sign in to your Flask RescueIQ instance and open this frontend through the configured development proxy. No demo figures are being presented as live data.</span></div><a href="/login">Sign in <ExternalLink size={13} /></a>
          </motion.div>}

          {active === "Overview" ? (
            <>
              <section className="metric-grid">
                <MetricCard label="Total incidents" value={connected ? fmt(stats.total) : "—"} note="All submitted reports" icon={<Siren size={18} />} tone="cyan" trend="Live database" />
                <MetricCard label="Critical cases" value={connected ? fmt(stats.critical) : "—"} note="Priority review required" icon={<AlertTriangle size={18} />} tone="red" trend="Immediate attention" />
                <MetricCard label="Pending review" value={connected ? fmt(stats.pending) : "—"} note="Awaiting action" icon={<Clock3 size={18} />} tone="amber" trend="Needs coordination" />
                <MetricCard label="Resolved" value={connected ? fmt(stats.resolved) : "—"} note="Marked complete" icon={<ShieldCheck size={18} />} tone="green" trend="Verified outcomes" />
              </section>

              <section className="primary-grid">
                <div className="surface map-surface">
                  <div className="surface-heading"><div><div className="section-kicker">GEOSPATIAL INTELLIGENCE</div><h2>Incident landscape</h2><p>Live incident coordinates from the RescueIQ database</p></div><span className="live-tag"><i className="status-dot online" /> LIVE FEED</span></div>
                  <div className="map-visual">
                    <div className="map-grid-lines" />
                    <div className="map-contour contour-one" /><div className="map-contour contour-two" /><div className="map-contour contour-three" />
                    <div className="map-road road-one" /><div className="map-road road-two" /><div className="map-road road-three" />
                    <div className="map-water" />
                    {incidents.filter((i) => i.latitude && i.longitude).slice(0, 16).map((incident, index) => {
                      const lat = Number(incident.latitude), lng = Number(incident.longitude);
                      const x = Math.min(91, Math.max(9, 50 + (lng - 68.358) * 55));
                      const y = Math.min(88, Math.max(12, 50 - (lat - 25.396) * 55));
                      return <div key={incident.id} className={`map-marker ${severityClass(incident.severity)}`} style={{ left: x + "%", top: y + "%", animationDelay: index * 90 + "ms" }} title={incident.title}><span /></div>;
                    })}
                    <div className="map-label city-label">HYDERABAD <span>●</span></div>
                    <div className="map-scale"><span>25.39° N</span><span>68.36° E</span></div>
                    <div className="map-legend"><span><i className="legend-critical" /> Critical</span><span><i className="legend-high" /> High</span><span><i className="legend-normal" /> Other</span></div>
                    {!incidents.some((i) => i.latitude && i.longitude) && <div className="map-empty"><MapPinned size={24} /><b>Awaiting geolocated incidents</b><span>Verified GPS reports will appear here.</span></div>}
                  </div>
                  <div className="map-footer"><span><Radio size={14} /> Coordinate stream</span><span>{incidents.filter((i) => i.latitude && i.longitude).length} mapped records</span><a href="/report">Submit a report <ChevronRight size={13} /></a></div>
                </div>
                <div className="surface readiness-surface">
                  <div className="surface-heading"><div><div className="section-kicker">RESOURCE STATUS</div><h2>Response readiness</h2><p>Current registered team availability</p></div><Users size={18} className="muted-icon" /></div>
                  <div className="readiness-total"><strong>{connected ? teams.length : "—"}</strong><span>registered teams</span></div>
                  <div className="readiness-bar"><span style={{ width: teams.length ? (availableTeams / teams.length * 100) + "%" : "0%" }} /></div>
                  <div className="readiness-legend"><span><i className="legend-normal" /> Available <b>{connected ? availableTeams : "—"}</b></span><span><i className="legend-high" /> Busy <b>{connected ? teams.filter((t) => (t.status || "").toLowerCase() === "busy").length : "—"}</b></span></div>
                  <div className="readiness-divider" />
                  <div className="team-preview-title"><b>Registered units</b><span>{teams.length} total</span></div>
                  <div className="team-preview-list">
                    {teams.slice(0, 4).map((team) => <div className="team-preview" key={team.id}><span className="team-icon"><LifeBuoy size={15} /></span><span><b>{team.team_name}</b><small>{team.team_type || "Response unit"}</small></span><em className={(team.status || "").toLowerCase()}>{team.status || "Unknown"}</em></div>)}
                    {connected && teams.length === 0 && <div className="subtle-empty">No response teams are registered yet.</div>}
                    {!connected && <div className="subtle-empty">Connect to the backend to load teams.</div>}
                  </div>
                </div>
              </section>

              <section className="secondary-grid">
                <div className="surface trend-surface">
                  <div className="surface-heading"><div><div className="section-kicker">RESPONSE ACTIVITY</div><h2>Weekly incident trend</h2><p>Illustrative interface preview · not live historical data</p></div><span className="chart-period">7 DAYS <ChevronDown size={13} /></span></div>
                  <div className="chart-area"><ResponsiveContainer width="100%" height="100%"><AreaChart data={trendData} margin={{ top: 8, right: 8, left: -22, bottom: 0 }}><defs><linearGradient id="reportFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#45d8ee" stopOpacity={0.24} /><stop offset="95%" stopColor="#45d8ee" stopOpacity={0} /></linearGradient><linearGradient id="resolvedFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#7a8cff" stopOpacity={0.16} /><stop offset="95%" stopColor="#7a8cff" stopOpacity={0} /></linearGradient></defs><CartesianGrid stroke="#ffffff0b" vertical={false} /><XAxis dataKey="day" tick={{ fill: "#78869b", fontSize: 11 }} axisLine={false} tickLine={false} /><YAxis tick={{ fill: "#78869b", fontSize: 10 }} axisLine={false} tickLine={false} /><Tooltip contentStyle={{ background: "#111c2b", border: "1px solid #29394c", borderRadius: 10, color: "#e8f0fa" }} /><Area type="monotone" dataKey="reports" stroke="#45d8ee" strokeWidth={2.5} fill="url(#reportFill)" /><Area type="monotone" dataKey="resolved" stroke="#8495ff" strokeWidth={2} fill="url(#resolvedFill)" /></AreaChart></ResponsiveContainer></div>
                  <div className="chart-legend"><span><i className="chart-dot cyan" /> Reports received</span><span><i className="chart-dot violet" /> Cases resolved</span><span className="chart-disclaimer">Sample visualization</span></div>
                </div>
                <div className="surface priority-surface">
                  <div className="surface-heading"><div><div className="section-kicker">ATTENTION REQUIRED</div><h2>Priority queue</h2><p>Highest priority active incidents</p></div><span className="queue-count">{activeIncidents.length}</span></div>
                  <div className="priority-list">
                    {activeIncidents.slice(0, 4).map((incident) => <a href={`/incident/${incident.id}`} className="priority-item" key={incident.id}><span className={`priority-indicator ${severityClass(incident.severity)}`} /><span className="priority-copy"><b>{incident.title || "Untitled incident"}</b><small>{incident.category || "Uncategorized"} · {incident.location || "Location unavailable"}</small></span><span className={`severity-pill ${severityClass(incident.severity)}`}>{incident.severity || "Unknown"}</span></a>)}
                    {connected && activeIncidents.length === 0 && <div className="subtle-empty">No active incidents. The queue is clear.</div>}
                    {!connected && <div className="subtle-empty">Live priority queue appears when connected.</div>}
                  </div>
                  <a className="surface-link" href="/dashboard">Open incident register <ChevronRight size={14} /></a>
                </div>
              </section>

              <section className="surface incident-surface">
                <div className="surface-heading table-heading"><div><div className="section-kicker">LIVE INCIDENT REGISTER</div><h2>Recent incidents</h2><p>Latest records from the operational database</p></div><div className="table-tools"><label className="search-box"><Search size={15} /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search incidents..." /></label><a className="button-quiet" href="/dashboard">Full register <ChevronRight size={14} /></a></div></div>
                <div className="table-scroll"><table><thead><tr><th>INCIDENT</th><th>CATEGORY</th><th>SEVERITY</th><th>STATUS</th><th>ASSIGNED UNIT</th><th>REPORTED</th></tr></thead><tbody>
                  {filteredIncidents.slice(0, 6).map((incident) => <tr key={incident.id}><td><a className="incident-title" href={`/incident/${incident.id}`}>{incident.title || "Untitled incident"}<small>RQ-{String(incident.id).padStart(4, "0")} · {incident.location || "Location unavailable"}</small></a></td><td>{incident.category || "—"}</td><td><span className={`severity-pill ${severityClass(incident.severity)}`}>{incident.severity || "Unknown"}</span></td><td><span className="status-text">{incident.status || "Unknown"}</span></td><td>{incident.assigned_to || <span className="unassigned">Unassigned</span>}</td><td>{incident.created_at || "—"}</td></tr>)}
                  {connected && filteredIncidents.length === 0 && <tr><td colSpan={6} className="empty-cell">No matching incident records.</td></tr>}
                  {!connected && <tr><td colSpan={6} className="empty-cell">Sign in and connect to load operational records.</td></tr>}
                </tbody></table></div>
                <div className="table-bottom"><span>Auto-refreshing every 10 seconds · {incidents.length} records loaded</span><span className="privacy-note"><ShieldCheck size={13} /> Operational data stays in your RescueIQ backend</span></div>
              </section>
            </>
          ) : (
            <ModuleWorkspace active={active} incidents={incidents} teams={teams} connected={connected} query={query} setQuery={setQuery} />
          )}
          <footer className="app-footer"><span>RESCUEIQ <i>·</i> EMERGENCY INTELLIGENCE</span><span><ShieldCheck size={13} /> AI-assisted decisions require human verification</span></footer>
        </div>
      </main>
    </div>
  );
}


function ModuleWorkspace({ active, incidents, teams, connected, query, setQuery }: {
  active: string; incidents: Incident[]; teams: Team[]; connected: boolean;
  query: string; setQuery: (value: string) => void;
}) {
  const live = connected ? "Live backend data" : "Backend connection required";
  const activeIncidents = incidents.filter((item) => item.status !== "Resolved");
  const filtered = incidents.filter((item) =>
    [item.title, item.category, item.location, item.severity, item.status]
      .some((field) => String(field || "").toLowerCase().includes(query.toLowerCase()))
  );
  const mapped = incidents.filter((item) => Number.isFinite(Number(item.latitude)) && Number.isFinite(Number(item.longitude)) && item.latitude !== null && item.longitude !== null);
  const available = teams.filter((team) => (team.status || "").toLowerCase() === "available").length;
  const title = active === "Operations map" ? "Emergency operations map" : active;
  const heading = (eyebrow: string, subtitle: string) => <div className="surface-heading"><div><div className="section-kicker">{eyebrow}</div><h2>{title}</h2><p>{subtitle}</p></div><span className="live-tag"><i className={connected ? "status-dot online" : "status-dot"} /> {live}</span></div>;
  const incidentTable = (items: Incident[]) => <div className="table-scroll"><table><thead><tr><th>INCIDENT</th><th>CATEGORY</th><th>SEVERITY</th><th>STATUS</th><th>LOCATION</th><th>DETAILS</th></tr></thead><tbody>
    {items.map((item) => <tr key={item.id}><td><b>{item.title || "Untitled incident"}</b><small className="table-subline">RQ-{String(item.id).padStart(4,"0")}</small></td><td>{item.category || "—"}</td><td><span className={`severity-pill ${severityClass(item.severity)}`}>{item.severity || "Unknown"}</span></td><td>{item.status || "Unknown"}</td><td>{item.location || "—"}</td><td><a className="surface-link" href={`/incident/${item.id}`}>Open record <ChevronRight size={13}/></a></td></tr>)}
    {!items.length && <tr><td colSpan={6} className="empty-cell">{connected ? "No records match this view." : "Sign in through your Flask server to load real records."}</td></tr>}
  </tbody></table></div>;
  return <motion.div className="module-stack" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} key={active}>
    {active === "Incidents" && <>
      <section className="surface module-surface">{heading("INCIDENT COMMAND","Search and review operational incident records.")}<div className="module-toolbar"><label className="search-box"><Search size={15}/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search title, category, location, status…"/></label><a className="button-primary" href="/report"><Plus size={15}/> Report incident</a></div>{incidentTable(filtered)}</section>
      <div className="module-stat-grid"><MetricCard label="All incidents" value={String(incidents.length)} note="Loaded from database" icon={<Siren size={18}/>} tone="cyan" trend="Current records"/><MetricCard label="Active" value={String(activeIncidents.length)} note="Not yet resolved" icon={<AlertTriangle size={18}/>} tone="amber" trend="Needs monitoring"/><MetricCard label="Resolved" value={String(incidents.filter(i=>i.status==="Resolved").length)} note="Closed records" icon={<ShieldCheck size={18}/>} tone="green" trend="Verified status"/></div>
    </>}
    {active === "Operations map" && <>
      <section className="surface module-surface">{heading("GEOSPATIAL OPERATIONS", "Only saved incident coordinates are plotted; no locations are fabricated.")}<div className="map-visual module-map"><div className="map-grid-lines"/><div className="map-contour contour-one"/><div className="map-contour contour-two"/><div className="map-contour contour-three"/><div className="map-road road-one"/><div className="map-road road-two"/><div className="map-road road-three"/><div className="map-water"/>
        {mapped.map((item,index)=>{const lat=Number(item.latitude),lng=Number(item.longitude);const x=Math.min(91,Math.max(9,50+(lng-68.358)*55));const y=Math.min(88,Math.max(12,50-(lat-25.396)*55));return <a key={item.id} href={`/incident/${item.id}`} className={`map-marker ${severityClass(item.severity)}`} style={{left:x+"%",top:y+"%",animationDelay:index*80+"ms"}} title={item.title}><span/></a>;})}
        <div className="map-label city-label">HYDERABAD <span>●</span></div><div className="map-scale"><span>25.39° N</span><span>68.36° E</span></div><div className="map-legend"><span><i className="legend-critical"/> Critical</span><span><i className="legend-high"/> High</span><span><i className="legend-normal"/> Other</span></div>
        {!mapped.length && <div className="map-empty"><MapPinned size={24}/><b>No geolocated incidents</b><span>Coordinates will appear when incident reports include valid GPS data.</span></div>}
      </div><div className="map-footer"><span><Radio size={14}/> Saved GPS coordinates</span><span>{mapped.length} mapped incidents</span><a href="/report">Create report <ChevronRight size={13}/></a></div></section>
      <section className="surface module-surface">{heading("MAPPED RECORDS","Select an incident to inspect its record.")}{incidentTable(mapped)}</section>
    </>}
    {active === "Response teams" && <section className="surface module-surface">{heading("RESOURCE COORDINATION","Registered response units and their current database status.")}<div className="module-stat-grid"><MetricCard label="Registered teams" value={String(teams.length)} note="Total units" icon={<Users size={18}/>} tone="cyan" trend="Database count"/><MetricCard label="Available" value={String(available)} note="Ready status" icon={<ShieldCheck size={18}/>} tone="green" trend="Current status"/><MetricCard label="Busy / other" value={String(teams.length-available)} note="Not marked available" icon={<Clock3 size={18}/>} tone="amber" trend="Current status"/></div><div className="team-directory">{teams.map(team=><article className="team-directory-card" key={team.id}><span className="team-icon"><LifeBuoy size={18}/></span><div><b>{team.team_name}</b><small>{team.team_type || "Response unit"} · Unit #{team.id}</small></div><em className={(team.status||"unknown").toLowerCase()}>{team.status || "Unknown"}</em></article>)}{!teams.length&&<div className="subtle-empty">{connected?"No response teams registered.":"Connect to the backend to load response teams."}</div>}</div></section>}
    {active === "AI intelligence" && <section className="surface module-surface">{heading("AI-ASSISTED DECISION SUPPORT","Gemini and deterministic analysis remain part of the existing Flask backend.")}<div className="ai-notice"><BrainCircuit size={22}/><div><b>Human verification is mandatory</b><p>AI output is decision support only. It must not replace emergency professionals or dispatch decisions.</p></div></div><div className="module-stat-grid"><MetricCard label="Critical active cases" value={String(activeIncidents.filter(i=>i.severity==="Critical").length)} note="From saved incident severity" icon={<AlertTriangle size={18}/>} tone="red" trend="Database-derived"/><MetricCard label="Unassigned active" value={String(activeIncidents.filter(i=>!i.assigned_to).length)} note="No assigned unit recorded" icon={<Users size={18}/>} tone="amber" trend="Review queue"/><MetricCard label="Escalation review" value={String(activeIncidents.filter(i=>i.severity==="Critical"&&!i.assigned_to).length)} note="Critical and unassigned" icon={<Activity size={18}/>} tone="cyan" trend="Rule-based count"/></div><div className="module-actions"><a className="button-primary" href="/dashboard">Open existing AI-assisted dashboard <ExternalLink size={14}/></a><a className="button-quiet" href="/report">Submit incident for analysis</a></div><p className="module-footnote">No new model predictions are invented on this screen. Gemini analysis and existing classification logic continue to run through the configured Flask reporting workflow.</p></section>}
    {active === "Disaster simulations" && <section className="surface module-surface">{heading("SCENARIO LAB","Existing simulation tools are preserved and run by the Flask application.")}<div className="simulation-links"><a className="simulation-card" href="/butterfly-effect"><Wind size={24}/><b>Butterfly Effect Engine</b><p>Explore simulated cascading disaster impacts, resource estimates and prevention recommendations.</p><span>Open simulation <ChevronRight size={14}/></span></a><a className="simulation-card" href="/drone-rescue"><LifeBuoy size={24}/><b>Drone Rescue Lab</b><p>Run virtual search missions, inspect simulated telemetry and review mission history.</p><span>Open simulation <ChevronRight size={14}/></span></a></div><p className="module-footnote">These are academic simulations. Their outputs are not live sensor readings or real emergency dispatch.</p></section>}
    {active === "Analytics" && <><section className="surface module-surface">{heading("OPERATIONAL ANALYTICS","Live counts derived from the incident records currently returned by Flask.")}<div className="module-stat-grid"><MetricCard label="Total reports" value={String(incidents.length)} note="Records loaded" icon={<Siren size={18}/>} tone="cyan" trend="Live count"/><MetricCard label="Critical" value={String(incidents.filter(i=>i.severity==="Critical").length)} note="Critical severity" icon={<AlertTriangle size={18}/>} tone="red" trend="Live count"/><MetricCard label="Resolved" value={String(incidents.filter(i=>i.status==="Resolved").length)} note="Resolved status" icon={<ShieldCheck size={18}/>} tone="green" trend="Live count"/></div><div className="analytics-bars">{["Pending","Assigned","In Progress","Resolved"].map(status=>{const count=incidents.filter(i=>i.status===status).length;const width=incidents.length?count/incidents.length*100:0;return <div className="analytics-row" key={status}><span>{status}</span><div className="analytics-track"><i style={{width:width+"%"}}/></div><b>{count}</b></div>})}</div></section><section className="surface module-surface">{heading("CATEGORY BREAKDOWN","Counts by category from loaded records.")}<div className="category-grid">{Array.from(new Set(incidents.map(i=>i.category||"Uncategorized"))).map(category=><div className="category-chip" key={category}><span>{category}</span><b>{incidents.filter(i=>(i.category||"Uncategorized")===category).length}</b></div>)}{!incidents.length&&<div className="subtle-empty">No incident records available for analysis.</div>}</div></section></>}
    {active === "Settings" && <section className="surface module-surface">{heading("ACCOUNT & SYSTEM","Account actions and application information.")}<div className="settings-list"><div><b>Backend connection</b><span>{connected?"Connected to Flask API":"Not connected"}</span></div><div><b>Data source</b><span>RescueIQ SQLite database via authenticated Flask API</span></div><div><b>Refresh interval</b><span>10 seconds while this command center is open</span></div><div><b>AI safety</b><span>Human review required for all AI-assisted decisions</span></div></div><div className="module-actions"><a className="button-primary" href="/logout">Sign out <ExternalLink size={14}/></a><a className="button-quiet" href="/dashboard">Legacy dashboard</a></div></section>}
    <div className="module-bottom-actions"><button className="button-quiet" onClick={()=>{setQuery("");}}>Clear search / filters</button><button className="button-quiet" onClick={()=>window.location.reload()}>Refresh workspace <Activity size={14}/></button></div>
  </motion.div>;
}

function MetricCard({ label, value, note, icon, tone, trend }: { label: string; value: string; note: string; icon: ReactNode; tone: string; trend: string }) {
  return <motion.article className="metric-card" whileHover={{ y: -3, transition: { duration: 0.18 } }}><div className="metric-top"><span>{label}</span><i className={`metric-icon ${tone}`}>{icon}</i></div><div className="metric-value">{value}</div><div className="metric-bottom"><span>{note}</span><em>{trend}</em></div></motion.article>;
}

export default App;

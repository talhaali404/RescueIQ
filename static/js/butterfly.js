const rescueIqCsrfToken = document.querySelector('meta[name="csrf-token"]')?.content || "";

async function analyzeScenario() {
    const scenario = document.getElementById("scenario").value;
    const button = document.getElementById("analyzeBtn");
    const message = document.getElementById("message");
    const results = document.getElementById("results");

    if (!scenario) {
        message.textContent = "Please select a disaster scenario.";
        return;
    }

    button.disabled = true;
    button.textContent = "Analyzing...";
    message.textContent = "";
    results.style.display = "none";

    try {
        const response = await fetch("/api/butterfly/analyze", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": rescueIqCsrfToken
            },
            body: JSON.stringify({ scenario })
        });

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.message || "Analysis failed.");
        }
        if (!Array.isArray(data.events) || data.events.length === 0) {
            throw new Error("The simulation returned no impact stages. Please try the scenario again.");
        }

        document.getElementById("resultTitle").textContent =
            scenario + " - Disaster Impact Chain";

        const eventChain = document.getElementById("eventChain");
        eventChain.innerHTML = "";

        // Interactive impact chain
        data.events.forEach((event, index) => {
            const card = document.createElement("div");
            card.className = "event-card interactive-event";
            card.tabIndex = 0;

            card.innerHTML = `
                <span class="event-number">Step ${index + 1}</span>
                <h3></h3>
                <p><strong>Risk:</strong> <span class="risk"></span></p>
                <p><strong>Impact:</strong> <span class="impact"></span></p>
                <p><strong>Recommended Action:</strong> <span class="action"></span></p>
                <small>Click to view detailed analysis ↓</small>
            `;

            card.querySelector("h3").textContent = event.event;
            card.querySelector(".risk").textContent = event.risk;
            card.querySelector(".impact").textContent = event.impact;
            card.querySelector(".action").textContent = event.action;

            card.addEventListener("click", () => {
                showEventDetails(event, index);
            });

            card.addEventListener("keydown", (e) => {
                if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    showEventDetails(event, index);
                }
            });

            eventChain.appendChild(card);
        });

        // Create detail panel dynamically
        let detailPanel = document.getElementById("eventDetails");

        if (!detailPanel) {
            detailPanel = document.createElement("div");
            detailPanel.id = "eventDetails";
            eventChain.after(detailPanel);
        }

        detailPanel.innerHTML = "";

        // Add scenario comparison
        showScenarioComparison(data.events);
        calculateImpactScore(data.events);
        renderPropagationMap(data.events);
        calculateResourceImpact(data.events);
        renderEarlyWarnings(data.events);
        renderPreventionRecommendations(data.events);
        renderDependencyGraph(data.events);
        runButterflyIntelligence();
        window.currentButterflyReport = { scenario, events: data.events, score: calculateScoreValue(data.events) };
        results.style.display = "block";
        message.textContent = data.message;

        loadHistory();
        loadAnalytics();

    } catch (error) {
        message.textContent = error.message;
    } finally {
        button.disabled = false;
        button.textContent = "Simulate Scenario Impact";
    }
}


// Detailed information when an event is clicked

function showEventDetails(event, index) {
    const panel = document.getElementById("eventDetails");

    panel.innerHTML = `
        <div class="butterfly-panel">
            <h2>Stage ${index + 1}: ${escapeHTML(event.event)}</h2>

            <p><strong>Risk Level:</strong>
                ${escapeHTML(event.risk)}
            </p>

            <p><strong>Impact Explanation:</strong></p>
            <p>${escapeHTML(event.impact)}</p>

            <p><strong>Possible Consequence:</strong></p>
            <p>${escapeHTML(
                event.consequence ||
                "This situation may increase pressure on emergency services."
            )}</p>

            <p><strong>Prevention Strategy:</strong></p>
            <p>${escapeHTML(
                event.prevention ||
                "Prepare emergency plans and monitor affected areas."
            )}</p>

            <p><strong>Recommended Response:</strong></p>
            <p>${escapeHTML(event.action)}</p>
        </div>
    `;

    panel.scrollIntoView({
        behavior: "smooth",
        block: "nearest"
    });
}



// Best, Moderate and Worst case comparison
function showScenarioComparison(events) {
    let comparison = document.getElementById("scenarioComparison");

    if (!comparison) {
        comparison = document.createElement("div");
        comparison.id = "scenarioComparison";
        comparison.className = "butterfly-panel";
        document.getElementById("results").appendChild(comparison);
    }
    
    const total = events.length;

    const cases = [
        {
            name: "Best Case",
            risk: "Reduced Impact",
            description:
                "Emergency teams respond early, alternative routes are available, and preventive actions reduce the cascading effects.",
            action:
                "Activate early warnings, deploy resources quickly, and coordinate emergency teams."
        },
        {
            name: "Moderate Case",
            risk: "Partial Impact",
            description:
                "Some secondary effects occur. Emergency services respond, but delays and resource pressure may continue.",
            action:
                "Monitor affected areas, redistribute resources, and maintain emergency communication."
        },
        {
            name: "Worst Case",
            risk: "Severe Impact",
            description:
                "Response is delayed, multiple secondary effects develop, and emergency services face greater pressure.",
            action:
                "Prioritize life-threatening emergencies, request additional support, and activate emergency plans."
        }
    ];

    comparison.innerHTML = `
        <h2>Scenario Comparison</h2>
        <p>
            These are hypothetical response scenarios, not measured predictions.
            Each scenario considers the same ${total} simulated impact stages.
        </p>
        <div class="case-grid">
            ${cases.map((item, index) => `
                <div class="case-card case-${index + 1}">
                    <h3>${item.name}</h3>
                    <p><strong>Expected Outcome:</strong></p>
                    <p>${item.description}</p>
                    <p><strong>Risk Outlook:</strong> ${item.risk}</p>
                    <p><strong>Recommended Response:</strong></p>
                    <p>${item.action}</p>
                </div>
            `).join("")}
        </div>
    `;
}

function calculateImpactScore(events) {
    const riskScores = {
        "Low": 20,
        "Medium": 40,
        "High": 70,
        "Critical": 100
    };

    const totalScore = events.reduce((total, event) => {
        return total + (riskScores[event.risk] || 20);
    }, 0);

    const score = Math.round(totalScore / events.length);

    let level = "Low Risk";

    if (score >= 80) {
        level = "Critical Impact";
    } else if (score >= 60) {
        level = "High Impact";
    } else if (score >= 35) {
        level = "Moderate Impact";
    }

    document.getElementById("scoreValue").textContent =
        score + "/100";

    document.getElementById("scoreLevel").textContent = level;
}

// Risk Propagation Map
function renderPropagationMap(events) {
    const map = document.getElementById("propagationMap");

    map.innerHTML = "";

    events.forEach((event, index) => {
        const node = document.createElement("div");
        const riskClass = {
    "Critical": "risk-critical",
    "High": "risk-high",
    "Medium": "risk-medium",
    "Low": "risk-low"
};

node.className = "propagation-node " +
    (riskClass[event.risk] || "risk-medium");

        node.innerHTML = `
            <div class="propagation-card">
                <h3>${escapeHTML(event.event)}</h3>
                <span class="propagation-risk">
                    ${escapeHTML(event.risk)} Risk
                </span>
                <p>${escapeHTML(event.impact)}</p>
            </div>
        `;

        map.appendChild(node);

        if (index < events.length - 1) {
            const arrow = document.createElement("div");
            arrow.className = "propagation-arrow";
            arrow.textContent = "↓";
            map.appendChild(arrow);
        }
    });
}
// Resource Impact Analysis
function calculateResourceImpact(events) {

    const riskScores = {
        "Low": 20,
        "Medium": 40,
        "High": 70,
        "Critical": 100
    };

    const total = events.reduce((sum, event) => {
        return sum + (riskScores[event.risk] || 20);
    }, 0);

    const average = Math.round(total / events.length);

    function getDemand(score) {
        if (score >= 70) return "High Demand";
        if (score >= 40) return "Medium Demand";
        return "Low Demand";
    }

    const scenario = document.getElementById("scenario").value;

    const resources = [
        {
            name: "🚑 Ambulances",
            demand: getDemand(average),
            reason: "Estimated medical emergency demand."
        },
        {
            name: "🏥 Hospitals",
            demand: getDemand(average),
            reason: "Estimated hospital capacity pressure."
        },
        {
            name: "🚒 Fire Brigade",
            demand: getDemand(
                ["Fire", "Building Collapse"].includes(scenario)
                    ? Math.max(average, 70)
                    : average
            ),
            reason: "Estimated fire and rescue service demand."
        },
        {
            name: "👨‍🚒 Rescue Teams",
            demand: getDemand(
                ["Flood", "Earthquake", "Cyclone",
                 "Building Collapse"].includes(scenario)
                    ? Math.max(average, 70)
                    : average
            ),
            reason: "Estimated rescue team workload."
        }
    ];

    const container = document.getElementById("resourceImpact");

    container.innerHTML = resources.map(resource => `
        <div class="resource-card">
            <h3>${resource.name}</h3>
            <span class="resource-demand">
                ${resource.demand}
            </span>
            <p>${resource.reason}</p>
        </div>
    `).join("");
}

// Prevent HTML injection in event text
function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[char]);
}



let cachedHistory = [];

async function loadHistory() {
    const history = document.getElementById("history");
    const count = document.getElementById("historyCount");

    try {
        const response = await fetch("/api/butterfly/history");

        if (!response.ok) {
            throw new Error("Could not load history.");
        }

        const records = await response.json();

        cachedHistory = records.slice(0, 5);

        count.textContent = cachedHistory.length + " RECORDS";

        displayHistory(cachedHistory);

    } catch (error) {
        history.innerHTML = `
            <tr>
                <td colspan="5">${escapeHTML(error.message)}</td>
            </tr>
        `;
    }
}

function displayHistory(records) {
    const history = document.getElementById("history");

    history.innerHTML = "";

    if (records.length === 0) {
        history.innerHTML = `
            <tr>
                <td colspan="5">No previous simulations found.</td>
            </tr>
        `;
        return;
    }

    records.forEach(record => {
        let events = record.events || [];

        if (typeof events === "string") {
            try {
                events = JSON.parse(events);
            } catch {
                events = [];
            }
        }

        const scores = {
            Low: 20,
            Medium: 40,
            High: 70,
            Critical: 100
        };

        const total = events.reduce((sum, event) => {
            return sum + (scores[event.risk] || 20);
        }, 0);

        const score = events.length
            ? Math.round(total / events.length)
            : "N/A";

        const row = document.createElement("tr");

        row.innerHTML = `
            <td>#${escapeHTML(record.id ?? "-")}</td>
            <td>${escapeHTML(record.scenario)}</td>
            <td>${score === "N/A" ? score : score + "/100"}</td>
            <td>${escapeHTML(record.created_at)}</td>
            <td><button type="button" class="history-detail-btn" onclick="viewSimulation(${Number(record.id)})">View</button></td>
        `;

        history.appendChild(row);
    });
}

function filterHistory() {
    const search = document.getElementById("historySearch")
        .value.toLowerCase();

    const filtered = cachedHistory.filter(record =>
        String(record.scenario).toLowerCase().includes(search)
    );

    displayHistory(filtered);
}



document.addEventListener("DOMContentLoaded", loadHistory);


function calculateScoreValue(events) { const scores={Low:20,Medium:40,High:70,Critical:100}; return events.length ? Math.round(events.reduce((s,e)=>s+(scores[e.risk]||20),0)/events.length) : 0; }
function renderEarlyWarnings(events) {
 const el=document.getElementById("earlyWarnings"), list=events.filter(e=>["High","Critical"].includes(e.risk));
 el.innerHTML=list.length?list.map(e=>`<div class="feature-card warning-card"><strong>${escapeHTML(e.risk)} Alert · Stage ${events.indexOf(e)+1}</strong><h3>${escapeHTML(e.event)}</h3><p>${escapeHTML(e.consequence||e.impact)}</p><small>Suggested action: ${escapeHTML(e.action)}</small></div>`).join(""):'<p>No high-risk stages.</p>';
}
function renderPreventionRecommendations(events) { document.getElementById("preventionList").innerHTML=events.map((e,i)=>`<div class="feature-card"><strong>Prevention ${i+1}</strong><h3>${escapeHTML(e.event)}</h3><p>${escapeHTML(e.prevention||"Prepare an emergency plan.")}</p></div>`).join(""); }
function renderDependencyGraph(events) { document.getElementById("dependencyGraph").innerHTML=events.map((e,i)=>`<div class="dependency-item"><span class="dependency-index">${i+1}</span><div><strong>${escapeHTML(e.event)}</strong><small>${escapeHTML(e.risk)} risk · ${escapeHTML(e.impact)}</small></div></div>${i<events.length-1?'<div class="dependency-link">↓ may lead to ↓</div>':''}`).join(""); }
async function compareScenarios() {
 const a=document.getElementById("compareA").value,b=document.getElementById("compareB").value,out=document.getElementById("comparisonResults");
 if(!a||!b||a===b){out.textContent="Select two different disasters.";return;}
 try {const r=await fetch("/api/butterfly/compare",{method:"POST",headers:{"Content-Type":"application/json","X-CSRFToken":rescueIqCsrfToken},body:JSON.stringify({scenario_a:a,scenario_b:b})});const d=await r.json();if(!r.ok||!d.success)throw Error(d.message||"Comparison failed.");out.innerHTML=d.comparison.map(x=>`<div class="feature-card"><h3>${escapeHTML(x.scenario)}</h3><div class="analytics-number">${x.score}/100</div><p>Impact score</p><p>${x.stages} stages · ${x.critical} critical stages</p></div>`).join("");}catch(e){out.textContent=e.message;}
}
async function viewSimulation(id) {
 try {const r=await fetch(`/api/butterfly/history/${id}`),d=await r.json();if(!r.ok||!d.success)throw Error(d.message||"Could not open simulation.");const x=d.record;
 document.getElementById("scenario").value=x.scenario;document.getElementById("resultTitle").textContent=`${x.scenario} - Saved Simulation #${x.id}`;
 document.getElementById("eventChain").innerHTML=x.events.map((e,i)=>`<div class="event-card"><span class="event-number">Step ${i+1}</span><h3>${escapeHTML(e.event)}</h3><p><b>Risk:</b> ${escapeHTML(e.risk)}</p><p>${escapeHTML(e.impact)}</p><p><b>Action:</b> ${escapeHTML(e.action)}</p></div>`).join("");
 calculateImpactScore(x.events);renderPropagationMap(x.events);calculateResourceImpact(x.events);renderEarlyWarnings(x.events);renderPreventionRecommendations(x.events);renderDependencyGraph(x.events);
 window.currentButterflyReport={scenario:x.scenario,events:x.events,score:x.score,created_at:x.created_at};const res=document.getElementById("results");res.style.display="block";res.scrollIntoView({behavior:"smooth"});
 }catch(e){alert(e.message);}
}
async function loadAnalytics() {
 const el=document.getElementById("analyticsSummary");if(!el)return;
 try {const r=await fetch("/api/butterfly/analytics"),d=await r.json();if(!r.ok||!d.success)throw Error("Analytics unavailable.");
 el.innerHTML=`<div class="feature-card"><small>Total saved simulations</small><div class="analytics-number">${d.total}</div></div><div class="feature-card"><small>Recent records analyzed</small><div class="analytics-number">${d.recent_analyzed}</div></div><div class="feature-card"><small>Average impact score</small><div class="analytics-number">${d.average_impact}/100</div></div>`;
 const items=Object.entries(d.scenario_counts||{});document.getElementById("analyticsBreakdown").innerHTML=items.length?'<h3>Recent disaster distribution</h3>'+items.map(([n,c])=>`<p class="analytics-row"><strong>${escapeHTML(n)}</strong><span>${c}</span></p>`).join(""):'<p>No simulation records yet.</p>';
 }catch(e){el.textContent=e.message;}
}
function exportButterflyPDF() {
 const x=window.currentButterflyReport;if(!x){alert("Analyze or open a saved simulation first.");return;}
 const stages=x.events.map((e,i)=>`<section><h3>Stage ${i+1}: ${escapeHTML(e.event)}</h3><p><b>Risk:</b> ${escapeHTML(e.risk)}</p><p><b>Impact:</b> ${escapeHTML(e.impact)}</p><p><b>Consequence:</b> ${escapeHTML(e.consequence||"Not specified")}</p><p><b>Action:</b> ${escapeHTML(e.action)}</p><p><b>Prevention:</b> ${escapeHTML(e.prevention||"Not specified")}</p></section>`).join("");
 const w=window.open("","_blank");if(!w){alert("Allow pop-ups to export the report.");return;}
 w.document.write(`<!doctype html><html><head><title>RescueIQ Disaster Cascade Showcase Report</title><style>body{font:15px Arial;padding:35px;color:#172033}section{border-bottom:1px solid #ccc;padding:12px 0}.note{color:#555}</style></head><body><h1>RescueIQ · Disaster Cascade Showcase Report</h1><h2>${escapeHTML(x.scenario)}</h2><p><b>Impact score:</b> ${x.score}/100</p><p class="note">Academic showcase simulation only. Scores and scenarios are illustrative, not forecasts or verified emergency assessments.</p>${stages}<script>window.onload=()=>window.print()<\/script></body></html>`);w.document.close();
}
document.addEventListener("DOMContentLoaded",()=>{const names=window.BUTTERFLY_SCENARIOS||["Flood","Fire","Earthquake","Cyclone","Building Collapse"];["compareA","compareB"].forEach(id=>{const s=document.getElementById(id);names.forEach(n=>{const o=document.createElement("option");o.value=n;o.textContent=n;s.appendChild(o);});});loadAnalytics();});


// ── Butterfly Intelligence Engine ────────────────────────────────────────
let butterflyIntelligenceData = null;

async function runButterflyIntelligence() {
    const scenario = document.getElementById("scenario")?.value;
    const duration = Number(document.getElementById("butterflyDuration")?.value || 60);
    const delay = Number(document.getElementById("butterflyDelay")?.value || 15);
    const button = document.getElementById("runButterflyIntelligence");
    const status = document.getElementById("intelligenceStatus");
    const output = document.getElementById("intelligenceOutput");
    if (!scenario) {
        status.textContent = "Select a disaster scenario first.";
        return;
    }
    if (button) { button.disabled = true; button.textContent = "Simulating cascade…"; }
    status.textContent = "Calculating cascading impacts and response scenarios…";
    try {
        const response = await fetch("/api/butterfly/intelligence", {
            method: "POST",
            headers: {"Content-Type": "application/json", "X-CSRFToken": rescueIqCsrfToken},
            body: JSON.stringify({scenario, duration_minutes: duration, response_delay_minutes: delay})
        });
        const data = await response.json();
        if (!response.ok || !data.success) throw new Error(data.message || "Intelligence simulation failed.");
        butterflyIntelligenceData = data;
        renderButterflyIntelligence(data);
        status.textContent = "Cascade simulation complete · " + data.chain.length + " linked stages · " + data.propagation.length + " impact zones";
    } catch (error) {
        status.textContent = error.message || "Unable to run the simulation.";
        output.innerHTML = '<div class="intelligence-empty">The intelligence simulation could not be completed. Your original analysis remains available.</div>';
    } finally {
        if (button) { button.disabled = false; button.textContent = "Run cascade simulation"; }
    }
}

function renderButterflyIntelligence(data) {
    const output = document.getElementById("intelligenceOutput");
    const riskClass = value => "intel-risk-" + String(value || "medium").toLowerCase();
    const early = data.what_if.early_response;
    const delayed = data.what_if.delayed_response;
    const timeline = data.timeline || [];
    const maxScore = Math.max(100, ...timeline.map(item => item.impact_score));
    output.innerHTML = `
        <div class="intel-section">
            <div class="intel-section-title"><span>01</span><div><h3>Cascading chain reaction</h3><p>Each stage can trigger or amplify the next.</p></div></div>
            <div class="intel-chain">${data.chain.map((item, index) => `
                <article class="intel-chain-card ${riskClass(item.risk)}" style="--intel-index:${index}">
                    <span class="intel-step">STAGE 0${item.step}</span><span class="intel-risk-pill">${escapeHTML(item.risk)} RISK</span>
                    <h4>${escapeHTML(item.event)}</h4><p>${escapeHTML(item.impact)}</p>
                    <small>Next consequence: ${escapeHTML(item.consequence)}</small>
                    <div class="intel-chain-action">↳ ${escapeHTML(item.action)}</div>
                </article>${index < data.chain.length - 1 ? '<div class="intel-chain-arrow" aria-hidden="true">↓</div>' : ''}
            `).join("")}</div>
        </div>
        <div class="intel-section">
            <div class="intel-section-title"><span>02</span><div><h3>Time progression</h3><p>How the simulated impact develops during the selected horizon.</p></div></div>
            <div class="intel-timeline">${timeline.map(item => `
                <button type="button" class="intel-timepoint" data-minute="${item.minute}" aria-label="View ${item.minute} minute projection">
                    <span class="intel-time-dot"></span><strong>${item.minute}m</strong>
                    <span class="intel-time-score">${item.impact_score}/100</span>
                    <span class="intel-time-track"><i style="width:${Math.min(100,item.impact_score)}%"></i></span>
                    <small>${escapeHTML(item.risk)} · ${item.active_stages} stages</small>
                </button>
            `).join("")}</div>
            <div id="intelTimelineDetail" class="intel-timeline-detail" aria-live="polite"></div>
        </div>
        <div class="intel-section">
            <div class="intel-section-title"><span>03</span><div><h3>What-if response comparison</h3><p>Illustrative impact score under different response timings.</p></div></div>
            <div class="intel-whatif">
                <article class="intel-outcome early"><span>EARLY RESPONSE</span><strong>${early.impact_score}<small>/100</small></strong><p>Response begins immediately.</p><div class="intel-meter"><i style="width:${early.impact_score}%"></i></div></article>
                <article class="intel-outcome delayed"><span>DELAYED RESPONSE · ${delayed.delay_minutes} MIN</span><strong>${delayed.impact_score}<small>/100</small></strong><p>Response begins after the selected delay.</p><div class="intel-meter"><i style="width:${delayed.impact_score}%"></i></div></article>
            </div>
            <p class="intel-difference">Simulated difference: <strong>+${data.what_if.difference} impact points</strong></p>
            <p class="intel-explanation">${escapeHTML(data.what_if.interpretation)}</p>
        </div>
        <div class="intel-section">
            <div class="intel-section-title"><span>04</span><div><h3>Impact propagation zones</h3><p>Conceptual zones affected by the cascade, not live map coordinates.</p></div></div>
            <div class="intel-zone-grid">${data.propagation.map(zone => `
                <article class="intel-zone ${riskClass(zone.risk)}"><span class="intel-risk-pill">${escapeHTML(zone.risk)} RISK</span><h4>${escapeHTML(zone.zone)}</h4><p>${escapeHTML(zone.impact)}</p><small>Linked stage: ${escapeHTML(zone.stage)}</small></article>
            `).join("")}</div>
        </div>
        <div class="intel-section">
            <div class="intel-section-title"><span>05</span><div><h3>AI-style consequence insights</h3><p>Rule-based next-stage indicators and response priorities.</p></div></div>
            <div class="intel-prediction-grid">${data.predictions.map((item,index) => `
                <article class="intel-prediction"><span>OUTLOOK 0${index+1} · ${escapeHTML(item.likelihood)}</span><h4>${escapeHTML(item.title)}</h4><p>${escapeHTML(item.reason)}</p><small>Priority action: ${escapeHTML(item.recommended_action)}</small></article>
            `).join("")}</div>
        </div>
        <p class="intel-disclaimer">ⓘ ${escapeHTML(data.notice)}</p>
    `;
    output.querySelectorAll(".intel-timepoint").forEach(button => {
        button.addEventListener("click", () => selectButterflyTimeline(Number(button.dataset.minute)));
    });
    if (timeline.length) {
        const requestedMinute = Number(
            data.duration_minutes || document.getElementById("butterflyDuration")?.value || timeline[0].minute
        );
        const selected = timeline.find(item => item.minute === requestedMinute) || timeline[timeline.length - 1];
        selectButterflyTimeline(selected.minute);
    }
}

function selectButterflyTimeline(minute) {
    const data = butterflyIntelligenceData;
    if (!data) return;
    const item = data.timeline.find(point => point.minute === minute);
    const detail = document.getElementById("intelTimelineDetail");
    if (!item || !detail) return;
    document.querySelectorAll(".intel-timepoint").forEach(button => {
        const active = Number(button.dataset.minute) === minute;
        button.classList.toggle("active", active);
        button.setAttribute("aria-pressed", String(active));
    });
    detail.innerHTML = `<strong>At ${item.minute} minutes · ${escapeHTML(item.risk)} risk</strong><span> ${item.impact_score}/100 impact score · ${item.active_stages} of ${data.chain.length} stages active</span><p>Current cascade focus: ${escapeHTML(item.headline)}</p>`;
}

document.addEventListener("DOMContentLoaded", () => {
    const scenario = document.getElementById("scenario");
    const duration = document.getElementById("butterflyDuration");
    const delay = document.getElementById("butterflyDelay");
    [scenario, duration, delay].forEach(control => {
        if (control) control.addEventListener("change", () => {
            if (document.getElementById("results")?.style.display !== "none" && scenario?.value) {
                runButterflyIntelligence();
            }
        });
    });
});

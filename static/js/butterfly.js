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
        window.currentButterflyReport = { scenario, events: data.events, score: calculateScoreValue(data.events) };
        results.style.display = "block";
        message.textContent = data.message;

        loadHistory();
        loadAnalytics();

    } catch (error) {
        message.textContent = error.message;
    } finally {
        button.disabled = false;
        button.textContent = "Analyze Disaster Impact";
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
 w.document.write(`<!doctype html><html><head><title>RescueIQ Butterfly Report</title><style>body{font:15px Arial;padding:35px;color:#172033}section{border-bottom:1px solid #ccc;padding:12px 0}.note{color:#555}</style></head><body><h1>RescueIQ · Butterfly Effect Report</h1><h2>${escapeHTML(x.scenario)}</h2><p><b>Impact score:</b> ${x.score}/100</p><p class="note">Rule-based hypothetical simulation, not a real-world prediction.</p>${stages}<script>window.onload=()=>window.print()<\/script></body></html>`);w.document.close();
}
document.addEventListener("DOMContentLoaded",()=>{const names=window.BUTTERFLY_SCENARIOS||["Flood","Fire","Earthquake","Cyclone","Building Collapse"];["compareA","compareB"].forEach(id=>{const s=document.getElementById(id);names.forEach(n=>{const o=document.createElement("option");o.value=n;o.textContent=n;s.appendChild(o);});});loadAnalytics();});

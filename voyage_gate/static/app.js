(() => {
  const state = {
    sessionId: null,
    userId: "web-traveler",
    comfortTier: "standard",
    interests: new Set(["culture", "food"]),
    latestAlternatives: [],
  };

  const PRESETS = {
    feasible_lisbon: {
      origin: "SFO",
      destination: "Lisbon",
      start_date: "2027-05-10",
      end_date: "2027-05-16",
      travelers: 2,
      total_budget_usd: 4500,
      comfort_tier: "standard",
      interests: ["culture", "food"],
      notes: "",
    },
    tight_tokyo: {
      origin: "SFO",
      destination: "Tokyo",
      start_date: "2027-02-10",
      end_date: "2027-02-15",
      travelers: 2,
      total_budget_usd: 3900,
      comfort_tier: "standard",
      interests: ["food", "culture"],
      notes: "Keep strict under budget",
    },
    infeasible_paris: {
      origin: "LAX",
      destination: "Paris",
      start_date: "2027-07-10",
      end_date: "2027-07-17",
      travelers: 4,
      total_budget_usd: 2200,
      comfort_tier: "standard",
      interests: ["culture", "food"],
      notes: "",
    },
  };

  const $ = (id) => document.getElementById(id);

  const fmtUsd = (val) =>
    "$" + Number(val || 0).toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 0 });

  const fmtUsdExact = (val) =>
    "$" + Number(val || 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  function escapeHtml(raw) {
    return String(raw || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderSimpleMarkdown(md) {
    if (!md) return "<p class='muted'>See structured breakdown above.</p>";
    const lines = escapeHtml(md).split("\n");
    const html = [];
    let inList = false;
    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) {
        if (inList) {
          html.push("</ul>");
          inList = false;
        }
        continue;
      }
      const formatted = line
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/`([^`]+)`/g, "<code>$1</code>");
      if (line.startsWith("### ") || line.startsWith("## ") || line.startsWith("# ")) {
        if (inList) {
          html.push("</ul>");
          inList = false;
        }
        html.push(`<h4>${formatted.replace(/^#+\s*/, "")}</h4>`);
      } else if (line.startsWith("- ") || line.startsWith("* ")) {
        if (!inList) {
          html.push("<ul>");
          inList = true;
        }
        html.push(`<li>${formatted.slice(2)}</li>`);
      } else {
        if (inList) {
          html.push("</ul>");
          inList = false;
        }
        html.push(`<p>${formatted}</p>`);
      }
    }
    if (inList) html.push("</ul>");
    return html.join("");
  }

  function updateNightsBadge() {
    const s = $("start_date").value;
    const e = $("end_date").value;
    if (!s || !e) return;
    const diff = Math.round((new Date(e) - new Date(s)) / (1000 * 60 * 60 * 24));
    $("nights-pill").textContent = diff > 0 ? `${diff} night${diff === 1 ? "" : "s"}` : "Invalid dates";
  }

  function setTierUI(tier) {
    state.comfortTier = tier;
    document.querySelectorAll("#tier-selector .seg-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tier === tier);
    });
  }

  function setInterestsUI(list) {
    state.interests = new Set(list);
    document.querySelectorAll("#interests-group .chip").forEach((chip) => {
      chip.classList.toggle("active", state.interests.has(chip.dataset.interest));
    });
  }

  function applyFormValues(patch) {
    if (patch.origin !== undefined) $("origin").value = patch.origin;
    if (patch.destination !== undefined) $("destination").value = patch.destination;
    if (patch.start_date !== undefined) $("start_date").value = patch.start_date;
    if (patch.end_date !== undefined) $("end_date").value = patch.end_date;
    if (patch.travelers !== undefined) $("travelers").value = patch.travelers;
    if (patch.total_budget_usd !== undefined) $("total_budget_usd").value = patch.total_budget_usd;
    if (patch.comfort_tier !== undefined) setTierUI(patch.comfort_tier);
    if (patch.interests !== undefined) setInterestsUI(patch.interests);
    if (patch.notes !== undefined) $("notes").value = patch.notes;
    updateNightsBadge();
  }

  function setLoading(isLoading, labelText) {
    $("submit-btn").disabled = isLoading;
    $("chat-send-btn").disabled = isLoading;
    if (isLoading) {
      $("empty-state").classList.add("hidden");
      $("results-container").classList.add("hidden");
      $("guardrail-banner").classList.add("hidden");
      $("loading-title").textContent = labelText || "Running Multi-Agent Feasibility & Planning Pipeline…";
      $("loading-state").classList.remove("hidden");
    } else {
      $("loading-state").classList.add("hidden");
    }
  }

  function appendChatBubble(role, text) {
    const wrap = $("chat-messages");
    const div = document.createElement("div");
    div.className = `chat-bubble ${role}`;
    div.innerHTML = role === "assistant" ? renderSimpleMarkdown(text) : escapeHtml(text);
    wrap.appendChild(div);
    wrap.scrollTop = wrap.scrollHeight;
  }

  function renderFeasibilityCard(report) {
    const card = $("feasibility-card");
    const fb = report.floor_breakdown || {};
    const feasible = Boolean(report.feasible);
    state.latestAlternatives = report.alternatives || [];

    const warningsHtml =
      report.warnings && report.warnings.length
        ? `<ul class="warning-list">${report.warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("")}</ul>`
        : "";

    let altsHtml = "";
    if (state.latestAlternatives.length) {
      altsHtml = `
        <div style="margin-top:14px;">
          <strong style="font-size:13px;">${feasible ? "Optional Budget / Season Optimizations" : "Verified Ways to Make This Trip Feasible"}</strong>
          <div class="alternatives-list">
            ${state.latestAlternatives
              .map(
                (alt, idx) => `
              <div class="alt-item">
                <div>
                  <strong>${escapeHtml(alt.label)}</strong>
                  <span>${escapeHtml(alt.summary)}</span>
                </div>
                <button type="button" class="btn btn-outline btn-sm apply-alt-btn" data-alt-idx="${idx}">
                  Apply &amp; Re-Run
                </button>
              </div>`
              )
              .join("")}
          </div>
        </div>
      `;
    }

    card.innerHTML = `
      <div class="verdict-banner ${feasible ? "verdict-feasible" : "verdict-infeasible"}">
        <div>
          <span class="verdict-badge">${feasible ? "Stage 1 Passed · Feasible" : "Stage 1 Blocked · Not Feasible"}</span>
          <div style="font-size:14px;font-weight:600;">${escapeHtml(report.status_reason)}</div>
          ${warningsHtml}
        </div>
        <div style="text-align:right;min-width:110px;">
          <div class="stat-label">${feasible ? "Above Floor" : "Budget Shortfall"}</div>
          <div style="font-size:18px;font-weight:700;">
            ${feasible ? "+" + fmtUsd(report.headroom_usd) : "-" + fmtUsd(report.shortfall_usd)}
          </div>
        </div>
      </div>

      <div class="stat-grid">
        <div class="stat-box">
          <span class="stat-label">Min Flights Floor</span>
          <span class="stat-value">${fmtUsd(fb.min_flights_usd)}</span>
          <span class="stat-sub">Economy saver round-trip</span>
        </div>
        <div class="stat-box">
          <span class="stat-label">Min Lodging (${fb.rooms_required || 1} rm)</span>
          <span class="stat-value">${fmtUsd(fb.min_hotel_usd)}</span>
          <span class="stat-sub">Includes 14% tax</span>
        </div>
        <div class="stat-box">
          <span class="stat-label">Min Meals &amp; Transit</span>
          <span class="stat-value">${fmtUsd(fb.min_meals_transit_usd)}</span>
          <span class="stat-sub">Minimum local per-diem</span>
        </div>
        <div class="stat-box">
          <span class="stat-label">Transit &amp; Season</span>
          <span class="stat-value">${report.transit_hours_one_way}h one-way</span>
          <span class="stat-sub">Season: ${escapeHtml(report.season_label)} (min ${report.recommended_min_nights}n)</span>
        </div>
      </div>
      ${altsHtml}
    `;

    card.querySelectorAll(".apply-alt-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const alt = state.latestAlternatives[Number(btn.dataset.altIdx)];
        if (alt && alt.patch) {
          applyFormValues(alt.patch);
          submitPlanForm();
        }
      });
    });
  }

  function renderVerifiedPlan(plan) {
    const costCard = $("cost-card");
    const bookingsGrid = $("bookings-grid");
    const itineraryCard = $("itinerary-card");

    if (!plan) {
      costCard.classList.add("hidden");
      bookingsGrid.classList.add("hidden");
      itineraryCard.classList.add("hidden");
      return;
    }

    const cs = plan.cost_summary;
    const total = Math.max(1, cs.total_estimated_usd);
    const pFlight = ((cs.flights_usd / total) * 100).toFixed(1);
    const pHotel = ((cs.hotel_usd / total) * 100).toFixed(1);
    const pMeals = ((cs.meals_and_transit_usd / total) * 100).toFixed(1);
    const pActs = ((cs.activities_usd / total) * 100).toFixed(1);

    costCard.innerHTML = `
      <div class="card-header-row">
        <h3>Stage 2 · Verified Budget Breakdown</h3>
        <span class="pill">Budget Cap: ${fmtUsdExact(cs.budget_usd)}</span>
      </div>
      <div class="stat-grid">
        <div class="stat-box">
          <span class="stat-label">Total Estimated Cost</span>
          <span class="stat-value" style="color:var(--green);">${fmtUsdExact(cs.total_estimated_usd)}</span>
          <span class="stat-sub">${fmtUsdExact(cs.remaining_budget_usd)} cushion left</span>
        </div>
        <div class="stat-box">
          <span class="stat-label">Round-Trip Flights</span>
          <span class="stat-value">${fmtUsdExact(cs.flights_usd)}</span>
          <span class="stat-sub">${pFlight}% of total</span>
        </div>
        <div class="stat-box">
          <span class="stat-label">Hotel &amp; 14% Tax</span>
          <span class="stat-value">${fmtUsdExact(cs.hotel_usd)}</span>
          <span class="stat-sub">${pHotel}% of total</span>
        </div>
        <div class="stat-box">
          <span class="stat-label">Meals, Transit &amp; Tours</span>
          <span class="stat-value">${fmtUsdExact(cs.meals_and_transit_usd + cs.activities_usd)}</span>
          <span class="stat-sub">Meals ${fmtUsd(cs.meals_and_transit_usd)} · Tours ${fmtUsd(cs.activities_usd)}</span>
        </div>
      </div>
      <div class="cost-bar">
        <div class="cost-seg-flights" style="width:${pFlight}%"></div>
        <div class="cost-seg-hotel" style="width:${pHotel}%"></div>
        <div class="cost-seg-meals" style="width:${pMeals}%"></div>
        <div class="cost-seg-activities" style="width:${pActs}%"></div>
      </div>
      <div class="cost-legend">
        <span><i class="legend-swatch cost-seg-flights"></i>Flights (${fmtUsd(cs.flights_usd)})</span>
        <span><i class="legend-swatch cost-seg-hotel"></i>Hotel &amp; Tax (${fmtUsd(cs.hotel_usd)})</span>
        <span><i class="legend-swatch cost-seg-meals"></i>Meals &amp; Local Transit (${fmtUsd(cs.meals_and_transit_usd)})</span>
        <span><i class="legend-swatch cost-seg-activities"></i>Activities (${fmtUsd(cs.activities_usd)})</span>
      </div>
    `;
    costCard.classList.remove("hidden");

    const fl = plan.selected_flight;
    const ho = plan.selected_hotel;
    bookingsGrid.innerHTML = `
      <div class="card">
        <h3>✈️ Selected Round-Trip Flights</h3>
        <div style="font-weight:600;font-size:14.5px;">${escapeHtml(fl.airline)} · ${escapeHtml(fl.cabin.replace("_", " ").toUpperCase())}</div>
        <div class="muted" style="font-size:12.5px;margin:4px 0 8px;">
          ${fl.stops === 0 ? "Nonstop" : fl.stops + " stop"} · ${fl.duration_hours_one_way}h each way · ${fmtUsdExact(fl.price_per_person_usd)}/person
        </div>
        <div style="font-size:13px;">${escapeHtml(fl.notes)}</div>
      </div>
      <div class="card">
        <h3>🏨 Selected Lodging (${ho.rooms_required} Room${ho.rooms_required > 1 ? "s" : ""})</h3>
        <div style="font-weight:600;font-size:14.5px;">${escapeHtml(ho.name)} (${"★".repeat(ho.stars)})</div>
        <div class="muted" style="font-size:12.5px;margin:4px 0 8px;">
          ${escapeHtml(ho.neighborhood)} · ${fmtUsdExact(ho.nightly_rate_per_room_usd)}/rm/night + ${ho.tax_rate_pct}% tax
        </div>
        <div style="font-size:12.5px;">${(ho.amenities || []).map(escapeHtml).join(" · ")}</div>
      </div>
    `;
    bookingsGrid.classList.remove("hidden");

    const mdUrl = `/api/sessions/${encodeURIComponent(state.sessionId)}/markdown?user_id=${encodeURIComponent(state.userId)}`;
    itineraryCard.innerHTML = `
      <div class="card-header-row">
        <h3>📅 Day-by-Day Verified Itinerary (${plan.days.length} Days)</h3>
        <a href="${mdUrl}" class="btn btn-outline btn-sm" download>Download .md Plan</a>
      </div>
      <div class="day-list">
        ${plan.days
          .map(
            (d) => `
          <div class="day-card">
            <div class="day-head">
              <strong>Day ${d.day_number} (${escapeHtml(d.date_str)}) — ${escapeHtml(d.theme)}</strong>
              <span class="pill">Day Total: ${fmtUsdExact(d.day_total_usd)}</span>
            </div>
            ${
              d.activities && d.activities.length
                ? d.activities
                    .map(
                      (a) => `
                <div class="activity-row">
                  <div>
                    <span class="slot-tag">${escapeHtml(a.time_slot)}</span>
                    <strong>${escapeHtml(a.title)}</strong>
                    <span class="muted">(${a.duration_hours}h) — ${escapeHtml(a.notes)}</span>
                  </div>
                  <div style="font-weight:600;white-space:nowrap;">
                    ${a.group_cost_usd === 0 ? "Free" : fmtUsdExact(a.group_cost_usd)}
                  </div>
                </div>`
                    )
                    .join("")
                : `<div class="muted" style="font-size:12.5px;">Flexible neighborhood exploration</div>`
            }
            <div class="muted" style="font-size:12px;margin-top:6px;">
              Includes ${fmtUsdExact(d.meals_and_transit_usd)} group daily meals &amp; local transit allowance.
            </div>
          </div>`
          )
          .join("")}
      </div>
    `;
    itineraryCard.classList.remove("hidden");
  }

  function renderTraces(agentSteps, spans) {
    $("span-count").textContent = String((spans || []).length);
    const stepsEl = $("agent-steps-list");
    if (!agentSteps || !agentSteps.length) {
      stepsEl.innerHTML = "No agent steps recorded.";
    } else {
      stepsEl.innerHTML = agentSteps
        .map(
          (s) => `
        <div class="trace-item">
          <div class="trace-item-head">
            <span>${escapeHtml(s.agent)}</span>
          </div>
          ${
            s.tool_calls && s.tool_calls.length
              ? `<div class="trace-tools">Tools: ${s.tool_calls.map(escapeHtml).join(", ")}</div>`
              : ""
          }
        </div>`
        )
        .join("");
    }

    const spansEl = $("otel-spans-list");
    if (!spans || !spans.length) {
      spansEl.innerHTML = "No OpenTelemetry spans captured.";
    } else {
      spansEl.innerHTML = spans
        .slice()
        .reverse()
        .map(
          (sp) => `
        <div class="trace-item">
          <div class="trace-item-head">
            <span>${escapeHtml(sp.name)}</span>
            <span>${sp.duration_ms} ms</span>
          </div>
          <div class="muted" style="font-size:11px;margin-top:2px;">
            span=${escapeHtml((sp.span_id || "").slice(0, 10))}
            ${sp.attributes && sp.attributes["agent.name"] ? " · " + escapeHtml(sp.attributes["agent.name"]) : ""}
          </div>
        </div>`
        )
        .join("");
    }
  }

  function renderMemory(prefs) {
    if (!prefs || (!prefs.home_origin && !(prefs.past_destinations || []).length)) {
      $("memory-card").classList.add("hidden");
      return;
    }
    $("memory-card").classList.remove("hidden");
    const parts = [];
    if (prefs.home_origin) parts.push(`Home: <strong>${escapeHtml(prefs.home_origin)}</strong>`);
    if (prefs.preferred_tier) parts.push(`Tier: <strong>${escapeHtml(prefs.preferred_tier)}</strong>`);
    if (prefs.past_destinations && prefs.past_destinations.length) {
      parts.push(`Evaluated: ${prefs.past_destinations.map(escapeHtml).join(", ")}`);
    }
    $("memory-content").innerHTML = parts.join(" · ");
  }

  function handleTurnResponse(data) {
    state.sessionId = data.session_id;
    renderTraces(data.agent_steps, data.trace_spans);
    renderMemory(data.user_preferences);

    if (data.trip_request) {
      applyFormValues(data.trip_request);
    }

    if (data.guardrail_blocked) {
      $("guardrail-banner").textContent = data.guardrail_blocked;
      $("guardrail-banner").classList.remove("hidden");
      appendChatBubble("assistant", data.guardrail_blocked);
      return;
    }

    $("guardrail-banner").classList.add("hidden");
    $("results-container").classList.remove("hidden");

    if (data.feasibility_report) {
      renderFeasibilityCard(data.feasibility_report);
    }
    renderVerifiedPlan(data.verified_plan);

    $("mode-pill").textContent =
      data.execution_mode === "adk_multi_agent" ? "ADK Multi-Agent" : "Deterministic Offline Mode";
    $("narrative-body").innerHTML = renderSimpleMarkdown(data.assistant_message);
  }

  async function submitPlanForm() {
    const payload = {
      session_id: state.sessionId,
      user_id: state.userId,
      origin: $("origin").value.trim(),
      destination: $("destination").value.trim(),
      start_date: $("start_date").value,
      end_date: $("end_date").value,
      travelers: Number($("travelers").value),
      total_budget_usd: Number($("total_budget_usd").value),
      comfort_tier: state.comfortTier,
      interests: Array.from(state.interests),
      notes: $("notes").value.trim() || null,
    };

    appendChatBubble(
      "user",
      `${payload.origin} → ${payload.destination} (${payload.start_date} to ${payload.end_date}), ${payload.travelers} traveler(s), budget ${fmtUsd(payload.total_budget_usd)}`
    );
    setLoading(true, `Evaluating ${payload.origin} → ${payload.destination}…`);

    try {
      const res = await fetch("/api/plan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Failed to evaluate trip.");
      }
      setLoading(false);
      handleTurnResponse(data);
      appendChatBubble(
        "assistant",
        data.feasibility_report && !data.feasibility_report.feasible
          ? `Trip did not pass Stage 1 feasibility (${data.feasibility_report.status_reason}). Pick an adjustment card or ask me here!`
          : `Verified plan ready! Total estimated cost: ${
              data.verified_plan ? fmtUsdExact(data.verified_plan.cost_summary.total_estimated_usd) : ""
            }.`
      );
    } catch (err) {
      setLoading(false);
      $("guardrail-banner").textContent = err.message || String(err);
      $("guardrail-banner").classList.remove("hidden");
    }
  }

  async function submitChatMessage(message) {
    appendChatBubble("user", message);
    setLoading(true, "Updating trip via multi-turn ADK session…");
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: state.sessionId,
          user_id: state.userId,
          message,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Chat request failed.");
      }
      setLoading(false);
      handleTurnResponse(data);
      appendChatBubble("assistant", data.assistant_message || "Updated session.");
    } catch (err) {
      setLoading(false);
      appendChatBubble("assistant", `Error: ${err.message || String(err)}`);
    }
  }

  async function loadStatus() {
    try {
      const res = await fetch("/api/status");
      const info = await res.json();
      const badge = $("engine-badge");
      if (info.live_llm_ready) {
        badge.textContent = `ADK Live · ${info.model}`;
        badge.className = "status-pill status-live";
      } else {
        badge.textContent = "Offline Deterministic Mode";
        badge.className = "status-pill status-fallback";
      }
      $("origins-list").innerHTML = (info.origins || [])
        .map((o) => `<option value="${escapeHtml(o.code)}">${escapeHtml(o.label)}</option>`)
        .join("");
      $("destinations-list").innerHTML = (info.destinations || [])
        .map((d) => `<option value="${escapeHtml(d.city)}">${escapeHtml(d.city)}, ${escapeHtml(d.country)}</option>`)
        .join("");
    } catch (_) {
      $("engine-badge").textContent = "Server Offline";
    }
  }

  // Event wiring
  $("trip-form").addEventListener("submit", (e) => {
    e.preventDefault();
    submitPlanForm();
  });

  $("start_date").addEventListener("change", updateNightsBadge);
  $("end_date").addEventListener("change", updateNightsBadge);

  document.querySelectorAll("#tier-selector .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => setTierUI(btn.dataset.tier));
  });

  document.querySelectorAll("#interests-group .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const key = chip.dataset.interest;
      if (state.interests.has(key)) {
        if (state.interests.size > 1) state.interests.delete(key);
      } else {
        state.interests.add(key);
      }
      chip.classList.toggle("active", state.interests.has(key));
    });
  });

  document.querySelectorAll(".preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const preset = PRESETS[btn.dataset.preset];
      if (preset) {
        applyFormValues(preset);
        submitPlanForm();
      }
    });
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
      $("tab-chat").classList.toggle("active", btn.dataset.tab === "chat");
      $("tab-trace").classList.toggle("active", btn.dataset.tab === "trace");
    });
  });

  $("chat-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = $("chat-input");
    const msg = input.value.trim();
    if (!msg) return;
    input.value = "";
    submitChatMessage(msg);
  });

  $("new-session-btn").addEventListener("click", () => {
    state.sessionId = null;
    $("results-container").classList.add("hidden");
    $("guardrail-banner").classList.add("hidden");
    $("empty-state").classList.remove("hidden");
    $("chat-messages").innerHTML = `<div class="chat-bubble assistant">Started a fresh session! Saved <code>user:*</code> preferences are still remembered across sessions.</div>`;
  });

  updateNightsBadge();
  loadStatus();
})();

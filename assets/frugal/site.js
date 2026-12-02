const byId = (id) => document.getElementById(id);
const integer = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const number = (value, digits) => value.toLocaleString("en-US", {
  minimumFractionDigits: digits,
  maximumFractionDigits: digits,
});

function bar(id, share) {
  byId(id).style.setProperty("--scale", Math.min(100, Math.max(0, share)) / 100);
}

function setupMenu() {
  const button = document.querySelector(".mobile-menu");
  const nav = byId("primary-nav");
  const setOpen = (open) => {
    button.setAttribute("aria-expanded", String(open));
    nav.classList.toggle("is-open", open);
  };
  document.querySelector(".site-header").classList.add("enhanced");
  button.hidden = false;
  button.addEventListener("click", () => setOpen(button.getAttribute("aria-expanded") === "false"));
  nav.addEventListener("click", (event) => {
    const link = event.target.closest("a");
    if (!link || !nav.classList.contains("is-open")) return;
    setOpen(false);
    const target = document.querySelector(link.getAttribute("href"));
    target?.setAttribute("tabindex", "-1");
    target?.focus({ preventScroll: true });
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && nav.classList.contains("is-open")) {
      setOpen(false);
      button.focus();
    }
  });
}

// Workers Paid snapshot from pricing/catalog.json, cloudflare-workers-paid retrieved 2026-11-30.
const pricing = {
  fixed: 5,
  requestsIncluded: 10_000_000,
  requestRate: 0.30 / 1_000_000,
  millisecondsIncluded: 30_000_000,
  millisecondRate: 0.02 / 1_000_000,
};

function estimate(requests, fresh, payload) {
  const milliseconds = fresh * 10;
  return {
    fresh,
    gigabytes: fresh * payload / 1_000_000,
    hours: milliseconds / 3_600_000,
    cost: pricing.fixed
      + Math.max(0, requests - pricing.requestsIncluded) * pricing.requestRate
      + Math.max(0, milliseconds - pricing.millisecondsIncluded) * pricing.millisecondRate,
  };
}

function budgetComparison(cost, budget) {
  const cents = Math.round((cost - budget) * 100);
  if (!cents) return "right at the budget";
  return `${money.format(Math.abs(cents) / 100)} ${cents > 0 ? "over" : "under"} the budget`;
}

function setupSimulator() {
  const form = byId("sim-inputs");
  const outputs = new Map(
    [...document.querySelectorAll("[data-sim]")].map((item) => [item.dataset.sim, item]),
  );
  const fields = [...form.querySelectorAll("input[type=range]")];

  function update() {
    const values = Object.fromEntries(fields.map((field) => [field.name, field.valueAsNumber]));
    const labels = {
      users: integer.format(values.users),
      frequency: integer.format(values.frequency),
      payload: `${values.payload} kB`,
      misses: `${values.misses}%`,
      budget: money.format(values.budget).replace(/\.00$/, ""),
    };
    for (const field of fields) {
      const label = labels[field.name];
      byId(`out-${field.name}`).textContent = label;
      field.setAttribute("aria-valuetext", label);
    }

    const requests = values.users * values.frequency * 30;
    outputs.get("requests").textContent = integer.format(requests);
    const repeated = estimate(requests, requests, values.payload);
    const reused = estimate(requests, requests * values.misses / 100, values.payload);
    for (const [suffix, result] of [["Repeated", repeated], ["Reused", reused]]) {
      outputs.get(`fresh${suffix}`).textContent = integer.format(result.fresh);
      outputs.get(`bytes${suffix}`).textContent = `${number(result.gigabytes, result.gigabytes % 1 ? 2 : 0)} GB`;
      outputs.get(`cpu${suffix}`).textContent = `${number(result.hours, 1)} h`;
      outputs.get(`cost${suffix}`).textContent = money.format(result.cost);
    }
    bar("cost-bar-repeat", 100);
    bar("cost-bar-reuse", 100 * reused.cost / repeated.cost);
    byId("sim-status").textContent = `Starting over is ${budgetComparison(repeated.cost, values.budget)}. Reusing answers is ${budgetComparison(reused.cost, values.budget)}.`;
  }

  form.addEventListener("input", update);
  form.addEventListener("reset", () => requestAnimationFrame(update));
  form.addEventListener("submit", (event) => event.preventDefault());
  update();
}

function setupReleaseCheck() {
  const button = byId("check-toggle");
  button.hidden = false;
  let corrected = false;
  button.addEventListener("click", () => {
    corrected = !corrected;
    button.textContent = corrected ? "Restore the original update" : "Reuse the answer and retest";
    byId("check-count").textContent = corrected ? "100,000 requests / month" : "300,000 requests / month";
    const state = byId("check-state");
    state.className = `state ${corrected ? "good" : "warning"}`;
    state.textContent = corrected ? "Pass" : "Over limit";
    byId("check-result").textContent = corrected
      ? "Both tests pass. Visitors still see the same information."
      : "The page works. The usage check blocks the release.";
  });
}

function setupGuard() {
  const slider = byId("guard-budget");
  const setState = (id, label, tone) => {
    const target = byId(id);
    target.textContent = label;
    target.className = `state ${tone}`;
  };

  function update() {
    const budget = slider.valueAsNumber;
    const reserve = 2;
    const essential = budget >= 1;
    let used = essential ? 1 : 0;
    const live = budget - reserve - used >= 4;
    const saved = !live && budget - used >= 1;
    used += live ? 4 : Number(saved);
    const report = budget - reserve - used >= 2;
    const label = `${budget} ${budget === 1 ? "unit" : "units"}`;

    byId("guard-value").textContent = label;
    slider.setAttribute("aria-valuetext", label);
    setState("guard-essential", essential ? "Continue" : "No units left", essential ? "good" : "warning");
    setState("guard-live", live ? "Compute now" : saved ? "Use saved answer" : "Wait", live ? "good" : saved ? "mild" : "warning");
    setState("guard-report", report ? "Refresh now" : "Wait", report ? "good" : "warning");
    byId("guard-result").textContent = !essential
      ? "There is no room for guarded work. The app would need a fallback that uses none of these units."
      : `${live ? "Prepare the live result" : saved ? "Serve a saved result for one unit" : "Defer the optional result"}, keep the essential page available and ${report ? "refresh" : "defer"} the report.`;
  }

  slider.addEventListener("input", update);
  update();
}

function setupCopy() {
  for (const button of document.querySelectorAll("[data-copy]")) {
    button.hidden = false;
    button.addEventListener("click", async () => {
      const target = byId(button.dataset.copy);
      const feedback = byId("copy-feedback");
      const label = button.querySelector("span");
      try {
        await navigator.clipboard.writeText(target.textContent.trim());
        label.textContent = "Copied";
        feedback.textContent = "Command copied to your clipboard.";
      } catch {
        const selection = window.getSelection();
        selection.selectAllChildren(target);
        label.textContent = "Selected";
        feedback.textContent = "Command selected. Use your keyboard or browser menu to copy it.";
      }
      window.setTimeout(() => { label.textContent = "Copy"; }, 1800);
    });
  }
}

function setupReplay(replay) {
  const select = byId("case-scenario");

  function update() {
    const { before, after, equal_request_count: equalRequests, response_accounting: accounting } = replay[select.value];
    for (const [variant, result] of [["before", before], ["after", after]]) {
      const hits = 100 * result.cdnHits / result.requests;
      byId(`case-mb-${variant}`).textContent = `${number(result.fotBytes / 1_000_000, 2)} MB`;
      byId(`case-runs-${variant}`).textContent = integer.format(result.invocations);
      byId(`case-hit-${variant}`).textContent = `${number(hits, 1)}%`;
      bar(`case-hit-${variant}-bar`, hits);
    }
    bar("case-mb-bar", 100 * after.fotBytes / before.fotBytes);
    bar("case-runs-bar", 100 * after.invocations / before.invocations);
    const accounted = [accounting?.baseline_skipped, accounting?.candidate_skipped].every((value) => value === "0" || value === 0);
    byId("case-summary").textContent = equalRequests
      ? `Each version received ${integer.format(before.requests)} requests.${accounted ? " The replay counted every response." : ""}`
      : `The crawler made ${integer.format(before.requests)} requests before and ${integer.format(after.requests)} after. The new version exposed fewer crawlable links, so Frugal showed the counts without treating them as a like-for-like comparison.`;
  }

  select.addEventListener("change", update);
  select.closest("label").hidden = false;
  update();
}

async function loadEvidence() {
  try {
    const resultsUrl = new URL("../../benchmarks/results.json", import.meta.url);
    const response = await fetch(resultsUrl);
    if (!response.ok) return;
    const results = await response.json();
    setupReplay(results.ambleout.replay);
    const detector = Object.values(results.detection.by_fixture).reduce(
      (total, row) => ({ found: total.found + row.tp, missed: total.missed + row.fn }),
      { found: 0, missed: 0 },
    );
    const runtime = results.runtime;
    const error = Number(results.simulation.reused_estimate_cold_percent_error);
    const values = {
      detector: `${detector.found} / ${detector.found + detector.missed}`,
      overshoot: `${integer.format(runtime.overshoot_units)} units`,
      admitted: integer.format(runtime.admitted),
      attempts: integer.format(runtime.attempt_count),
      forecast: `~${integer.format(error)}%`,
    };
    for (const [key, value] of Object.entries(values)) {
      document.querySelector(`[data-bench="${key}"]`).textContent = value;
    }
    bar("bench-admitted", 100 * runtime.admitted / runtime.attempt_count);
    bar("bench-error", error);
  } catch {
    // The published static human replay and benchmark numbers remain available.
  }
}

setupMenu();
setupSimulator();
setupReleaseCheck();
setupGuard();
setupCopy();
loadEvidence();

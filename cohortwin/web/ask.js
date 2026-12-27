"use strict";

// All descriptions are rendered here from validated query fields. No generated prose.
const examples = [
  ["Two test days", "Study with HbA1c above 5.7% on at least 2 distinct days within 1,825 days."],
  ["Raise the cutoff", "Study with HbA1c above 6%."],
  ["Include the boundary", "Study with HbA1c at least 5.7%."],
  ["New cohort", "How many patients were prescribed lisinopril?"],
  ["Rephrase with OpenAI", "In the original study, how many still qualify if we require at least two separate test days within the first 1,825 days?"],
];
const operators = { gt: ">", gte: "≥", lt: "<", lte: "≤", eq: "=" };

function ruleList(q) {
  return [
    ["Diagnosis", q.diagnosis ? "Type 2 diabetes · any date" : "No diagnosis required"],
    ["Medication", q.drug ? "First " + q.drug + " start" : "No medication required"],
    ["Age at start", q.min_age == null ? "Any age" : q.min_age + " or older"],
    ["Lab result", q.lab ? `HbA1c ${operators[q.lab.op]} ${q.lab.value}%` : "No lab required"],
    ["Follow-up", !q.after_drug ? "No time restriction" :
      q.within_days ? `Days 1–${fmt(q.within_days)} after start` : "Any day after start"],
    ["Test days", !q.lab ? "None required" : `At least ${fmt(q.min_lab_days ?? 1)} distinct ${q.min_lab_days > 1 ? "days" : "day"}`],
  ];
}

function displayRules(q) {
  const base = ruleList(preset);
  const list = $("#criteria");
  list.replaceChildren();
  ruleList(q).forEach(([name, value], i) => {
    const row = document.createElement("div");
    const key = document.createElement("span");
    key.textContent = name;
    const rule = document.createElement("b");
    if (base[i][1] !== value) {
      row.className = "changed";
      const previous = document.createElement("del");
      previous.textContent = base[i][1];
      rule.append(previous);
    }
    rule.append(value);
    row.append(key, rule);
    list.append(row);
  });
}

function localAnswer(result, q) {
  const el = $("#answer");
  if (result.withheld) {
    el.innerHTML = tag(icon("shield") + " Withheld", "warn") +
      "<h2>Count protected</h2><p>This request falls under the release policy. No count or comparison was returned.</p>";
    return;
  }
  const n = result.count, base = report.research.count;
  const subset = base && q.diagnosis === preset.diagnosis && q.drug === preset.drug &&
    q.min_age >= preset.min_age && q.after_drug && q.lab?.op === "gt" &&
    q.lab.value >= preset.lab.value && n <= base;
  el.innerHTML = `<div class="answer-label">${icon("check")} Counted locally · distinct patients</div>
    <strong>${fmt(n)} patients</strong>`;
  if (subset && n < base) {
    const percent = (100 * n / base).toFixed(1);
    el.insertAdjacentHTML("beforeend", `<div class="proportion"><i style="width:${percent}%"></i></div>
      <p>${percent}% of the original ${fmt(base)} meet the revised rules.</p>`);
  } else if (subset) {
    el.insertAdjacentHTML("beforeend", "<p>All members of the original study meet these rules.</p>");
  } else {
    el.insertAdjacentHTML("beforeend", "<p>All selected criteria must match. Each person counts once.</p>");
  }
}

function ask() {
  const ai = catalog.openai;
  page.innerHTML = heading(
    "Ask CohorTwin",
    "Ask a question, check the rules, then count matching patients on this computer.",
    tag(icon("shield") + " Local counts only"),
  ) + `<div class="grid ask-grid"><div class="stack">
    <form class="card" id="ask-form">
      <div class="row"><h2><label for="question">${icon("ask")} Research question</label></h2>
      ${ai ? '<label class="switch"><input id="use-ai" type="checkbox" checked>Use OpenAI</label>' : tag("Local rules", "gray")}</div>
      <textarea id="question" required rows="3" maxlength="300" autocomplete="off" spellcheck="false" aria-describedby="scope"></textarea>
      <small id="scope">Use “Study” to keep the original criteria. For a new cohort, try type 2 diabetes, a generic drug or an HbA1c cutoff.</small>
      <div class="row"><button class="textlink" type="button" id="privacy-info">${icon("shield")} Data privacy</button>
      <button id="preview">Review plan ${icon("right")}</button></div>
      <small id="mode-note"></small>
    </form>
    <section class="card examples"><h2>Try a question</h2><p>Select an example to edit it before review.</p>
    ${examples.map(([title, text], i) => `<button id="example-${i}" class="sample" data-index="${i}"><span><b>${title}</b><small>${text}</small></span>${icon("right")}</button>`).join("")}</section>
    </div>
    <section class="card review" id="review" tabindex="-1">
      <div class="row"><h2 id="plan-title"></h2><span id="source"></span></div>
      <p id="review-hint"></p><div id="criteria"></div>
      <div class="row" id="run-actions"><button class="outline" id="edit-plan">${icon("builder")} Edit rules</button>
      <button id="approve">${icon("play")} Run locally</button></div>
      <div id="answer" role="status"></div>
      <button id="save-plan" class="textlink" hidden>${icon("export")} Save query and result</button>
      <details id="receipt"><summary>Inspect request</summary><small id="sketch-label"></small>
      <pre id="sketch"></pre><small>Local count request · POST /api/count</small><pre id="structured"></pre></details>
    </section></div>`;
  const input = $("#question"), preview = $("#preview"), approve = $("#approve"),
    actions = $("#run-actions"), title = $("#plan-title"), receipt = $("#receipt"),
    hint = $("#review-hint"), source = $("#source"), answer = $("#answer");
  const useAI = () => Boolean($("#use-ai")?.checked);
  function reset() {
    queryRun++;
    preview.disabled = false;
    actions.hidden = receipt.hidden = true;
    $("#save-plan").hidden = true;
    $("#example-4").hidden = !useAI();
    receipt.open = false;
    $("#criteria").hidden = false;
    answer.replaceChildren();
    approve.disabled = false;
    title.textContent = "Original study";
    source.innerHTML = tag(fmt(report.research.count) + (report.research.count ? " patients" : ""));
    hint.textContent = "Review a question to see which rules change.";
    displayRules(preset);
    $("#mode-note").textContent = useAI()
      ? "Review sends masked wording to OpenAI. API charges may apply."
      : "Offline mode. Questions and data stay on this computer.";
  }
  input.value = examples[0][1];
  reset();
  input.oninput = reset;
  if (ai) $("#use-ai").onchange = reset;
  document.querySelectorAll(".sample").forEach((button) => {
    button.onclick = () => {
      input.value = examples[Number(button.dataset.index)][1];
      reset();
      input.focus();
    };
  });
  $("#privacy-info").onclick = () => modal("What leaves this computer?",
    `<p>Use only synthetic research questions. Leave out names, identifiers and secrets.</p>
    <p>Local rules work offline. With OpenAI enabled, Review plan sends approved words and placeholders such as DX, MED, LAB and N1 with fixed instructions. For example, “HbA1c above 6%” becomes “LAB above N1 percent”.</p>
    <p>The model assigns roles to placeholders. CohorTwin restores values locally. Patient records, study counts and query results stay here. Inspect request shows the masked wording.</p>
    <p>${ai ? "Uncheck Use OpenAI to stay offline." : "To enable OpenAI, start the server with --ask-key and use the hidden terminal prompt."} The manual cohort builder is always available.</p>`);
  function problem(message) {
    title.textContent = "Check the question";
    source.innerHTML = tag("No query run", "warn");
    hint.textContent = message;
    $("#criteria").hidden = true;
    answer.innerHTML = link("Open cohort builder", "builder");
  }
  $("#ask-form").onsubmit = async (event) => {
    event.preventDefault();
    reset();
    const id = queryRun;
    preview.disabled = true;
    title.textContent = "Checking your question…";
    source.replaceChildren();
    hint.textContent = "The database has not been queried.";
    $("#criteria").hidden = true;
    try {
      const plan = await request("plan", { question: input.value.trim(), use_ai: useAI() });
      if (id !== queryRun) return;
      if (plan.issue) {
        const reason = {
          vocabulary: "Use a short study question with supported terms. Unrecognized wording is blocked locally before any OpenAI call.",
          review: "The interpretation was ambiguous or failed a local check. Try simpler wording or choose the criteria yourself.",
          unsupported: "Try “Study above 6%” or “Study within 365 days”. Use the builder for other codes and combinations.",
        };
        problem((plan.mode === "fallback" ? "OpenAI unavailable. " : "") + reason[plan.issue]);
        return;
      }
      const q = plan.query;
      title.textContent = "Review criteria";
      source.innerHTML = plan.mode === "openai" ? tag(icon("ask") + " OpenAI plan") :
        plan.mode === "fallback" ? tag("Local fallback", "warn") : tag("Local rules", "gray");
      hint.textContent = (plan.mode === "fallback" ? "OpenAI unavailable. Local rules applied. " : "") +
        "Check the interpretation. Changes from the original study are highlighted.";
      $("#criteria").hidden = actions.hidden = receipt.hidden = false;
      displayRules(q);
      $("#sketch-label").textContent = plan.mode === "local" ? "Masked wording · kept local" :
        plan.mode === "fallback" ? "Masked wording · OpenAI unavailable" : "Masked wording sent to OpenAI";
      $("#sketch").textContent = plan.sketch;
      $("#structured").textContent = JSON.stringify(q, null, 2);
      $("#edit-plan").onclick = () => {
        pendingQuery = q;
        location.hash = "builder";
      };
      approve.onclick = async () => {
        approve.disabled = true;
        answer.textContent = "Counting locally…";
        try {
          const result = await request("count", q);
          if (id !== queryRun) return;
          localAnswer(result, q);
          if (!result.withheld) {
            const save = $("#save-plan");
            save.hidden = false;
            save.onclick = () => downloadJSON("cohortwin-query.json", {
              dataset: "Coherent Data Set · synthetic",
              interpretation: plan.mode,
              endpoint: "POST /api/count",
              query: q,
              result,
            });
          }
        } catch {
          if (id === queryRun) {
            answer.textContent = "Unable to count. Check the local server and try again.";
            approve.disabled = false;
          }
        }
        if (id === queryRun) answer.scrollIntoView({ block: "nearest" });
      };
    } catch {
      if (id === queryRun) problem("Preview unavailable. Check your connection to the local server.");
    } finally {
      if (id === queryRun) {
        preview.disabled = false;
        $("#review").focus({ preventScroll: true });
        $("#review").scrollIntoView({ block: "nearest" });
      }
    }
  };
}

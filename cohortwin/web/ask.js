"use strict";

// All descriptions are rendered here from validated query fields. No generated prose.
const examples = [
  ["Two test days", "Study with HbA1c above 5.7% on at least 2 distinct days within 1,825 days."],
  ["Raise the cutoff", "Study with HbA1c above 6%."],
  ["Include the boundary", "Study with HbA1c at least 5.7%."],
  ["New cohort", "How many patients were prescribed lisinopril?"],
  ["Rephrase with OpenAI", "In the original study, how many still qualify if we require at least two separate test days within the first 1,825 days?"],
  ["Original study", "How many adults with type 2 diabetes started metformin and had a later HbA1c above 5.7%?"],
];
const operators = { gt: ">", gte: "≥", lt: "<", lte: "≤", eq: "=" };
const modelNames = {
  "gpt-6-luna": "GPT-6 Luna",
  "gpt-6.1-terra": "GPT-6.1 Terra",
  "gpt-6.2-sol": "GPT-6.2 Sol",
  "gpt-6.3-astra": "GPT-6.3 Astra",
};
const modelHints = {
  "gpt-6-luna": "Recommended for cohort questions.",
  "gpt-6.1-terra": "For quick interpretation.",
  "gpt-6.2-sol": "For more complex phrasing.",
  "gpt-6.3-astra": "Higher cost. Best for complex questions.",
};
const providerIssues = {
  budget: "The AI request limit was reached.",
  busy: "Another OpenAI request is in progress.",
  auth: "OpenAI did not accept the server key.",
  access: "This project cannot access the selected model.",
  limit: "OpenAI reported a rate or usage limit.",
  incompatible: "The model did not accept this request format.",
};
let selectedModel, projectModels;
const modelName = (id) => modelNames[id] ?? id;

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
  if (result.unpublished) {
    el.innerHTML = unavailable + link("Browse reviewed queries", "builder");
    return;
  }
  if (result.withheld) {
    el.innerHTML = tag(icon("shield") + " Withheld", "warn") +
      "<h2>Count protected</h2><p>This request falls under the release policy. No count or comparison was returned.</p>";
    return;
  }
  const n = result.count, base = report.research.count;
  const subset = base && q.diagnosis === preset.diagnosis && q.drug === preset.drug &&
    q.min_age >= preset.min_age && q.after_drug && q.lab?.op === "gt" &&
    q.lab.value >= preset.lab.value && n <= base;
  el.innerHTML = `<div class="answer-label">${icon("check")} ${catalog.hosted ? "Checked aggregate" : "Counted locally"} · distinct patients</div>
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

// The server compares the two groups. Nothing is drawn unless it releases both totals.
async function showComparison(q, id) {
  if (q.diagnosis !== preset.diagnosis || q.drug !== preset.drug || !q.after_drug || !q.lab) return;
  let result;
  try {
    result = await request("study-compare", q);
  } catch {
    return; // The count above still stands without the drawing.
  }
  if (id !== queryRun || !result.subset) return;
  const total = result.reference.count, kept = result.current.count;
  const { excluded } = result.subset, check = result.cross_check;
  if (!excluded || total > 200) return;
  const dots = Array.from({ length: total }, (_, i) => `<i${i < kept ? ' class="on"' : ""}></i>`).join("");
  $("#answer .proportion")?.remove();
  $("#answer").insertAdjacentHTML("beforeend", `
    <div class="dots" role="img" aria-label="${kept} of ${total} patients still qualify">${dots}</div>
    <div class="dot-key"><span><i class="on"></i>${kept} still qualify</span><span><i></i>${excluded} no longer qualify</span></div>
    ${check ? `<p class="second-check">${icon("check")} Checked a second way. Grouping patients by their highest HbA1c gives ${check.parts.map((part) => part.count).join(" + ")} = ${kept}.</p>` : ""}`);
}

function ask() {
  const ai = catalog.openai;
  const runLabel = catalog.hosted ? "Show count" : "Run locally";
  const rulesLabel = catalog.hosted ? "Study rules" : "Local rules";
  page.innerHTML = heading(
    "Ask CohorTwin",
    catalog.hosted ? "Review a question and check the published study result." : "Review the criteria before counting patients locally.",
    tag(icon("shield") + (catalog.hosted ? " Aggregates only" : " Local counts only")),
  ) + `<div class="grid ask-grid"><div class="stack">
    <form class="card" id="ask-form">
      <div class="row"><h2><label for="question">${icon("ask")} Research question</label></h2>
        <button class="textlink" type="button" id="privacy-info">${icon("shield")} Privacy</button></div>
      <textarea id="question" required rows="3" maxlength="300" autocomplete="off" spellcheck="false" aria-describedby="scope"></textarea>
      <small id="scope">Start with “Study” to keep the original rules. Omit it for a new cohort.</small>
      <div class="row model-row">
        ${ai ? '<label class="model-choice"><span>Model</span><select id="model" aria-label="Choose interpreter or OpenAI model"></select></label>' : tag(rulesLabel, "gray")}
        <button id="preview">Review plan ${icon("right")}</button>
      </div>
      <div class="mode-info"><small id="mode-note"></small>
        ${catalog.models?.length && !catalog.hosted ? '<button class="textlink" id="list-models" type="button">Check access</button>' : ""}</div>
      <small id="model-status" role="status"></small>
    </form>
    <section class="card examples"><h2>Try a question</h2><p>Pick one to see which rules change.</p>
    <div class="samples">${examples.map(([title, text], i) => `<button type="button" id="example-${i}" class="sample" data-index="${i}"><span><b>${title}</b><small>${text}</small></span>${icon("right")}</button>`).join("")}</div></section>
    </div>
    <section class="card review" id="review" tabindex="-1">
      <div class="row"><h2 id="plan-title"></h2><span id="source"></span></div>
      <div class="review-question" id="review-question"></div>
      <p id="review-hint"></p><div id="criteria"></div>
      <div class="row" id="run-actions"><button class="outline" id="edit-plan">${icon("builder")} Edit rules</button>
      <button id="approve">${icon("play")} ${runLabel}</button></div>
      <div id="answer" role="status"></div>
      <button id="save-plan" class="textlink" hidden>${icon("export")} Save query and result</button>
      <button id="ask-again" class="outline" hidden>${icon("refresh")} Ask another question</button>
      <details id="receipt"><summary>Inspect request</summary><small id="sketch-label"></small>
      <pre id="sketch"></pre><small>Count request · POST /api/count</small><pre id="structured"></pre></details>
    </section></div>`;
  const input = $("#question"), preview = $("#preview"), approve = $("#approve"),
    actions = $("#run-actions"), title = $("#plan-title"), receipt = $("#receipt"),
    hint = $("#review-hint"), source = $("#source"), answer = $("#answer");
  const selector = $("#model"), access = $("#list-models"), status = $("#model-status");
  const useAI = () => Boolean(selector?.value);
  const mobile = () => matchMedia("(max-width: 800px)").matches;
  function populateModels() {
    if (!selector) return;
    const models = projectModels ?? (catalog.models?.length ? catalog.models : ["default"]);
    selector.replaceChildren();
    const suggested = document.createElement("optgroup"), other = document.createElement("optgroup");
    suggested.label = "OpenAI · suggested";
    other.label = "Other project models";
    for (const id of models) {
      const group = id === "default" || Object.hasOwn(modelNames, id) ? suggested : other;
      group.append(new Option(id === "default" ? "OpenAI" : modelName(id), id));
    }
    if (suggested.childElementCount) selector.append(suggested);
    if (other.childElementCount) selector.append(other);
    selector.add(new Option(catalog.hosted ? "Built-in rules · no AI" : "Local rules · offline", ""));
    if (selectedModel === "" || models.includes(selectedModel)) selector.value = selectedModel;
    selectedModel = selector.value;
    if (projectModels && access) access.hidden = true;
  }
  populateModels();
  function markSample() {
    document.querySelectorAll(".sample").forEach((button) =>
      button.setAttribute("aria-pressed", String(examples[button.dataset.index][1] === input.value)));
  }
  function reset() {
    queryRun++;
    markSample();
    $("#review").dataset.state = "draft";
    $("#review-question").textContent = "";
    $("#ask-again").hidden = true;
    preview.innerHTML = "Review plan " + icon("right");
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
    $("#mode-note").textContent = useAI() && catalog.hosted
      ? "OpenAI sees only masked wording, never patient data or counts. Built-in rules take over if it is unavailable."
      : useAI()
      ? (modelHints[selector.value] ?? "Requires structured output support.") + " OpenAI receives masked wording. API charges may apply."
      : catalog.hosted ? "Only use synthetic questions. This site checks your wording against study rules without sending it to OpenAI." : "Offline. Your question and data stay on this computer.";
    if (access) access.hidden = !useAI() || Boolean(projectModels);
    if (useAI() && projectModels) {
      $("#mode-note").textContent += ` ${projectModels.length} models listed.`;
    }
  }
  input.value = examples[0][1];
  reset();
  input.oninput = () => {
    status.textContent = "";
    reset();
  };
  if (ai) selector.onchange = () => {
    selectedModel = selector.value;
    status.textContent = "";
    reset();
  };
  if (access) access.onclick = async () => {
    access.disabled = true;
    status.textContent = "Checking which models OpenAI lists for this project…";
    try {
      const result = await request("models", {});
      if (!access.isConnected) return;
      if (result.issue || !result.models?.length) {
        status.textContent = providerIssues[result.issue] ?? "No model list available. You can still try the suggested options.";
        return;
      }
      const previous = selectedModel;
      projectModels = result.models;
      populateModels();
      if (previous !== selectedModel) {
        selector.value = selectedModel = "";
        reset();
      }
      status.textContent = (previous !== selectedModel ? "Previous model unavailable. Choose a model to continue. " : "") +
        `${projectModels.length} models listed. Structured output support may vary.`;
    } catch {
      status.textContent = "Could not reach the model list. Suggested options are still available.";
    } finally {
      access.disabled = false;
    }
  };
  $("#ask-again").onclick = () => {
    reset();
    input.focus({ preventScroll: true });
    input.select();
    window.scrollTo(0, 0);
  };
  document.querySelectorAll(".sample").forEach((button) => {
    button.onclick = () => {
      status.textContent = "";
      input.value = examples[Number(button.dataset.index)][1];
      $("#ask-form").requestSubmit();
    };
  });
  $("#privacy-info").onclick = () => catalog.hosted ? modal("How the hosted study works",
    `<p>Use synthetic research questions only. Your question goes to the CohorTwin service for interpretation. ${ai ? "With an OpenAI model selected, only approved words and placeholders are sent. For example, “HbA1c above 6%” becomes “LAB above N1 percent”. OpenAI never receives patient records or counts, and it cannot run a query." : "No OpenAI request is made here."}</p><p>Only approved aggregate answers are available. The hosted service has no source records or patient database. Use the local version for other queries.</p>`) : modal("What leaves this computer?",
    `<p>Use only synthetic research questions. Leave out names, identifiers and secrets.</p>
    <p>Local rules work offline. With OpenAI enabled, Review plan sends approved words and placeholders such as DX, MED, LAB and N1 with fixed instructions. For example, “HbA1c above 6%” becomes “LAB above N1 percent”.</p>
    <p>The model assigns roles to placeholders. CohorTwin restores values locally. Patient records, study counts and query results stay here. Inspect request shows the masked wording.</p>
    <p>${ai ? "Choose Local rules to stay offline. Check access requests only your project’s model list." : "To enable OpenAI, start the server with --ask-key and use the hidden terminal prompt."} The manual cohort builder is always available.</p>`);
  function problem(message) {
    title.textContent = "Check the question";
    $("#ask-again").hidden = false;
    source.innerHTML = tag("No query run", "warn");
    hint.textContent = message;
    $("#criteria").hidden = true;
    answer.innerHTML = link("Open cohort builder", "builder");
  }
  $("#ask-form").onsubmit = async (event) => {
    event.preventDefault();
    reset();
    const id = queryRun;
    input.blur();
    preview.disabled = true;
    preview.textContent = "Checking…";
    $("#review").dataset.state = "review";
    title.textContent = "Checking your question…";
    source.replaceChildren();
    hint.textContent = "The database has not been queried.";
    $("#criteria").hidden = true;
    try {
      const payload = { question: input.value.trim(), use_ai: useAI() };
      if (useAI() && selector.value !== "default") payload.model = selector.value;
      const plan = await request("plan", payload);
      if (id !== queryRun) return;
      const fallback = plan.mode === "fallback" ? (providerIssues[plan.reason] ?? "OpenAI unavailable.") + " " : "";
      if (plan.issue) {
        const reason = {
          vocabulary: "Use a short study question with supported terms. Unrecognized wording is blocked before any OpenAI call.",
          review: "The interpretation was ambiguous or failed a local check. Try simpler wording or choose the criteria yourself.",
          unsupported: "Try “Study above 6%” or “Study within 365 days”. Use the builder for other codes and combinations.",
        };
        problem(fallback + reason[plan.issue]);
        return;
      }
      const q = plan.query;
      $("#review-question").textContent = input.value.trim();
      title.textContent = "Review criteria";
      source.innerHTML = plan.mode === "openai" ? tag(icon("ask") + " OpenAI plan") :
        plan.mode === "fallback" ? tag("Local fallback", "warn") : tag(rulesLabel, "gray");
      $("#criteria").hidden = actions.hidden = receipt.hidden = false;
      displayRules(q);
      const changes = document.querySelectorAll("#criteria .changed").length;
      hint.textContent = (plan.model ? modelName(plan.model) + " · " : "") + fallback +
        (changes ? `${changes} ${changes === 1 ? "rule differs" : "rules differ"} from the original study.` : "All rules match the original study.");
      $("#sketch-label").textContent = plan.mode === "local" ? (catalog.hosted ? "Masked wording · rule-based interpretation" : "Masked wording · kept local") :
        plan.mode === "fallback" ? "Masked wording · OpenAI unavailable" : "Masked wording sent to OpenAI";
      $("#sketch").textContent = plan.sketch;
      $("#structured").textContent = JSON.stringify(q, null, 2);
      $("#edit-plan").onclick = () => {
        pendingQuery = q;
        location.hash = "builder";
      };
      approve.onclick = async () => {
        approve.disabled = true;
        answer.textContent = catalog.hosted ? "Checking published results…" : "Counting locally…";
        try {
          const result = await request("count", q);
          if (id !== queryRun) return;
          localAnswer(result, q);
          if (result.count) await showComparison(q, id);
          if (id !== queryRun) return;
          $("#ask-again").hidden = false;
          $("#review").dataset.state = "result";
          title.textContent = result.unpublished ? "Query unavailable" : result.withheld ? "Privacy review" : "Cohort result";
          approve.innerHTML = icon("check") + " Complete";
          if (!result.withheld && !result.unpublished) {
            const save = $("#save-plan");
            save.hidden = false;
            save.onclick = () => downloadJSON("cohortwin-query.json", {
              dataset: "Coherent Data Set · synthetic",
              interpretation: catalog.hosted && plan.mode === "local" ? "published rules" : plan.mode,
              ...(plan.model ? { model: plan.model } : {}),
              endpoint: "POST /api/count",
              query: q,
              result,
            });
          }
        } catch {
          if (id === queryRun) {
            answer.textContent = "Unable to count. Check your connection and try again.";
            approve.disabled = false;
          }
        }
        if (id === queryRun) {
          if (mobile()) {
            $("#review").focus({ preventScroll: true });
            $("#review").scrollIntoView({ block: "start" });
          } else {
            answer.scrollIntoView({ block: "nearest" });
          }
        }
      };
    } catch {
      if (id === queryRun) problem("Preview unavailable. Check your connection.");
    } finally {
      if (id === queryRun) {
        preview.disabled = false;
        preview.innerHTML = "Review plan " + icon("right");
        approve.innerHTML = icon("play") + " " + runLabel;
        $("#review").focus({ preventScroll: true });
        $("#review").scrollIntoView({ block: mobile() ? "start" : "nearest" });
      }
    }
  };
}

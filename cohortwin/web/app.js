"use strict";
const $ = (selector) => document.querySelector(selector);
const svg = {
  overview: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  ask: "M10 4c1 6 2 7 8 8-6 1-7 2-8 8-1-6-2-7-8-8 6-1 7-2 8-8ZM19 2v6m-3-3h6M19 16v5m-2.5-2.5h5",
  builder: "M3 6h4m4 0h10M3 18h10m4 0h4M3 12h12m4 0h2 M7 4h4v4H7zM13 16h4v4h-4zM15 10h4v4h-4z",
  quality: "M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0",
  safety: "M9 3h6M10 3v6L3.8 19a1.5 1.5 0 0 0 1.3 2h13.8a1.5 1.5 0 0 0 1.3-2L14 9V3M7 14h10",
  api: "m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16",
  shield: "M12 2 3.5 5.5v5C3.5 16 8 20 12 22c4-2 8.5-6 8.5-11.5v-5z M8.5 12l2.3 2.3 4.7-5",
  export: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  right: "M4 12h16m-6-6 6 6-6 6",
  patients:
    "M5 21v-2a6 5 0 0 1 12 0v2M11 11a4 4 0 1 0 0-8 4 4 0 1 0 0 8M17 4q5 3 0 6m2 5q3 1 2 6M6 15q-4 0-4 6",
  conditions: "M8 5H5v16h14V5h-3M8 3h8v4H8zM9 12h6m-6 4h4",
  medications: "M4 12 12 4a5.65 5.65 0 0 1 8 8l-8 8a5.65 5.65 0 0 1-8-8zM8 8l8 8",
  observations: "M2 12h5l3-9 4 18 3-9h5",
  check: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M8 12l3 3 5-6",
  play: "M6 4v16l14-8z",
  close: "M6 6l12 12M18 6 6 18",
  book: "M12 6q-4-3-10-2v15q6-1 10 2 4-3 10-2V4q-6-1-10 2v15",
  refresh: "M20 11a8 8 0 1 0-1 6M20 4v7h-7",
};
const icon = (name) =>
  `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${svg[name]}"/></svg>`;
const fmt = (n) => (n == null ? "Withheld" : n.toLocaleString("en-US"));
const names = {
  overview: "Overview",
  ask: "Ask CohorTwin",
  builder: "Cohort builder",
  quality: "Data quality",
  safety: "Safety lab",
  api: "API reference",
};
const stages = [
  "All patients",
  "Type 2 diabetes",
  "First metformin at age 18+",
  "Later HbA1c test",
  "Later HbA1c above 5.7%",
];
const preset = {
  diagnosis: "44054006",
  drug: "metformin",
  min_age: 18,
  lab: { code: "4548-4", op: "gt", value: 5.7 },
  after_drug: true,
};
const heading = (title, subtitle, action = "") =>
  `<div class="heading"><div><h1>${title}</h1><p>${subtitle}</p></div>${action}</div>`;
const tag = (s, kind = "") => `<span class="tag ${kind}">${s}</span>`;
const link = (s, id) => `<a class="textlink" href="#${id}">${s} ${icon("right")}</a>`;
const pretty = (s) => (s[0].toUpperCase() + s.slice(1)).replaceAll("_", " ");
const page = $("#page");
let report,
  catalog,
  observer,
  probes = null,
  pendingQuery = null,
  queryRun = 0;
const compactNav = { overview: "Study", ask: "Ask", builder: "Build", quality: "Quality", safety: "Safety" };
// The order of these pages is also the order of the walkthrough at the foot of each page.
const tour = [
  ["overview", "See the answer"],
  ["ask", "Change a rule and compare"],
  ["builder", "Build your own query"],
  ["quality", "See what happened to every row"],
  ["safety", "Try to break it"],
];
const navGroups = { overview: "Study", quality: "Proof" };
$("nav").innerHTML = tour
  .map(([id]) => `${navGroups[id] ? `<span class="eyebrow">${navGroups[id]}</span>` : ""}<a class="navlink" id="${id}-link" href="#${id}" aria-label="${names[id]}">${icon(id)}<span class="wide-nav">${names[id]}</span><span class="short-nav">${compactNav[id]}</span></a>`)
  .join("");
$("#api-link").insertAdjacentHTML("afterbegin", icon("api"));
$(".protect").innerHTML = icon("shield") + "Privacy guard on";
$("#export").insertAdjacentHTML("afterbegin", icon("export"));
$("#export").onclick = () => downloadJSON("cohortwin-report.json", { ...report, safety: probes });
function downloadJSON(filename, content) {
  const blob = new Blob([JSON.stringify(content, null, 2)], {
    type: "application/json",
  });
  const anchor = document.createElement("a");
  anchor.href = URL.createObjectURL(blob);
  anchor.download = filename;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(anchor.href), 1000);
}
async function request(route, payload) {
  const response = await fetch(
    "/api/" + route,
    payload === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        },
  );
  if (response.status === 401) {
    page.replaceChildren();
    location.replace("/");
    throw new Error("Session expired");
  }
  const body = await response.json();
  if (!response.ok && !body.withheld && !body.unpublished) throw new Error("Request rejected");
  return body;
}
function modal(title, content) {
  $("#modal").innerHTML =
    `<div class="row"><h2 id="modal-title">${title}</h2><button class="close" aria-label="Close">${icon("close")}</button></div>${content}`;
  $(".close").onclick = () => $("#modal").close();
  $("#modal").showModal();
}
function helix() {
  const el = $("canvas");
  const ctx = el.getContext("2d");
  observer = new ResizeObserver(() => {
    const w = el.clientWidth,
      h = el.clientHeight;
    el.width = w * 2;
    el.height = h * 2;
    ctx.scale(2, 2);
    ctx.translate(w * 0.86, h * 0.48);
    ctx.rotate(0.32);
    const radius = Math.min(66, w * 0.108),
      tau = 2 * Math.PI;
    for (let i = -220; i <= 220; i += 3) {
      const theta = ((i + 40) * tau) / 220;
      if ((i + 220) % 12 === 0) {
        ctx.strokeStyle = "rgba(117,236,202,.22)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(-radius * Math.cos(theta), i - 10 * Math.sin(theta));
        ctx.lineTo(radius * Math.cos(theta), i + 10 * Math.sin(theta));
        ctx.stroke();
      }
      for (let s of [-1, 1])
        for (let j = -5; j <= 5; j++) {
          let phase = theta + j * 0.045,
            z = (s * Math.sin(phase) + 1) / 2;
          const x = s * (radius + j * 2.3) * Math.cos(phase),
            y = i + s * 10 * Math.sin(phase) + j * 0.9;
          ctx.fillStyle = `rgba(${z > 0.5 ? "138,249,216" : "48,201,174"},${(0.16 + 0.72 * z) * (1 - Math.abs(j) / 7)})`;
          ctx.beginPath();
          ctx.arc(x, y, 0.65 + 0.8 * z, 0, tau);
          ctx.fill();
        }
    }
  });
  observer.observe(el);
}
function walkthrough(id) {
  const at = tour.findIndex(([key]) => key === id);
  if (at < 0) return "";
  const back = tour[at - 1], next = tour[at + 1] ?? tour[0];
  return `<nav class="tour" aria-label="Walkthrough">
    <span class="tour-step">Step ${at + 1} of ${tour.length}</span>
    ${back ? `<a class="textlink" href="#${back[0]}">Back</a>` : ""}
    <a class="button" href="#${next[0]}">${tour[at + 1] ? "Next: " + next[1] : "Back to the answer"} ${icon("right")}</a></nav>`;
}
const shortcuts = [
  ["ask", "Change a rule", "See who still qualifies"],
  ["quality", "Follow every row", "Kept, fixed or removed, and why"],
  ["safety", "Try to break it", "Run twelve bad-input tests"],
];
function overview() {
  const { research: r, files } = report;
  const bins = r.bands
    .map(([lo, hi, count]) => {
      const label = lo === null ? "≤" + hi : hi === null ? ">" + lo : lo + "–" + hi;
      return `<div class="bin ${lo !== null && lo >= r.threshold ? "high" : ""}" title="${label}% · ${count} patients"><div class="bar" style="height:${(count / Math.max(...r.bands.map((x) => x[2]))) * 83}%"><strong>${fmt(count)}</strong></div><span>${label}</span></div>`;
    })
    .join("");
  const sources = Object.entries(files)
    .map(
      ([name, f]) =>
        `<div class="file"><div class="icon">${icon(name)}</div><span class="filename">${pretty(name)}<small>${fmt(f.read)} rows read</small></span><b>${fmt(f.kept)}</b>${icon("check")}</div>`,
    )
    .join("");
  page.innerHTML =
    heading(
      "Study overview",
      "Type 2 diabetes · Metformin initiation and follow-up HbA1c",
      tag(icon("check") + " Membership verified"),
    ) +
    `<div class="grid">
 <section class="card hero"><canvas aria-hidden="true"></canvas><h2>${icon("patients")} Matching cohort</h2>
 <div class="number">${fmt(r.count)}${r.count ? "<span>patients</span>" : ""}</div>
 <p>Patients with type 2 diabetes who started metformin at age 18 or older and had an HbA1c above 5.7% on a later day.</p>
 <div class="hero-links"><a class="button" href="#builder">Explore cohort ${icon("right")}</a>
 <a class="ask-link" href="#ask">${icon("ask")} Ask CohorTwin</a></div></section>
 <section class="card"><div class="row"><h2>Cohort breakdown</h2><button class="textlink" id="method">${icon("book")} Method</button></div>
 <div class="stages">${stages.map((title, i) => `<div class="stage"><span class="step">${i + 1}</span>${title}${r.stages[i] === null ? '<button class="guard-info" title="Why is this count protected?">' + icon('shield') + ' Protected</button>' : '<b>' + fmt(r.stages[i]) + '</b>'}</div>`).join("")}</div></section>
 <div class="shortcuts">${shortcuts.map(([id, title, text]) => `<a class="card" href="#${id}"><span class="icon">${icon(id)}</span><span><b>${title}</b><small>${text}</small></span>${icon("right")}</a>`).join("")}</div>
 <section class="card"><h2>Peak HbA1c after metformin</h2>
 <p>Highest result per patient on a later calendar day</p>
 ${
   bins
     ? `<div class="legend"><span><i class="dot"></i>At or below 5.7%</span><span><i class="dot on"></i>Above 5.7%</span></div>
 <div class="plot" role="img" aria-label="Counts by peak HbA1c range">${bins}</div>
 <div class="chart-note">HbA1c (%) · Each range includes its upper bound. Small groups are merged.</div>`
     : "<p>Distribution withheld to protect small groups.</p>"
 }</section>
 <section class="card"><div class="row"><h2>Data pipeline</h2>${link("View quality", "quality")}</div><p>Source files and retained rows</p>
 <div class="filelist">${sources || "File totals withheld."}</div></section></div>`;
  document.querySelectorAll(".guard-info").forEach((button) => {
    button.onclick = () => modal(
      "Why this count is protected",
      "<p>Each stage is a subset of the previous one. If the difference between two totals is small, subtracting one from the other reveals how few people were excluded.</p><p>We hide counts below ten and intermediate totals that would expose a difference of one to nine people. The final study result takes priority.</p>",
    );
  });
  $("#method").onclick = () =>
    modal(
      "How the cohort is verified",
      `<ol>
 <li>Include SNOMED <b>44054006</b> on any date, even after treatment.</li>
 <li>Find the first metformin START across all formulations. Check age on that original calendar date, before shifting.</li>
 <li>Require LOINC <b>4548-4</b> in % on a strictly later day. A same-day result or exactly 5.7% cannot qualify.</li>
 <li>Compare two sets of pseudonymous tokens in memory. The original-day calculation uses the latest elevated result. SQL uses the maximum later result on shifted days.</li></ol><p>Publication stops if any membership differs. Only patient counts of at least 10 are released.</p>`,
    );
  helix();
}
const unavailable = "<h2>Outside the published study</h2><p>No count was released for this combination. Choose a reviewed query in the cohort builder or run the full local pipeline.</p>";

function profileMenu() {
  const account = document.createElement("button");
  account.id = "account";
  account.setAttribute("aria-label", "My profile and sign out");
  account.innerHTML = '<span class="avatar"></span><span>My profile<small></small></span>';
  account.querySelector(".avatar").textContent = catalog.profile.name.slice(0,1).toUpperCase();
  account.querySelector("small").textContent = catalog.profile.username;
  $(".local").replaceWith(account);
  account.onclick = () => {
    modal("My profile", `<h3 id="display"></h3><p id="username"></p>
      <p>Invite-only access to the synthetic study. Your session lasts up to eight hours.</p>
      <p>Only privacy-checked results are available in this workspace. The original records stay off this site.</p>
      <button id="logout">Sign out</button><p role="alert" id="logout-status"></p>`);
    $("#display").textContent = catalog.profile.name;
    $("#username").textContent = "Username · " + catalog.profile.username;
    $("#logout").onclick = async () => {
      $("#logout").disabled = true;
      try {
        await request("logout", {});
        document.body.replaceChildren();
        location.replace("/");
      } catch {
        $("#logout-status").textContent = "Sign out failed. Please try again.";
        $("#logout").disabled = false;
      }
    };
  };
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) location.reload();
  });
}

function builder() {
  page.innerHTML =
    heading(
      "Cohort builder",
      "Combine criteria to count distinct patients. All enabled criteria must match.",
      `<button class="outline" id="reset">${icon("refresh")} Restore study</button>`,
    ) +
    `<div class="grid"><form class="card" id="form">
 <section><label><input type="checkbox" id="useDx" checked>Diagnosis at any time</label>
 <div class="row"><label>SNOMED code<input id="dx" required pattern="[0-9]{1,18}" value="44054006"></label></div><small>44054006 represents type 2 diabetes.</small></section>
 <section><label><input type="checkbox" id="useDrug" checked>Medication</label>
 <div class="row"><label style="flex:1.8">Ingredient or RxNorm code<input list="drugs" id="drug" required value="metformin"></label>
 <datalist id="drugs">${catalog.drugs.map((d) => `<option value="${d}"></option>`).join("")}</datalist>
 <label>Min. age at start<input type="number" min="0" max="130" id="age" value="18" placeholder="Any age"></label></div></section>
 <section><label><input type="checkbox" id="useLab" checked>Lab result</label>
 <div class="row"><label>LOINC code<input id="lab" value="4548-4" required></label>
 <label>Condition<select id="op"><option value="gt">Above</option><option value="gte">At least</option><option value="lt">Below</option><option value="lte">At most</option><option value="eq">Equal to</option></select></label>
 <label>Value <span id="unit"></span><input id="value" type="number" required step="any" value="5.7"></label></div>
 <div class="row"><label><input type="checkbox" checked id="after">Only days after the first medication start</label></div>
 <div class="row follow-up">
 <label>Within days<input id="windowDays" type="number" min="1" max="36500" step="1" placeholder="No time limit"></label>
 <label>Minimum distinct lab days<input id="labDays" type="number" min="1" max="36500" step="1" placeholder="1"></label></div>
 <small id="timing">Day 1 is the next calendar day. Same-day repeats count once.</small></section>
 <div class="row"><small>Minimum release size · 10</small><button type="submit" id="run">${icon("play")} Run query</button></div></form>
 <div class="stack"><section class="card" id="result" role="status"></section><section class="card"><div class="row"><h2>API request</h2>${link("Reference", "api")}</div><p>POST /api/count</p><pre id="payload"></pre></section></div></div>`;
  const form = $("#form");
  if (catalog.hosted) {
    const picker = document.createElement("section");
    picker.className = "reviewed";
    picker.innerHTML = '<label>Reviewed queries<select id="reviewed"></select></label><small>The hosted study serves prechecked combinations. Select one to fill the form, then run it.</small>';
    form.prepend(picker);
    const choices = $("#reviewed");
    choices.add(new Option("Choose a query…", ""));
    const groups = {};
    catalog.menu.forEach((item, i) => {
      const [prefix, rest] = item.title.split(" · ");
      const label = { Study: "Study with another HbA1c rule", "Lab only": "HbA1c only", "Drug only": "One medication" }[prefix] ?? "Study questions";
      if (!groups[label]) {
        groups[label] = document.createElement("optgroup");
        groups[label].label = label;
        choices.append(groups[label]);
      }
      groups[label].append(new Option(rest ?? item.title, String(i)));
    });
    choices.oninput = (event) => event.stopPropagation();
    choices.onchange = () => {
      if (!choices.value) return;
      const value = choices.value;
      pendingQuery = catalog.menu[Number(value)].query;
      queryRun++;
      builder();
      $("#reviewed").value = value;
      $("#reviewed").focus({preventScroll:true});
    };
  }
  const field = (id) => document.getElementById(id);
  function readForm() {
    const q = {},
      dx = field("useDx").checked,
      drug = field("useDrug").checked,
      lab = field("useLab").checked;
    field("dx").disabled = !dx;
    for (let id of ["drug", "age"]) field(id).disabled = !drug;
    for (let id of ["lab", "op", "value"]) field(id).disabled = !lab;
    field("after").disabled = !lab || !drug;
    const timed = lab && drug && field("after").checked;
    field("windowDays").disabled = !timed;
    field("labDays").disabled = !lab;
    field("labDays").max = (timed && field("windowDays").value) || "36500";
    field("timing").textContent = timed
      ? "Day 1 is the next calendar day. Same-day repeats count once."
      : lab ? "Same-day repeats count once." : "";
    if (dx) q.diagnosis = field("dx").value.trim();
    if (drug) {
      q.drug = field("drug").value.trim().toLowerCase();
      if (field("age").value !== "") q.min_age = Number(field("age").value);
    }
    if (lab)
      q.lab = {
        code: field("lab").value.trim(),
        op: field("op").value,
        value: Number(field("value").value),
      };
    if (drug && lab) q.after_drug = field("after").checked;
    if (timed && field("windowDays").value !== "") q.within_days = Number(field("windowDays").value);
    if (lab && field("labDays").value !== "") q.min_lab_days = Number(field("labDays").value);
    let unit = catalog.units[q.lab?.code];
    $("#unit").textContent = typeof unit === "string" ? "(" + unit + ")" : "";
    $("#payload").textContent = JSON.stringify(q, null, 2);
    $("#run").disabled = !Object.keys(q).length;
    return q;
  }
  function show(result) {
    if (result.unpublished) {
      $("#result").innerHTML = unavailable;
      return;
    }
    $("#result").innerHTML = result.withheld
      ? tag(icon("shield") + " Withheld", "warn") +
        '<h2 style="margin:15px 0 6px">Count protected</h2><p>The release policy blocks small cohorts, small differences between nested groups and requests beyond the session limit. No count is returned.</p>'
      : tag(icon("shield") + " Aggregate only") +
        `<strong>${fmt(result.count)} patients</strong><p>Distinct people matching all selected criteria. No individual results leave the store.</p>`;
  }
  form.oninput = () => {
    if ($("#reviewed")) $("#reviewed").value = "";
    queryRun++;
    readForm();
    $("#result").innerHTML = "<h2>Criteria changed</h2><p>Run the query to see the new count.</p>";
  };
  form.onsubmit = async (event) => {
    event.preventDefault();
    const id = ++queryRun,
      q = readForm();
    $("#run").disabled = true;
    $("#result").textContent = "Counting distinct patients…";
    try {
      const result = await request("count", q);
      if (id === queryRun) {
        show(result);
        if (matchMedia("(max-width: 800px)").matches) $("#result").scrollIntoView({ block: "nearest" });
      }
    } catch {
      if (id === queryRun)
        $("#result").textContent = "Unable to run. Check the criteria and connection.";
    } finally {
      if (id === queryRun) $("#run").disabled = false;
    }
  };
  $("#reset").onclick = () => {
    queryRun++;
    builder();
  };
  if (pendingQuery) {
    const q = pendingQuery;
    pendingQuery = null;
    field("useDx").checked = Boolean(q.diagnosis);
    field("useDrug").checked = Boolean(q.drug);
    field("useLab").checked = Boolean(q.lab);
    field("after").checked = Boolean(q.after_drug);
    field("dx").value = q.diagnosis ?? "";
    field("drug").value = q.drug ?? "";
    field("age").value = q.min_age ?? "";
    field("lab").value = q.lab?.code ?? "";
    field("op").value = q.lab?.op ?? "gt";
    field("value").value = q.lab?.value ?? "";
    field("windowDays").value = q.within_days ?? "";
    field("labDays").value = q.min_lab_days ?? "";
    form.oninput();
  } else {
    readForm();
    show(report.research.count ? { count: report.research.count } : { withheld: true });
  }
}

const labels = {
  identity_replaced: "Identity replaced by a stable token",
  open_death: "No death date supplied",
  open_stop: "Open-ended record",
  generic_mapped: "Mapped to generic ingredients",
  dates_shifted: "Rows with dates shifted",
  timestamp_to_day: "Timestamps reduced to written days",
  category_tokenized: "Categorical text replaced by a token",
  blank_encounter: "Patient linked without encounter ID",
  unit_scaled: "Converted to the standard unit",
  unit_alias: "Unit notation standardized",
  incompatible_unit: "Incompatible measurement unit",
  implausible_hba1c: "HbA1c above 25%",
  future_date: "Dated in the future",
  before_birth: "Dated before the patient was born",
  after_death_kept: "Dated after death, kept and flagged",
  unmapped_kept: "New drug kept under its RxNorm code",
  duplicate_row: "Repeated source row",
  reversed_stop_cleared: "Reversed stop cleared, start kept",
};
function quality() {
  const files = Object.entries(report.files);
  const total = (k) => files.reduce((s, [, f]) => s + f[k], 0);
  const removed = total("read") - total("kept");
  const rules = (items, title) =>
    Object.keys(items).length
      ? `<h3>${title}</h3>` +
        Object.entries(items)
          .map(
            ([k, v]) =>
              `<div class="rule"><span>${labels[k] || pretty(k.toLowerCase())}</span><b>${fmt(v)}</b></div>`,
          )
          .join("")
      : "";
  page.innerHTML =
    heading(
      "Data quality",
      "Every source row is either retained or recorded with a removal reason.",
      tag(icon("check") + " Reconciled"),
    ) +
    (!files.length
      ? "<p>File totals withheld.</p>"
      : `<div class="stack">
 <div class="metrics">${[
   ["Source rows", total("read")],
   ["Retained rows", total("kept")],
   ["Set aside", removed],
 ]
   .map(([k, v]) => `<div class="card"><h2>${k}</h2><b class="metric">${fmt(v)}</b></div>`)
   .join("")}</div>
 <section class="card"><h2>Source accounting</h2><div class="tablewrap"><table><thead><tr><th>Source</th><th>Read</th><th>Kept</th><th>Set aside</th><th>Balance</th></tr></thead>
 <tbody>${files.map(([k, f]) => `<tr><td>${k}.csv</td><td>${fmt(f.read)}</td><td>${fmt(f.kept)}</td><td>${fmt(f.read - f.kept)}</td><td style="color:var(--green)">${icon("check")}</td></tr>`).join("")}</tbody></table></div></section>
 <div class="grid"><section class="card"><h2>Rule ledger</h2><p>Rule counts can overlap. Expand a file to inspect its totals.</p>
 ${files
   .reverse()
   .map(
     ([k, f], i) =>
       `<details ${i === 0 ? "open" : ""}><summary>${pretty(k)}</summary>${rules(f.removed, "Removed") + rules(f.rules, "Retained") + rules(f.blank_fields, "Blank fields before deduplication")}</details>`,
   )
   .join("")}</section>
 <section class="card"><h2>Normalization policy</h2><ul>
 <li>Each patient has one stable token and one shift across all four sources.</li>
 <li>Only identical trimmed source rows are deduplicated. Two distinct tests on the same day can both survive.</li>
 <li>Unit aliases are standardized. A result in mL/min cannot stand in for one indexed to 1.73 m². Incompatible values are set aside.</li>
 <li>An empty stop remains open. A stop before its start is cleared and logged. A missing or impossible start is rejected.</li>
 <li>Blank units on text are allowed. Numeric tests must have a compatible unit.</li></ul>
 ${link("Test these protections", "safety")}</section></div></div>`);
}
async function runProbes() {
  const btn = $("#probes");
  btn.disabled = true;
  btn.textContent = "Testing…";
  try {
    probes = await request("probe", {});
    if (!btn.isConnected) return;
    $("#status").innerHTML = tag(
      probes.filter((p) => p.passed).length + " / " + probes.length + " passed",
      probes.every((p) => p.passed) ? "" : "warn",
    );
    $("#testgrid").innerHTML = probes
      .map(
        (p) =>
          `<div class="card probe"><div class="row"><h3>${p.title}</h3>${icon(p.passed ? "check" : "close")}</div><p>${p.detail}</p>${tag(pretty(p.outcome), p.passed ? "" : "warn")}</div>`,
      )
      .join("");
  } catch {
    if (btn.isConnected) $("#status").textContent = "Unable to verify. Check your connection.";
  } finally {
    btn.innerHTML = icon("refresh") + " Run tests again";
    btn.disabled = false;
  }
}
function safety() {
  page.innerHTML =
    heading(
      "Safety lab",
      "Inject malformed records and privacy-sensitive requests into an isolated test run.",
      `<button id="probes">${icon("play")} Run tests</button>`,
    ) +
    `<div class="stack"><section class="card"><div class="row"><h2>Live fault injection</h2><div id="status">${tag("Ready", "gray")}</div></div><p>The test uses the production loader and count rules. No changes are made to the research database.</p></section>
 <div class="probes" id="testgrid"></div>
 <section class="card"><h2>Why protect a difference?</h2><p>Subtracting two nested groups can reveal a small cohort. The server checks each new group against visible dashboard groups and all counts released by this running process. It withholds differences of one to nine people. Restarting clears query history. More complex combinations still require further safeguards.</p></section></div>`;
  $("#probes").onclick = runProbes;
  if (catalog.hosted) {
    $("#page .stack > section:last-child p").textContent =
      "Subtracting two nested groups can reveal a small cohort. We checked the entire published menu against the visible dashboard and prior releases before deployment. The same restrictions apply to every account, even across server restarts. Complex combinations can still create inference risks.";
  }
  runProbes();
}
function api() {
  page.innerHTML =
    heading(
      "API reference",
      catalog.hosted ? "Authenticated aggregate queries. Use JSON from this site." : "Local, read-only aggregate queries. Requests must use JSON.",
      link("Open builder", "builder"),
    ) +
    `<div class="grid"><div class="stack"><section class="card"><h2>POST /api/count</h2><p>Supply at least one of diagnosis, drug or lab. Criteria are combined with AND.</p><pre>${JSON.stringify(preset, null, 2)}</pre></section>
 <section class="card"><h2>Response policy</h2><ul><li>200 · One distinct patient count, at least 10.</li><li>403 · Small counts, unsafe nested differences and new groups beyond the 256-group limit return <code>{"withheld":true}</code>.</li><li>400 · Invalid or unsupported criteria. No input is echoed.</li></ul></section></div>
 <div class="stack"><section class="card"><h2>Supported criteria</h2><ul>
 <li><b>diagnosis</b> · SNOMED code as a string, on any date.</li><li><b>drug</b> · Generic ingredient or RxNorm code, including ingredient matches within combinations.</li>
 <li><b>min_age</b> · Integer age at the first matching drug start.</li>
 <li><b>lab</b> · LOINC code, numeric value and operator (gt, gte, eq, lt, lte) in the canonical unit.</li>
 <li><b>after_drug</b> · If true, count only tests on later days than the first matching start.</li>
 <li><b>within_days</b> · Optional last follow-up day, inclusive. Requires after_drug to be true.</li>
 <li><b>min_lab_days</b> · Minimum distinct qualifying test dates, default 1. Both day fields accept integers from 1 to 36,500.</li></ul></section>
 <section class="card"><h2>Other routes</h2><p>GET /api/report · Aggregate study and row ledger</p><p>GET /api/catalog · Ingredient and unit dictionary, OpenAI availability</p><p>POST /api/probe · Send {} to run isolated tests</p>
 <p>POST /api/plan · Preview criteria. For OpenAI, set use_ai to true and optionally select a model from the catalog.</p><pre>{"question":"Study above 6%","use_ai":false}</pre>
  <p>POST /api/models · With OpenAI configured, send {} to check project model access. No research question is sent.</p></section></div></div>`;
  if (catalog.hosted) {
    $("#page .stack:first-child section:last-child").innerHTML = `<h2>Response policy</h2><ul>
    <li>200 · One checked total of at least ten.</li><li>401 · Sign in with your profile.</li>
    <li>403 · A published query was withheld by the privacy guard.</li>
    <li>422 · The criteria are outside the reviewed menu.</li><li>400 · Invalid request.</li></ul>`;
    $("#page .stack:last-child section:last-child").innerHTML = `<h2>Other routes</h2>
      <p>GET /api/catalog · Includes available queries in menu.</p>
      <p>GET /api/report · Aggregate study and row ledger.</p>
      <p>POST /api/probe · Send {} to run isolated tests.</p>
      <p>POST /api/plan · Preview criteria. Set use_ai to true when the catalog lists a model.</p>
      <pre>{"question":"Study above 6%","use_ai":false}</pre>`;
  }
}
function render() {
  queryRun++;
  observer?.disconnect();
  const key = location.hash.slice(1),
    id = Object.hasOwn(names, key) ? key : "overview";
  document.querySelectorAll(".navlink").forEach((a) => {
    a.classList.toggle("active", a.id === id + "-link");
    if (a.classList.contains("active")) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  $("#crumb").innerHTML = icon("quality") + " Research workspace <i>/</i> <b>" + names[id] + "</b>";
  document.title = names[id] + " · CohorTwin";
  page.dataset.view = id;
  ({ overview, ask, builder, quality, safety, api })[id]();
  page.insertAdjacentHTML(
    "beforeend",
    walkthrough(id) + "<footer>Coherent Data Set · MITRE · CC BY 4.0 · Synthetic records</footer>",
  );
  window.scrollTo(0, 0);
}
Promise.all([request("report"), request("catalog")])
  .then((values) => {
    [report, catalog] = values;
    if (catalog.profile) profileMenu();
    else if (catalog.hosted) $(".local small").previousSibling.textContent = "Guest workspace";
    window.addEventListener("hashchange", render);
    render();
  })
  .catch(() => {
    page.textContent = "Study unavailable. Check your connection and reload.";
  });

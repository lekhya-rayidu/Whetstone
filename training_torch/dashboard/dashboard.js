"use strict";

const $ = (id) => document.getElementById(id);
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));
const literal = (value) => value === null ? "null" : String(value);
const label = (value) => String(value).replaceAll("_", " ");
const stamp = (value) => new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium", timeStyle: "short", timeZone: "America/New_York",
}).format(new Date(value)) + " ET";
const chip = (value, kind = "") => `<span class="status ${kind}">${esc(value)}</span>`;
const sourceLine = (source) => `<p class="source-line">${esc(source.label)} · ${esc(stamp(source.modified_at))}</p>`;
const modelNames = {"baseline": "Pretrained Qwen", "tuned": "Original fine-tune",
  "improved": "Logging fine-tune", "policy-lora": "Policy LoRA"};

function link(title, href) {
  if (typeof href !== "string" || !href.startsWith("https://")) return "";
  return `<a href="${esc(href)}" rel="noreferrer">${esc(title)}</a>`;
}

function table(headings, rows, highlight = -1) {
  return `<div class="table-wrap"><table><thead><tr>
    ${headings.map((name) => `<th scope="col">${esc(name)}</th>`).join("")}
    </tr></thead><tbody>${rows.map((row, i) => `<tr class="${i === highlight ? "chosen" : ""}">
      ${row.map((content) => `<td>${content}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function render(data) {
  const src = data.sources;
  const tuned = data.confirmation.continuation.metrics;
  const seeded = data.improved_metrics;
  const prior = data.original_metrics;
  const totalSeeded = seeded.correctly_identified + seeded.missed_findings;
  const edition = data.servicing.edition === "Core" ? "Windows 11 Home" : data.host.os;
  const revision = `${data.servicing.build}.${data.servicing.revision}`;
  $("hero-source").textContent = `Windows 11 QA recorded ${stamp(src.qa.modified_at)}`;
  $("key-results").innerHTML = `
    <div class="metric"><strong>${esc(Math.round(tuned.accuracy * tuned.total))}/${esc(tuned.total)}</strong>
      <p>Fresh synthetic confirmation · logging</p></div>
    <div class="metric"><strong><span class="from">${esc(prior.correctly_identified)}/${esc(totalSeeded)} → </span>
      ${esc(seeded.correctly_identified)}/${esc(totalSeeded)}</strong><p>Seeded weaknesses identified</p></div>
    <div class="metric"><strong>${esc(data.tests_passed)}</strong><p>Passing tests in recorded QA</p></div>`;

  $("platforms").innerHTML = `
    <article class="panel"><h3>Windows 11 host</h3>
      <p class="platform">${esc(edition)} ${esc(data.servicing.release)} · ${esc(revision)}</p>
      <div class="model-line"><span>Original fine-tuned GGUF</span>${chip(data.original_model_status === "complete" ? "Verified" : "Incomplete", "good")}</div>
      <div class="model-line"><span>Improved reasoning GGUF</span>${chip(data.improved_model_status === "complete" ? "Verified" : "Incomplete", "good")}</div>
      ${sourceLine(src.qa)}</article>
    <article class="panel"><h3>Windows 10 VMware guest</h3>
      <p class="platform">${esc(data.guest)} <span class="muted">· cached metadata</span></p>
      <div class="model-line"><span>Original fine-tuned GGUF</span>${chip(data.guest_models.original, "good")}</div>
        <div class="model-line"><span>Improved reasoning GGUF</span>${chip(data.guest_models.improved, data.research["Windows 10 CPU"] ? "good" : "caution")}</div>
      ${sourceLine(src.notes)}</article>`;
  $("inventory").innerHTML = `
    <div><strong>${esc(data.software_count)} entries</strong><span>Software inventory · ${esc(label(data.software_evidence))}</span></div>
    <div><strong>${esc(data.hotfix_count)} KB IDs</strong><span>Hotfix evidence · ${esc(label(data.hotfix_evidence))}</span></div>
    <div><strong>Logging observations</strong>
      <span>Security channel: ${esc(data.controls.security_log_enabled)} · Command-line policy: ${esc(data.controls.command_line_policy)} · Script block policy: ${esc(data.controls.script_block_policy)}</span></div>`;

  const cveRows = data.advisories.map((row) => [
    `<strong>${esc(row.id)}</strong><br><span class="muted">${esc(row.severity)} · Microsoft</span>`,
    chip(label(row.state), row.state === "not_affected" ? "good" : "caution"),
    `${esc(row.reason)}${row.published_kb_for_observed_build ? `<br>${link(
      `${row.published_kb_for_observed_build} · published build mapping`, row.observed_build_source,
    )}` : ""}`,
    `${esc(row.recommendation)}<br>${link("Microsoft advisory", row.source)}`,
  ]);
  $("cves").innerHTML = `<article class="panel">${table(["Advisory", "Driver decision", "Evidence", "Remediation"], cveRows)}
    <p class="small-note">Unsupported means the release is outside the reviewed rule. Missing or conflicting evidence is unknown.</p>
    ${sourceLine(src.qa)}</article>`;

  const comparisons = [
    ["Pretrained Qwen", data.confirmation.baseline.metrics],
    ["Original fine-tune", data.confirmation.tuned.metrics],
    ["Improved fine-tune", tuned],
  ];
  const metricsRows = comparisons.map(([name, m]) => [
    esc(name), `${m.tp}/6`, `${m.tn}/6`, `${Math.round(m.total * m.accuracy)}/${m.total}`,
    `${m.abstentions} (${m.correct_unknown} appropriate)`, esc(m.fn), esc(m.fp),
  ]);
  const confirmRows = data.confirmation.continuation.cases.map((row) => [
    esc(label(row.field)), `<code>${esc(row.expected)}</code>`, `<code>${esc(row.raw)}</code>`,
    chip(row.answer === row.expected ? "Match" : "Mismatch", row.answer === row.expected ? "good" : "caution"),
  ]);
  $("comparison").innerHTML = `<h3>Logging-only confirmation · same direct prompt and runtime</h3>
    ${table(["Model", "Sensitivity", "Specificity", "Accuracy", "Abstentions", "False negatives", "False positives"], metricsRows, 2)}
    ${sourceLine(src.confirmation)}
    <details><summary>Inspect all ${esc(tuned.total)} improved-model predictions</summary>
      ${table(["Control", "Driver", "Raw model", "Validation"], confirmRows)}
    </details>`;

  if (Object.keys(data.research || {}).length) {
    const rows = Object.entries(data.research).flatMap(([platform, record]) =>
      Object.entries(record.runs).map(([model, run]) => [
        esc(platform), esc(model), `${Math.round(run.metrics.accuracy * run.metrics.total)}/${run.metrics.total}`,
        `${run.metrics.tp}/${run.metrics.tp + run.metrics.missed_weaknesses}`, esc(run.metrics.correct_unknown),
        `${esc(run.performance.latency_p50_ms)} ms`, `${esc(run.performance.load_to_ready_ms)} ms`,
        esc(run.performance.prompt_tokens_per_second ?? "Unavailable"),
        esc(run.performance.generation_tokens_per_second ?? "Unavailable"),
        esc(run.performance.peak_working_set_mib ?? "Unavailable"),
      ]));
    $("research").innerHTML = `<h3>Matched research benchmark · 96 synthetic cases</h3>
      ${table(["Platform", "Model", "Accuracy", "Positives found", "Correct abstentions", "Median latency", "Ready time", "Prompt tok/s", "Generation tok/s", "Peak process MiB"], rows)}
      ${Object.values(data.research).map((entry) => sourceLine(entry.source)).join("")}
      ${data.research["Windows 10 CPU"] ? "" : "<p class='small-note'>A matched Windows 10 benchmark has not been recorded.</p>"}`;
    $("research").hidden = false;
  }

  if (data.generalization) {
    const study = data.generalization;
    const names = Object.keys(study.runs);
    const chosen = study.selected.model;
    const rows = Object.entries(study.runs).map(([name, {metrics: m, performance: p}]) => [
      esc(modelNames[name] || name), `${Math.round(m.accuracy * m.total)}/${m.total}`,
      `${m.tp}/${m.tp + m.missed_weaknesses}`, `${Math.round(m.specificity * 100)}%`,
      esc(m.correct_unknown), esc(m.fp), esc(m.fn), esc(m.invalid), `${esc(p.latency_p50_ms)} ms`,
    ]);
    const decisions = study.cases.map((row) => [
      esc(row.domain), esc(row.rule), `<code>${esc(row.expected)}</code>`,
      `<code>${esc(row.raw)}</code>`, chip(row.expected === row.answer ? "Match" : "Mismatch",
        row.expected === row.answer ? "good" : "caution"),
    ]);
    $("generalization").innerHTML = `<h3>Held-out synthetic policy confirmation</h3>
      <p class="small-note">Development selected ${esc(modelNames[chosen] || chosen)} with
        <code>${esc(study.selected.configuration)}</code>. All confirmation runs used that format on Windows 11 CPU.</p>
      ${table(["Model", "Accuracy", "Positives found", "Specificity", "Correct abstentions",
        "False positives", "False negatives", "Invalid replies", "Median latency"], rows, names.indexOf(chosen))}
      ${sourceLine(study.development)}${sourceLine(study.source)}
      <details><summary>Inspect all ${decisions.length} predictions from the development winner</summary>
        ${table(["Synthetic domain", "Policy", "Driver", "Raw model", "Validation"], decisions)}</details>`;
    $("generalization").hidden = false;
  } else if (data.generalization_error) {
    $("generalization").textContent = data.generalization_error;
    $("generalization").hidden = false;
  }

  const seedRows = data.lab.map((row) => [
    `${esc(row.fixture)} · ${esc(label(row.check))}`,
    `<code>${esc(literal(row.driver))}</code>`, `<code>${esc(row.raw_model)}</code>`, esc(label(row.outcome)),
  ]);
  const triageRows = data.triage.map((row) => [
    esc(row.title || row.id), `${esc(row.driver.risk)} · <code>${esc(literal(row.driver.expected))}</code>`,
    `<code>${esc(row.model.raw)}</code> ${chip(row.model.validation, row.model.validation === "match" ? "good" : "caution")}`,
    esc(row.recommendation),
  ]);
  $("predictions").innerHTML = `<h3>Seeded weakness checks</h3>
    <p class="small-note">The original run identified ${esc(prior.correctly_identified)}/${esc(totalSeeded)} and missed ${esc(prior.missed_findings)}.
      The improved run identified ${esc(seeded.correctly_identified)}/${esc(totalSeeded)}, with ${esc(seeded.false_positives)} false positives
      and ${esc(seeded.correct_uncertainty)} appropriate abstentions.</p>
    ${sourceLine(src.original)}${sourceLine(src.qa)}
    <details><summary>Inspect the nine seeded predictions</summary>${table(["Check", "Driver", "Raw model", "Validation"], seedRows)}</details>
    <details><summary>Inspect original-model risk triage and recommendations</summary>
      ${table(["Finding", "Driver risk and Boolean", "Raw model", "Recommendation"], triageRows)}
    </details>`;

  $("qa-summary").innerHTML = `<article class="panel"><h3>Runtime failure handling</h3>
    <p>${esc(data.failure_cause)}. The deliberate failure returned exit code 1 and saved an ${esc(data.failure_status)} report.</p>
    ${sourceLine(src.failure)}${sourceLine(src.notes)}</article>
    <article class="panel"><h3>Limits of the evidence</h3>
      <p>The model results cover supplied synthetic observations. The CVE catalogue covers reviewed release and update rules.
      ${data.research["Windows 10 CPU"] ? "The matched Windows 10 benchmark is recorded above." : "The improved model awaits Windows 10 validation."}</p>
      ${sourceLine(src.confirmation)}</article>`;
  $("sources").innerHTML = `<h3>Source reports</h3><p class="small-note">Timestamps are source-file modification times in Eastern Time.</p>
    <ul class="report-list">${Object.values(src).map((item) => `<li><strong>${esc(item.label)}</strong> ·
      ${esc(stamp(item.modified_at))}<br><code>${esc(item.path)}</code></li>`).join("")}</ul>`;
  $("recorded-content").hidden = false;
}

async function loadRecorded() {
  try {
    const response = await fetch("/api/recorded");
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    render(result);
  } catch (error) {
    $("hero-source").textContent = "";
    $("record-error").textContent = error.message;
    $("record-error").hidden = false;
  }
}

$("run-live").addEventListener("click", async () => {
  const button = $("run-live");
  button.disabled = true;
  $("live-result").textContent = "Loading the pinned GGUF and running one check…";
  try {
    const response = await fetch("/api/live", {method: "POST"});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    $("live-result").innerHTML = `<div class="answer"><strong>${esc(result.question)}</strong><br>
      Model <code>${esc(result.raw_model)}</code> · Driver <code>${esc(literal(result.driver))}</code>
      · ${esc(result.validation)}<time>${esc(stamp(result.observed_at))} ·
      ${esc(result.elapsed_ms)} ms (${result.warm_runtime ? "reused runtime" : "includes startup"})</time></div>
      <details><summary>Supplied observations</summary><code>${esc(JSON.stringify(result.observations))}</code></details>`;
  } catch (error) {
    $("live-result").textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

loadRecorded();

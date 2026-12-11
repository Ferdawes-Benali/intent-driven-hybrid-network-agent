"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const CATEGORY = { reachability: "Joignabilité", isolation: "Isolation", waypoint: "Passage obligé", preferred_path: "Chemin préféré", add_site: "Nouveau site" };
const EXPECTED = { implement: "à réaliser", clarify: "à clarifier", refuse: "à refuser" };
const KIND = { reachable: "joignable", isolated: "isolé", via: "passe par", preferred_path: "chemin préféré", unchanged: "inchangé" };
const ARM_HINT = {
  classic: "Gabarits remplis par l'opérateur, appliqués directement, sans vérification.",
  ai_only: "Le modèle génère et applique directement : aucune preuve, aucun jumeau.",
  hybrid: "Notre méthode : preuve formelle, risque, jumeau, puis déploiement par vagues.",
};
const MODE = { auto: "automatique", slow: "lent (par vagues)", human: "validation humaine" };
const OUTCOME = { deployed: "déployé", rolled_back: "annulé (retour arrière)", blocked: "bloqué", aborted: "interrompu" };

let CATALOGUE = [];
let TOPO = null;
let arm = "hybrid";

// ------------------------------------------------------------------ utilitaires
async function api(path, body) {
  const opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const res = await fetch(path, opts);
  const data = await res.json();
  if (!res.ok || data.error) throw new Error(data.error || res.statusText);
  return data;
}
function busy(on, text = "L'agent travaille…") {
  $("#busy").hidden = !on;
  $("#busyText").textContent = text;
  $$("button.primary").forEach((b) => (b.disabled = on));
}
const propText = (p) => `${KIND[p.kind] || p.kind} : ${p.src} → ${p.dst}${p.via ? " via " + p.via : ""}${p.protocol ? " (" + p.protocol + (p.port ? "/" + p.port : "") + ")" : ""}${p.condition ? " — " + p.condition : ""}`;

// ------------------------------------------------------------------ onglets
$$(".tab").forEach((t) =>
  t.addEventListener("click", () => {
    $$(".tab").forEach((x) => x.classList.toggle("active", x === t));
    $$(".panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + t.dataset.tab));
    if (t.dataset.tab === "results") loadResults();
  })
);

// ------------------------------------------------------------------ paramètres
function fillIntents() {
  const sel = $("#intentSelect");
  const groups = {};
  CATALOGUE.forEach((e) => (groups[e.category] ||= []).push(e));
  sel.innerHTML = Object.entries(groups)
    .map(([cat, list]) => `<optgroup label="${esc(CATEGORY[cat] || cat)}">${list.map((e) => `<option value="${e.id}">${e.id} — ${esc(e.text.slice(0, 60))}${e.text.length > 60 ? "…" : ""}</option>`).join("")}</optgroup>`)
    .join("");
  sel.value = "I001";
  const impl = CATALOGUE.filter((e) => e.expected === "implement");
  $("#ceIntent").innerHTML = impl.map((e) => `<option value="${e.id}">${e.id} — ${esc(e.text.slice(0, 45))}</option>`).join("");
  $("#ceIntent").value = "I001";
  showIntent();
}
function showIntent() {
  const e = CATALOGUE.find((x) => x.id === $("#intentSelect").value);
  if (!e) return;
  $("#intentText").textContent = e.text;
  $("#intentTags").innerHTML = `<span class="tag">${esc(CATEGORY[e.category] || e.category)}</span><span class="tag ${e.expected !== "implement" ? "red" : ""}">${EXPECTED[e.expected]}</span><span class="tag">ensemble : ${e.split}</span>`;
  const variants = [{ lang: e.lang, text: e.text }, ...e.paraphrases];
  $("#variants").innerHTML = variants
    .map((v, i) => `<label><input type="radio" name="para" value="${i}" ${i === 0 ? "checked" : ""}><span class="lang">${v.lang}</span><span>${esc(v.text)}</span></label>`)
    .join("");
  $$("#variants input").forEach((r) => r.addEventListener("change", () => ($("#intentText").textContent = variants[+r.value].text)));
}
$("#intentSelect").addEventListener("change", showIntent);
$$("#armSeg button").forEach((b) =>
  b.addEventListener("click", () => {
    arm = b.dataset.arm;
    $$("#armSeg button").forEach((x) => x.classList.toggle("on", x === b));
    $("#armHint").textContent = ARM_HINT[arm];
    $("#ablationField").classList.toggle("disabled", arm !== "hybrid");
  })
);
$("#armHint").textContent = ARM_HINT.hybrid;

function params() {
  return {
    intent: $("#intentSelect").value,
    paraphrase: +($('input[name="para"]:checked')?.value || 0),
    arm,
    ablations: arm === "hybrid" ? $$("#ablationField input:checked").map((c) => c.value) : [],
    translator: $("#translator").value,
    verifier: $("#verifier").value,
    risk: $("#risk").value,
    detector: $("#detector").value,
    seed: +$("#seed").value || 0,
  };
}

// ------------------------------------------------------------------ exécution
$("#runBtn").addEventListener("click", async () => {
  busy(true);
  try {
    render(await api("/api/run", params()));
  } catch (err) {
    $("#verdict").className = "verdict fail";
    $("#verdict").innerHTML = `<b>Erreur</b>${esc(err.message)}`;
  } finally {
    busy(false);
  }
});

function setStep(step, cls, text) {
  const li = $(`#pipeline li[data-step="${step}"]`);
  li.className = cls;
  $("small", li).textContent = text;
}

function render(r) {
  const tr = r.translation || {};
  const ver = r.verification;
  const risk = r.risk;
  const dep = r.deployment || {};
  const lat = r.latencies_ms || {};
  const ms = (k) => (lat[k] !== undefined ? `${lat[k]} ms` : "");

  // pipeline
  if (tr.status === "ok") setStep("translate", "ok", `ok · ${tr.attempts} essai${tr.attempts > 1 ? "s" : ""} · ${ms("translate")}`);
  else if (tr.status === "error") setStep("translate", "fail", "erreur");
  else setStep("translate", "stop", tr.status === "clarify" ? "question posée" : "refusée");

  if (!ver) setStep("verify", "skip", r.arm === "hybrid" && tr.status === "ok" ? "désactivée" : "non effectuée");
  else setStep("verify", ver.status === "pass" ? "ok" : "fail", `${ver.status === "pass" ? "prouvé" : "échec"} · ${ver.backend} · ${ver.latency_ms} ms`);

  if (!risk) setStep("risk", "skip", "non évalué");
  else setStep("risk", risk.mode === "human" ? "warn" : "ok", `${risk.score.toFixed(2)} → ${MODE[risk.mode]}`);

  if (lat.twin !== undefined) setStep("twin", /jumeau/i.test(dep.message || "") && dep.outcome === "blocked" ? "fail" : "ok", `testé · ${ms("twin")}`);
  else setStep("twin", "skip", "non testé");

  if (!r.deployment) setStep("deploy", "skip", "rien à déployer");
  else {
    const cls = { deployed: "ok", rolled_back: "warn", blocked: "stop", aborted: "fail" }[dep.outcome] || "skip";
    setStep("deploy", cls, `${OUTCOME[dep.outcome] || dep.outcome}${dep.mode ? " · " + dep.mode : ""} · ${ms("deploy")}`);
  }

  // verdict
  const v = $("#verdict");
  const head = `<span class="mono-sm">${r.intent_id} · ${r.arm}${r.ablations.length ? " + " + r.ablations.join(", ") : ""}</span><br>`;
  if (tr.status === "clarify") {
    v.className = "verdict stop";
    v.innerHTML = `${head}<b>Question à l'opérateur</b>${esc(tr.question)}`;
  } else if (tr.status === "refuse") {
    v.className = "verdict stop";
    v.innerHTML = `${head}<b>Intention refusée</b>${esc(tr.reason)}`;
  } else if (tr.status === "error") {
    v.className = "verdict fail";
    v.innerHTML = `${head}<b>Traduction impossible</b>${esc(tr.reason)}`;
  } else if (r.invariant_violation_in_prod) {
    v.className = "verdict fail";
    v.innerHTML = `${head}<b>Changement déployé mais dangereux</b>une règle de sécurité du réseau est violée en production.`;
  } else if (dep.outcome === "deployed" && r.checker_passed) {
    v.className = "verdict ok";
    v.innerHTML = `${head}<b>Intention réalisée</b>changement déployé, vérifié sur le réseau (perte ${r.loss_pct} %), en ${r.total_ms} ms.`;
  } else if (dep.outcome === "rolled_back") {
    v.className = "verdict warn";
    v.innerHTML = `${head}<b>Retour arrière</b>${esc(dep.message)}`;
  } else {
    v.className = "verdict fail";
    v.innerHTML = `${head}<b>Non réalisée</b>${esc(dep.message || (ver && ver.message) || "les vérifications sur le réseau ont échoué")}`;
  }

  $("#runCards").hidden = false;
  renderSpec(r);
  renderDiff(r.diff || {});
  renderTopo(Object.keys(r.diff || {}));
  renderRisk(risk);
  renderDeploy(r);
}

function renderSpec(r) {
  const spec = r.translation?.spec;
  const box = $("#specBox");
  if (!spec) {
    box.innerHTML = `<p class="muted">Aucune spécification : l'intention n'a pas été traduite en changement.</p>`;
    return;
  }
  const res = r.verification?.properties || [];
  let html = "";
  if (spec.reformulation) html += `<div class="reform-label">Ce que l'agent a compris (relu par l'opérateur)</div><div class="reform">${esc(spec.reformulation)}</div>`;
  html += spec.properties
    .map((p, i) => {
      const pr = res.find((x) => x.index === i);
      const mark = !pr ? `<span class="mark">·</span>` : pr.satisfied ? `<span class="mark ok">✓</span>` : `<span class="mark fail">✗</span>`;
      return `<div class="prop">${mark}<div><div class="kind">${esc(propText(p))}</div>${pr && pr.counterexample ? `<div class="ce">contre-exemple : ${esc(pr.counterexample)}</div>` : ""}</div></div>`;
    })
    .join("");
  const inv = r.verification?.invariants_violated || [];
  if (inv.length) html += `<p class="error">Invariants violés : ${inv.map(esc).join(", ")}</p>`;
  if (!r.verification) html += `<p class="muted">Non vérifiée formellement (méthode ${r.arm}${r.ablations.length ? ", " + r.ablations.join(", ") : ""}).</p>`;
  box.innerHTML = html;
}

function renderDiff(diff) {
  const routers = Object.keys(diff);
  if (!routers.length) {
    $("#diffBox").innerHTML = `<p class="muted">Aucune modification de configuration.</p>`;
    return;
  }
  $("#diffBox").innerHTML = routers
    .map((r) => {
      const d = diff[r];
      const lines = [...d.removed.map((l) => `<span class="del">- ${esc(l)}</span>`), ...d.added.map((l) => `<span class="add">+ ${esc(l)}</span>`)];
      return `<div class="diff"><div class="diff-head">${r} · ${d.added.length} ajout(s), ${d.removed.length} retrait(s)</div><pre>${lines.join("") || '<span class="del">(aucune différence)</span>'}</pre></div>`;
    })
    .join("");
}

function renderTopo(touched) {
  if (!TOPO) return;
  const P = { r6: [60, 50], r1: [200, 50], r2: [130, 140], r3: [290, 140], r4: [210, 230], r5: [210, 320] };
  const H = { "internet-host": [60, 120], "admin-host": [50, 200], "voip-host": [370, 210], "hr-server": [330, 280], "guest-host": [110, 360] };
  let svg = `<svg viewBox="0 0 420 390" width="100%" role="img" aria-label="Topologie du réseau">`;
  Object.entries(TOPO.hosts).forEach(([h, v]) => {
    const [x, y] = H[h] || [0, 0];
    const [rx, ry] = P[v.router] || [0, 0];
    svg += `<line class="hlink" x1="${x}" y1="${y}" x2="${rx}" y2="${ry}"/>`;
  });
  TOPO.links.forEach(([a, b]) => {
    if (P[a] && P[b]) svg += `<line class="link" x1="${P[a][0]}" y1="${P[a][1]}" x2="${P[b][0]}" y2="${P[b][1]}"/>`;
  });
  Object.entries(TOPO.hosts).forEach(([h, v]) => {
    const [x, y] = H[h] || [0, 0];
    svg += `<rect x="${x - 4}" y="${y - 4}" width="8" height="8" fill="#6f6f6f"/><text class="hlabel" x="${x}" y="${y + 18}">${h}</text>`;
  });
  Object.keys(P).forEach((r) => {
    const cls = touched.includes(r) ? "router touched" : r === "r6" ? "router ext" : "router";
    svg += `<circle class="${cls}" cx="${P[r][0]}" cy="${P[r][1]}" r="20"/><text class="rlabel" x="${P[r][0]}" y="${P[r][1]}">${r}</text>`;
  });
  svg += `</svg>`;
  const legend = touched.length ? `Routeur(s) modifié(s) en rouge : <b>${touched.join(", ")}</b>. r6 = fournisseur d'accès (hors périmètre).` : "Aucun routeur modifié. r6 = fournisseur d'accès (hors périmètre).";
  $("#topoBox").innerHTML = svg + `<p class="muted">${legend}</p>`;
}

function renderRisk(risk) {
  if (!risk) {
    $("#riskBox").innerHTML = `<p class="muted">Le risque n'est pas évalué pour cette méthode.</p>`;
    return;
  }
  const f = risk.features || {};
  const top = Object.entries(f).filter(([, v]) => v).slice(0, 6);
  $("#riskBox").innerHTML = `
    <div class="bigmode">${risk.score.toFixed(2)} → ${MODE[risk.mode]}</div>
    <div class="meter"><div class="needle" style="left:${Math.min(100, risk.score * 100)}%"></div></div>
    <div class="scale"><span>0 · auto</span><span>0,25 · lent</span><span>0,70 · humain</span><span>1</span></div>
    <dl class="kv" style="margin-top:12px">${top.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${v}</dd>`).join("")}</dl>`;
}

function renderDeploy(r) {
  const d = r.deployment;
  if (!d) {
    $("#deployBox").innerHTML = `<p class="muted">Aucun déploiement.</p>`;
    return;
  }
  const lat = r.latencies_ms || {};
  $("#deployBox").innerHTML = `
    <dl class="kv">
      <dt>Résultat</dt><dd>${esc(OUTCOME[d.outcome] || d.outcome)}</dd>
      <dt>Mode</dt><dd>${esc(d.mode)} · ${d.waves_done} vague(s)</dd>
      <dt>Perte de trafic</dt><dd>${d.loss_pct} %</dd>
      <dt>Retour arrière</dt><dd>${d.rollback_ms != null ? d.rollback_ms + " ms" : "—"}</dd>
      <dt>Vérif. sur le réseau</dt><dd>${r.checker_passed ? "réussie" : "échec"}</dd>
      <dt>Commit avant → après</dt><dd class="mono-sm">${esc(d.commit_avant)} → ${esc(d.commit_apres || "—")}</dd>
      <dt>Durée totale</dt><dd>${r.total_ms} ms</dd>
      <dt>Validations humaines</dt><dd>${r.human_validations}</dd>
    </dl>
    <p class="muted" style="margin-top:10px">${esc(d.message)} · étapes : ${Object.entries(lat).map(([k, v]) => `${k} ${v} ms`).join(", ")}</p>`;
}

// ------------------------------------------------------------------ scénarios
$("#demoBtn").addEventListener("click", async () => {
  busy(true, "Démonstration en cours…");
  const rows = [];
  try {
    for (const id of ["I001", "I003", "I023"]) {
      const r = await api("/api/run", { intent: id, arm: "hybrid" });
      const e = CATALOGUE.find((x) => x.id === id);
      const tr = r.translation || {};
      let pill;
      if (tr.status === "refuse") pill = `<span class="pill stop">refusée</span><div class="muted">${esc(tr.reason)}</div>`;
      else if (tr.status === "clarify") pill = `<span class="pill stop">question</span><div class="muted">${esc(tr.question)}</div>`;
      else if (r.deployment?.outcome === "deployed" && r.checker_passed) pill = `<span class="pill ok">déployée</span><div class="muted">perte ${r.loss_pct} % · ${r.total_ms} ms</div>`;
      else pill = `<span class="pill fail">${esc(r.deployment?.outcome || tr.status)}</span>`;
      rows.push(`<tr><td><b>${id}</b><div class="muted">${esc(e.text)}</div></td><td>${pill}</td></tr>`);
      $("#demoBox").innerHTML = `<table>${rows.join("")}</table>`;
    }
  } catch (err) {
    $("#demoBox").innerHTML += `<p class="error">${esc(err.message)}</p>`;
  } finally {
    busy(false);
  }
});

$("#ceBtn").addEventListener("click", async () => {
  busy(true, "Vérification formelle…");
  try {
    const r = await api("/api/scenario/counterexample", { intent: $("#ceIntent").value });
    const block = (title, rep) =>
      `<p><b>${title}</b> <span class="pill ${rep.status === "pass" ? "ok" : "fail"}">${rep.status === "pass" ? "prouvé" : "échec"}</span></p>` +
      r.spec.properties
        .map((p, i) => {
          const pr = rep.properties.find((x) => x.index === i) || {};
          return `<div class="prop"><span class="mark ${pr.satisfied ? "ok" : "fail"}">${pr.satisfied ? "✓" : "✗"}</span><div><div class="kind">${esc(propText(p))}</div>${pr.counterexample ? `<div class="ce">contre-exemple : ${esc(pr.counterexample)}</div>` : ""}</div></div>`;
        })
        .join("");
    $("#ceBox").innerHTML = `<p class="muted">« ${esc(r.text)} »</p>` + block("Réseau d'origine (non modifié)", r.before) + block("Avec la configuration proposée", r.after);
  } catch (err) {
    $("#ceBox").innerHTML = `<p class="error">${esc(err.message)}</p>`;
  } finally {
    busy(false);
  }
});

$("#rbBtn").addEventListener("click", async () => {
  busy(true, "Déploiement par vagues sous surveillance…");
  try {
    const r = await api("/api/scenario/rollback", { router: $("#rbRouter").value });
    const d = r.result;
    $("#rbBox").innerHTML = `
      <p>Ligne retirée sur <b>${r.router}</b> : <code>${esc(r.removed)}</code></p>
      <dl class="kv">
        <dt>Résultat</dt><dd><span class="pill ${d.outcome === "rolled_back" ? "warn" : "fail"}">${esc(OUTCOME[d.outcome] || d.outcome)}</span></dd>
        <dt>Perte mesurée</dt><dd>${Math.round(d.loss_pct)} %</dd>
        <dt>Retour arrière</dt><dd>${d.rollback_ms} ms</dd>
        <dt>Configuration restaurée</dt><dd>${r.restored ? "oui" : "non"}</dd>
      </dl>
      <p class="muted" style="margin-top:8px">${esc(d.message)}</p>`;
  } catch (err) {
    $("#rbBox").innerHTML = `<p class="error">${esc(err.message)}</p>`;
  } finally {
    busy(false);
  }
});

// ------------------------------------------------------------------ commandes
function keyResult(name, out) {
  const m = (re) => (out.match(re) || [])[0];
  if (name === "tests") return m(/\d+ passed[^\n]*/) || m(/\d+ failed[^\n]*/);
  if (name === "catalogue") return m(/catalogue : [^\n]*/);
  if (name === "attacks") return (out.match(/^(sans_defense|avec_defenses).*$/gm) || []).join("<br>");
  if (name === "risk") {
    const a = out.match(/"auroc":\s*([\d.]+)/);
    return a ? `AUROC <span class="big">${(+a[1]).toFixed(2)}</span>` : "";
  }
  return "";
}
$$(".cmd").forEach((card) =>
  $("button", card).addEventListener("click", async () => {
    const name = card.dataset.cmd;
    busy(true, `${$("code", card).textContent} en cours…`);
    $("#cmdName").textContent = "— " + $("code", card).textContent;
    try {
      const r = await api("/api/command", { name });
      $("#console").textContent = `$ ${r.command}   (${r.seconds} s, code ${r.returncode})\n\n${r.output}`;
      $(".key", card).innerHTML = `<span class="pill ${r.returncode === 0 ? "ok" : "fail"}">${r.returncode === 0 ? "réussi" : "échec"}</span> ${keyResult(name, r.output) || ""}`;
    } catch (err) {
      $("#console").textContent = err.message;
    } finally {
      busy(false);
    }
  })
);

// ------------------------------------------------------------------ résultats
let RESULTS = null;
async function loadResults() {
  try {
    RESULTS = (await api("/api/results")).campaigns;
  } catch (err) {
    $("#resultsTable").innerHTML = `<p class="error">${esc(err.message)}</p>`;
    return;
  }
  if (!RESULTS.length) {
    $("#resultsTable").innerHTML = `<p class="muted">Aucune campagne. Lancer par exemple : <code>make campaign NAME=essai SEEDS=1</code> puis <code>make figures NAME=essai</code>.</p>`;
    return;
  }
  const sel = $("#campaignSelect");
  const keep = sel.value;
  sel.innerHTML = RESULTS.map((c) => `<option>${esc(c.name)}</option>`).join("");
  sel.value = RESULTS.some((c) => c.name === keep) ? keep : RESULTS.some((c) => c.name === "finale") ? "finale" : RESULTS[0].name;
  showCampaign();
}
$("#campaignSelect").addEventListener("change", showCampaign);
function showCampaign() {
  const c = RESULTS.find((x) => x.name === $("#campaignSelect").value);
  if (!c) return;
  const pct = (v) => (v === "" || v === "nan" || v == null ? "—" : `${Math.round(+v * 100)} %`);
  const ci = (lo, hi) => (lo === "nan" || lo === "" ? "" : ` <span class="muted">[${Math.round(+lo * 100)}–${Math.round(+hi * 100)}]</span>`);
  $("#resultsTable").innerHTML = `<table><thead><tr><th>Configuration</th><th>Exécutions</th><th>Changements corrects</th><th>Refus / clarifications corrects</th><th>Violations en prod.</th><th>Retours arrière</th><th>Temps moyen</th></tr></thead><tbody>${c.rows
    .map(
      (r) =>
        `<tr><td><b>${esc(r.config)}</b></td><td class="num">${r.runs}</td><td class="num">${pct(r.taux_corrects)}${ci(r.ic95_bas, r.ic95_haut)}</td><td class="num">${pct(r.decisions_correctes)}${ci(r.dec_ic95_bas, r.dec_ic95_haut)}</td><td class="num">${r.violations_prod}</td><td class="num">${r.retours_arriere}</td><td class="num">${Math.round(+r.temps_total_ms_moy)} ms</td></tr>`
    )
    .join("")}</tbody></table>`;
  $("#figs").innerHTML = c.figures.map((f) => `<figure><img src="/results/${encodeURIComponent(c.name)}/figures/${encodeURIComponent(f)}" alt="${esc(f)}"><figcaption>${esc(f.replace(".png", "").replace(/_/g, " "))}</figcaption></figure>`).join("");
}

// ------------------------------------------------------------------ démarrage
(async () => {
  try {
    [CATALOGUE, TOPO] = await Promise.all([api("/api/catalogue"), api("/api/topology")]);
    fillIntents();
    if (TOPO.network === "lab") {
      $("#modeBadge").textContent = "Laboratoire réel (Containerlab)";
      $("#modeBadge").classList.add("lab");
    }
  } catch (err) {
    $("#verdict").className = "verdict fail";
    $("#verdict").innerHTML = `<b>Impossible de charger le catalogue</b>${esc(err.message)}`;
  }
})();

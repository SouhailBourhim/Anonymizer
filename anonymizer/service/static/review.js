// Revue manuelle (EF6). Le jeton reste en mémoire : rien dans localStorage ni dans un cookie.
"use strict";

const $ = (id) => document.getElementById(id);
let token = null;
let current = null; // job affiché
const added = new Map(); // id du média -> [[x, y, l, h], ...]
const urls = []; // URLs blob à libérer

async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { ...(options.headers || {}), Authorization: `Bearer ${token}` },
  });
  if (res.status === 401) { logout(); throw new Error("session expirée"); }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `erreur ${res.status}`);
  }
  return res;
}

function el(tag, text, attrs = {}) {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text; // jamais innerHTML : les données ne sont pas du HTML
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
}

function say(text, error = false) {
  $("msg").textContent = text;
  $("msg").className = error ? "error" : "";
}

function logout() {
  token = null;
  $("app").hidden = true;
  $("logout").hidden = true;
  $("login").hidden = false;
  clearJob();
}

$("login").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const body = new URLSearchParams({ username: $("email").value, password: $("password").value });
  $("password").value = "";
  const res = await fetch("/auth/token", { method: "POST", body });
  if (!res.ok) { $("login-msg").textContent = "Identifiants invalides."; return; }
  token = (await res.json()).access_token;
  $("login-msg").textContent = "";
  $("login").hidden = true;
  $("app").hidden = false;
  $("logout").hidden = false;
  loadQueue();
});
$("logout").addEventListener("click", logout);
$("refresh").addEventListener("click", () => loadQueue());

async function loadQueue() {
  let jobs;
  try {
    jobs = await (await api("/review/jobs")).json();
  } catch (e) {
    if (e.message === "rôle insuffisant") { say("Ce compte n'a pas le rôle DPO ou admin.", true); }
    else say(e.message, true);
    return;
  }
  const list = $("queue");
  list.replaceChildren();
  $("empty").hidden = jobs.length > 0;
  for (const job of jobs) {
    const flagged = job.media.reduce((n, m) =>
      n + m.detections.filter((d) => d.status === "review").length
        + m.tracks.filter((t) => t.status === "review").length, 0);
    const b = el("button", `${job.kind} · ${job.created_at.replace("T", " ").slice(0, 16)} · ${flagged} à vérifier`);
    if (current && current.id === job.id) b.setAttribute("aria-current", "true");
    b.addEventListener("click", () => showJob(job));
    const li = el("li");
    li.append(b);
    list.append(li);
  }
  if (current && !jobs.some((j) => j.id === current.id)) clearJob();
}

function clearJob() {
  current = null;
  added.clear();
  urls.splice(0).forEach(URL.revokeObjectURL);
  $("media").replaceChildren();
  $("job-title").textContent = "Sélectionner un job";
  $("actions").hidden = true;
  $("legend").hidden = true;
}

async function showJob(job) {
  clearJob();
  current = job;
  for (const b of $("queue").querySelectorAll("button")) b.removeAttribute("aria-current");
  $("job-title").textContent = `Job ${job.id.slice(0, 8)} (${job.kind})`;
  say("Chargement…");
  try {
    for (const m of job.media) {
      const blob = await (await api(`/review/jobs/${job.id}/media/${m.id}`)).blob();
      const url = URL.createObjectURL(blob);
      urls.push(url);
      $("media").append(m.video ? videoBlock(m, url) : await imageBlock(m, url));
    }
    $("legend").hidden = job.media.every((m) => m.video);
    $("undo").hidden = job.media.every((m) => m.video);
    $("actions").hidden = false;
    say("");
    loadQueue(); // met à jour la sélection dans la liste
  } catch (e) {
    say(e.message, true);
  }
}

function videoBlock(m, url) {
  const div = el("div", undefined, { class: "media" });
  div.append(el("video", undefined, { src: url, controls: "", preload: "metadata" }));
  div.append(el("p", "Vidéo : on ne peut pas ajouter de zone. Rejeter si un élément reste visible.",
    { class: "legend" }));
  const table = el("table");
  const head = el("tr");
  ["piste", "catégorie", "images", "score", "statut"].forEach((h) => head.append(el("th", h)));
  table.append(head);
  for (const t of m.tracks) {
    const tr = el("tr");
    [t.id, t.category, `${t.first_frame}–${t.last_frame}`, t.score, t.status]
      .forEach((v) => tr.append(el("td", String(v))));
    table.append(tr);
  }
  div.append(table);
  return div;
}

function imageBlock(m, url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onerror = () => reject(new Error("image illisible"));
    img.onload = () => {
      const div = el("div", undefined, { class: "media" });
      const canvas = el("canvas", undefined, {
        width: img.naturalWidth, height: img.naturalHeight,
        "aria-label": "Image anonymisée ; glisser pour masquer une zone",
      });
      added.set(m.id, []);
      let shown = img; // image anonymisée, ou l'original (EF8) le temps d'une comparaison
      const draw = (preview) => {
        const g = canvas.getContext("2d");
        g.drawImage(shown, 0, 0);
        g.lineWidth = Math.max(2, img.naturalWidth / 300);
        for (const d of m.detections) {
          g.strokeStyle = d.status === "review" ? "#e08a00" : "#2f6fdf";
          g.strokeRect(...d.box);
        }
        g.fillStyle = "rgba(208, 0, 0, .55)";
        for (const b of [...added.get(m.id), ...(preview ? [preview] : [])]) g.fillRect(...b);
      };
      canvas.redraw = () => draw();
      let start = null;
      const pos = (ev) => {
        const r = canvas.getBoundingClientRect();
        return [Math.round((ev.clientX - r.left) * canvas.width / r.width),
                Math.round((ev.clientY - r.top) * canvas.height / r.height)];
      };
      const box = (a, b) => [Math.min(a[0], b[0]), Math.min(a[1], b[1]),
                             Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])];
      canvas.addEventListener("pointerdown", (ev) => { start = pos(ev); canvas.setPointerCapture(ev.pointerId); });
      canvas.addEventListener("pointermove", (ev) => { if (start) draw(box(start, pos(ev))); });
      canvas.addEventListener("pointerup", (ev) => {
        if (!start) return;
        const b = box(start, pos(ev));
        start = null;
        if (b[2] >= 4 && b[3] >= 4) {
          added.get(m.id).push(b);
          undoStack.push(m.id);
        }
        draw();
        say(`${[...added.values()].flat().length} zone(s) ajoutée(s).`);
      });
      draw();
      div.append(canvas);
      if (m.original) div.append(originalToggle(m, img, (next) => { shown = next; draw(); }));
      const flagged = m.detections.filter((d) => d.status === "review").length;
      div.append(el("p", `${m.detections.length} détection(s), dont ${flagged} à vérifier.`, { class: "legend" }));
      resolve(div);
    };
    img.src = url;
  });
}

// EF8 : l'original chiffré n'est demandé qu'au clic (chaque consultation est journalisée).
function originalToggle(m, anonymized, show) {
  const button = el("button", "Afficher l'original (consultation journalisée)", { type: "button" });
  let original = null;
  button.addEventListener("click", async () => {
    try {
      if (!original) {
        const url = URL.createObjectURL(await (await api(`/review/jobs/${current.id}/media/${m.id}/original`)).blob());
        urls.push(url);
        original = await new Promise((ok, ko) => {
          const o = new Image();
          o.onload = () => ok(o);
          o.onerror = () => ko(new Error("original illisible"));
          o.src = url;
        });
      }
      const showing = button.getAttribute("aria-pressed") === "true";
      show(showing ? anonymized : original);
      button.setAttribute("aria-pressed", String(!showing));
      button.textContent = showing ? "Afficher l'original (consultation journalisée)" : "Revenir à l'image anonymisée";
    } catch (e) {
      say(e.message, true);
    }
  });
  return button;
}

const undoStack = []; // ordre des ajouts, pour « annuler »
$("undo").addEventListener("click", () => {
  const mid = undoStack.pop();
  if (mid === undefined) return;
  added.get(mid).pop();
  document.querySelectorAll("canvas").forEach((c) => c.redraw && c.redraw());
  say(`${[...added.values()].flat().length} zone(s) ajoutée(s).`);
});

async function decide(decision) {
  if (!current) return;
  const n = [...added.values()].flat().length;
  const question = decision === "approve"
    ? `Valider ce job${n ? ` en masquant ${n} zone(s) de plus` : ""} ? Le résultat deviendra téléchargeable.`
    : "Rejeter ce job ? Son résultat ne sera jamais servi.";
  if (!confirm(question)) return;
  const add = decision === "approve" ? Object.fromEntries([...added].filter(([, b]) => b.length)) : {};
  try {
    const res = await api(`/review/jobs/${current.id}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision, add }),
    });
    const r = await res.json();
    clearJob();
    say(r.status === "done" ? `Job validé (${r.added} zone(s) ajoutée(s)).` : "Job rejeté.");
    loadQueue();
  } catch (e) {
    say(e.message, true);
  }
}
$("approve").addEventListener("click", () => decide("approve"));
$("reject").addEventListener("click", () => decide("reject"));

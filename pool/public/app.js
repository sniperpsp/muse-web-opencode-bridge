// Painel do pool. Sem innerHTML: tudo é montado com textContent (nomes e erros vêm de fora).
const $app = document.getElementById("app");
let key = localStorage.getItem("pool-key") || "", data = { providers: [], settings: {} };

const h = (tag, props = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") el.className = v; else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== false) el[k] = v;
  }
  for (const c of kids.flat()) if (c != null) el.append(c.nodeType ? c : document.createTextNode(c));
  return el;
};
async function api(path, method = "GET", body) {
  const r = await fetch(path, { method, headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (r.status === 401) { localStorage.removeItem("pool-key"); key = ""; render(); throw new Error("Chave inválida."); }
  if (!r.ok) throw new Error(j.error?.message || `Erro ${r.status}`);
  return j;
}
const ago = (t) => { if (!t) return "nunca"; const s = Math.round((Date.now() - t) / 1000); return s < 60 ? `${s}s atrás` : s < 3600 ? `${Math.round(s / 60)} min atrás` : `${Math.round(s / 3600)} h atrás`; };
const copy = (txt, btn) => navigator.clipboard.writeText(txt).then(() => { const o = btn.textContent; btn.textContent = "Copiado"; setTimeout(() => (btn.textContent = o), 1200); });

async function load() { data = await api("/admin/providers"); render(); }

function login() {
  const inp = h("input", { type: "password", placeholder: "Chave do pool (arquivo data/key)", autofocus: true });
  const go = async () => { key = inp.value.trim(); localStorage.setItem("pool-key", key); try { await load(); } catch (e) { err.textContent = e.message; } };
  const err = h("div", { class: "msg bad" });
  inp.addEventListener("keydown", (e) => e.key === "Enter" && go());
  return h("div", { class: "card" }, h("h1", {}, "Pool de APIs"), h("p", { class: "mut" }, "Entre com a chave do pool."), inp, h("div", { class: "row", style: "margin-top:10px" }, h("button", { class: "pri", onclick: go }, "Entrar")), err);
}

function stateOf(p) {
  const s = p.state;
  if (!p.enabled) return ["", "desligado"];
  if (s.blocked) return ["bad", s.blocked];
  if (s.cooling.length >= Math.max(1, p.models.length)) return ["warn", "em descanso"];
  if (s.lastError && (!s.lastOk || s.lastOk < 1)) return ["bad", s.lastError];
  return s.ok ? ["ok", "funcionando"] : ["", "ainda não usado"];
}

function card(p, i) {
  const [cls, label] = stateOf(p), out = h("div", { class: "msg" });
  const btn = (txt, fn, c = "") => h("button", { class: c, onclick: async (e) => { e.target.disabled = true; try { await fn(); } catch (x) { out.className = "msg bad"; out.textContent = x.message; } e.target.disabled = false; } }, txt);
  const test = btn("Testar", async () => {
    const r = await api(`/admin/providers/${p.id}/test`, "POST", {});
    out.className = "msg " + (r.ok ? "ok" : "bad"); out.textContent = r.ok ? `Respondeu em ${(r.ms / 1000).toFixed(1)} s: ${r.text}` : `Falhou (${r.status || "rede"}): ${r.msg}`;
    setTimeout(load, 1500);
  });
  return h("div", { class: "card" + (p.enabled ? "" : " off") },
    h("div", { class: "row" }, h("span", { class: "dot " + cls }), h("b", {}, `${i + 1}. ${p.name}`), h("span", { class: "mut grow" }, `${label} · ${p.baseURL}`),
      btn("↑", async () => { await api(`/admin/providers/${p.id}/move`, "POST", { dir: -1 }); await load(); }), btn("↓", async () => { await api(`/admin/providers/${p.id}/move`, "POST", { dir: 1 }); await load(); }),
      test, btn("Editar", async () => form(p)), btn("Apagar", async () => { if (confirm(`Apagar "${p.name}"?`)) { await api(`/admin/providers/${p.id}`, "DELETE"); await load(); } }, "del")),
    h("div", { class: "chips" }, p.models.length ? p.models.map((m) => { const c = p.state.cooling.find((x) => x.model === m); return h("span", { class: "chip" + (c ? " cool" : ""), title: c ? `${c.reason} — volta em ${c.seconds}s` : "" }, c ? `${m} (${c.seconds}s)` : m); }) : h("span", { class: "mut" }, "nenhum modelo cadastrado")),
    h("div", { class: "mut", style: "font-size:12px;margin-top:8px" }, `chave ${p.keyMask} · ${p.rpm ? p.rpm + " chamadas/min" : "sem limite local"} · ok ${p.state.ok} / falhas ${p.state.fail} · último sucesso ${ago(p.state.lastOk)}${p.state.lastError ? " · último erro: " + p.state.lastError : ""}`),
    out);
}

function form(p) {
  const f = { name: h("input", { value: p?.name || "" }), baseURL: h("input", { value: p?.baseURL || "", placeholder: "https://bansos.gratis/v1" }),
    apiKey: h("input", { type: "password", placeholder: p ? `${p.keyMask} (deixe vazio para manter)` : "sk-...", autocomplete: "off" }),
    rpm: h("input", { type: "number", min: 0, value: p?.rpm ?? 0 }), timeoutMs: h("input", { type: "number", min: 5000, value: p?.timeoutMs ?? 120000 }) };
  const models = h("textarea", { rows: 4, placeholder: "um modelo por linha" }, (p?.models || []).join("\n"));
  const vision = h("textarea", { rows: 2, placeholder: "os que leem imagem, um por linha (opcional)" }, (p?.vision || []).join("\n"));
  const list = h("div", { class: "models", hidden: true }), msg = h("div", { class: "msg" });
  const fetchBtn = h("button", { onclick: async (e) => {
    e.target.disabled = true; msg.className = "msg"; msg.textContent = "Buscando...";
    try {
      let id = p?.id;
      if (!id || f.apiKey.value) { // precisa salvar antes para o servidor poder consultar com a chave
        const saved = await save(true); id = saved.id; p = { ...(p || {}), id };
      }
      const r = await api(`/admin/providers/${id}/models`, "POST"), cur = new Set(models.value.split("\n").map((x) => x.trim()).filter(Boolean));
      list.hidden = false; list.replaceChildren(...r.models.map((m) => { const c = h("input", { type: "checkbox", checked: cur.has(m) }); c.addEventListener("change", () => { const s = new Set(models.value.split("\n").map((x) => x.trim()).filter(Boolean)); c.checked ? s.add(m) : s.delete(m); models.value = [...s].join("\n"); }); return h("label", {}, c, m); }));
      msg.textContent = `${r.models.length} modelos encontrados. Marque os que quer usar.`;
    } catch (x) { msg.className = "msg bad"; msg.textContent = x.message; }
    e.target.disabled = false;
  } }, "Buscar modelos do provedor");
  async function save(keep) {
    const body = { name: f.name.value, baseURL: f.baseURL.value, rpm: Number(f.rpm.value), timeoutMs: Number(f.timeoutMs.value), models: models.value.split("\n"), vision: vision.value.split("\n") };
    if (f.apiKey.value) body.apiKey = f.apiKey.value;
    const saved = await api(p?.id ? `/admin/providers/${p.id}` : "/admin/providers", p?.id ? "PUT" : "POST", body);
    f.apiKey.value = ""; if (!keep) { modal.remove(); await load(); } return saved;
  }
  const modal = h("div", { class: "modal" }, h("div", { class: "box" },
    h("h1", {}, p ? "Editar provedor" : "Novo provedor"),
    h("label", {}, "Nome (aparece como nome/modelo)"), f.name, h("label", {}, "URL base (a que termina em /v1)"), f.baseURL, h("label", {}, "Chave da API"), f.apiKey,
    h("label", {}, "Modelos"), models, h("div", { style: "margin-top:8px" }, fetchBtn), list, h("label", {}, "Modelos que leem imagem (entram no pool-visao e nos pedidos com imagem)"), vision,
    h("div", { class: "row" }, h("div", { class: "grow" }, h("label", {}, "Limite por minuto (0 = sem)"), f.rpm), h("div", { class: "grow" }, h("label", {}, "Tempo limite (ms)"), f.timeoutMs)),
    msg, h("div", { class: "row", style: "margin-top:16px;justify-content:flex-end" }, h("button", { onclick: () => modal.remove() }, "Cancelar"),
      h("button", { class: "pri", onclick: async () => { try { await save(); } catch (x) { msg.className = "msg bad"; msg.textContent = x.message; } } }, "Salvar"))));
  document.body.append(modal);
}

async function logTable() {
  const { log } = await api("/admin/log");
  return h("table", {}, h("tr", {}, ["Quando", "Provedor", "Modelo", "Resultado", "Tempo"].map((t) => h("th", {}, t))),
    log.slice(0, 25).map((l) => h("tr", {}, h("td", {}, ago(l.t)), h("td", {}, l.provider), h("td", {}, l.model), h("td", { style: `color:var(--${l.ok ? "ok" : "bad"})` }, l.ok ? "ok" : `${l.status || "rede"} ${l.msg}`), h("td", {}, `${(l.ms / 1000).toFixed(1)} s`))));
}

async function render() {
  document.querySelectorAll(".modal").forEach((m) => m.remove());
  if (!key) return $app.replaceChildren(login());
  const url = `${location.origin}/v1`, fb = h("input", { type: "checkbox", checked: data.settings.fallbackAoEscolher });
  fb.addEventListener("change", () => api("/admin/settings", "PUT", { fallbackAoEscolher: fb.checked }));
  const head = h("div", { class: "card" }, h("h1", {}, "Pool de APIs"),
    h("p", { class: "mut" }, "Uma saída só: se um provedor falhar, a chamada vai para o próximo da lista (de cima para baixo)."),
    h("div", { class: "row" }, h("span", { class: "mut" }, "URL:"), h("code", {}, url), h("button", { onclick: (e) => copy(url, e.target) }, "Copiar"),
      h("span", { class: "mut" }, "Modelos:"), h("code", {}, "pool-auto"), h("code", {}, "pool-visao"), h("span", { class: "mut" }, "Chave:"), h("button", { onclick: (e) => copy(key, e.target) }, "Copiar chave")),
    h("label", { style: "display:flex;gap:8px;align-items:center;color:var(--tx)" }, fb, "Se eu escolher um modelo específico e ele falhar, usar os outros"));
  const logBox = h("div", {}, await logTable().catch(() => h("div", { class: "mut" }, "sem registros")));
  $app.replaceChildren(head, h("div", { class: "row", style: "margin-top:18px" }, h("h2", { class: "grow" }, "Provedores (ordem de prioridade)"),
    h("button", { onclick: async () => { await api("/admin/reset", "POST"); await load(); } }, "Zerar descansos"), h("button", { class: "pri", onclick: () => form() }, "+ Adicionar")),
    ...(data.providers.length ? data.providers.map(card) : [h("p", { class: "mut" }, "Nenhum provedor ainda. Clique em “Adicionar”.")]),
    h("h2", {}, "Últimas chamadas"), logBox);
}

if (key) load().catch(() => render()); else render();
setInterval(() => { if (key && !document.querySelector(".modal")) load().catch(() => {}); }, 15000);

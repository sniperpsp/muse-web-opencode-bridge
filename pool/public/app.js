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

const num = (n) => (n == null ? "—" : n >= 1e9 ? (n / 1e9).toFixed(2).replace(".", ",") + " bi" : n >= 1e6 ? (n / 1e6).toFixed(n >= 1e8 ? 0 : 1).replace(".", ",") + " mi" : n >= 1e3 ? (n / 1e3).toFixed(n >= 1e5 ? 0 : 1).replace(".", ",") + " mil" : String(n));
const stat = (label, value, hint, cls = "") => h("div", { class: "stat" }, h("div", { class: "mut" }, label), h("div", { class: "big " + cls, title: hint || "" }, value));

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
  if (s.tripped) return ["warn", `${s.tripped.reason} — volta em ${s.tripped.seconds}s`];
  if (s.cooling.length >= Math.max(1, p.models.length)) return ["warn", "em descanso"];
  if (s.lastError && (!s.lastOk || s.lastOk < 1)) return ["bad", s.lastError];
  return s.ok ? ["ok", "funcionando"] : p.state.used.calls ? ["", "sem chamadas desde o reinício"] : ["", "nunca usado"];
}

const openCards = new Set();
function card(p, i) {
  const [cls, label] = stateOf(p), out = h("div", { class: "msg" });
  const btn = (txt, fn, c = "") => h("button", { class: c, onclick: async (e) => { e.target.disabled = true; try { await fn(); } catch (x) { out.className = "msg bad"; out.textContent = x.message; } e.target.disabled = false; } }, txt);
  const test = btn("Testar", async () => {
    const r = await api(`/admin/providers/${p.id}/test`, "POST", {});
    out.className = "msg " + (r.ok ? "ok" : "bad"); out.textContent = r.ok ? `Respondeu em ${(r.ms / 1000).toFixed(1)} s: ${r.text}` : `Falhou (${r.status || "rede"}): ${r.msg}`;
    setTimeout(load, 1500);
  });
  const u = p.state.used, rem = p.state.remaining, shown = p.models.slice(0, 3), isOpen = openCards.has(p.id);
  const body = h("div", { class: "pbody", hidden: !isOpen },
    h("div", { class: "mut url" }, p.baseURL),
    h("div", { class: "chips" }, p.models.length ? p.models.map((m) => { const c = p.state.cooling.find((x) => x.model === m); return h("span", { class: "chip" + (c ? " cool" : ""), title: c ? `${c.reason} — volta em ${c.seconds}s` : "" }, c ? `${m} (${c.seconds}s)` : m); }) : h("span", { class: "mut" }, "nenhum modelo cadastrado")),
    usageRow(p),
    h("div", { class: "mut foot" }, `chave ${p.keyMask} · ${p.rpm ? p.rpm + " chamadas/min" : "sem limite local"} · ok ${p.state.ok} / falhas ${p.state.fail}${p.state.avgMs != null ? " · tempo médio " + (p.state.avgMs / 1000).toFixed(1).replace(".", ",") + " s" : ""} · último sucesso ${ago(p.state.lastOk)}${p.state.lastError ? " · último erro: " + p.state.lastError : ""}`),
    h("div", { class: "row", style: "margin-top:12px" }, btn("Apagar provedor", async () => { if (confirm(`Apagar "${p.name}"?`)) { await api(`/admin/providers/${p.id}`, "DELETE"); await load(); } }, "del")));
  const tog = h("button", { class: "ic chev" + (isOpen ? " open" : ""), title: "Mostrar detalhes", onclick: (e) => { body.hidden = !body.hidden; e.currentTarget.classList.toggle("open", !body.hidden); body.hidden ? openCards.delete(p.id) : openCards.add(p.id); } }, "›");
  return h("div", { class: "card st-" + (cls || "idle") + (p.enabled ? "" : " off") },
    h("div", { class: "phead" }, tog, h("div", { class: "pname" }, h("b", {}, `${i + 1}. ${p.name}`), h("span", { class: "pill " + (cls || "idle"), title: label }, label)),
      h("div", { class: "pmet" }, h("span", {}, h("i", {}, "Restante"), h("b", { class: rem == null ? "mut" : "ok" }, rem == null ? "—" : num(rem))), h("span", {}, h("i", {}, "Consumido"), h("b", {}, num(u.total))), h("span", {}, h("i", {}, "Chamadas"), h("b", {}, String(u.calls)))),
      h("div", { class: "row pact" }, btn("↑", async () => { await api(`/admin/providers/${p.id}/move`, "POST", { dir: -1 }); await load(); }, "ic"), btn("↓", async () => { await api(`/admin/providers/${p.id}/move`, "POST", { dir: 1 }); await load(); }, "ic"), test, btn("Editar", async () => form(p)))),
    h("div", { class: "chips mini" }, shown.map((m) => h("span", { class: "chip" }, m)), p.models.length > 3 ? h("span", { class: "chip more" }, `+${p.models.length - 3}`) : null),
    body, out);
}

function form(p) {
  const f = { name: h("input", { value: p?.name || "" }), baseURL: h("input", { value: p?.baseURL || "", placeholder: "https://bansos.gratis/v1" }),
    apiKey: h("input", { type: "password", placeholder: p ? `${p.keyMask} (deixe vazio para manter)` : "sk-...", autocomplete: "off" }),
    saldo: h("input", { type: "number", min: 0, value: p?.saldoInformado ?? "", placeholder: "ex.: 600000000 (deixe vazio se não souber)" }),
    tokensPorUsd: h("input", { type: "number", min: 1, value: p?.tokensPorUsd ?? 10000 }),
    rpm: h("input", { type: "number", min: 0, value: p?.rpm ?? 0 }), timeoutMs: h("input", { type: "number", min: 5000, value: p?.timeoutMs ?? 120000 }) };
  const models = h("textarea", { rows: 4, placeholder: "um modelo por linha" }, (p?.models || []).join("\n"));
  const vision = h("textarea", { rows: 2, placeholder: "os que leem imagem, um por linha (opcional)" }, (p?.vision || []).join("\n"));
  const list = h("div", { class: "models", hidden: true }), msg = h("div", { class: "msg" });
  const auto = h("input", { type: "checkbox", checked: !!p?.saldoAuto });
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
    const body = { name: f.name.value, baseURL: f.baseURL.value, rpm: Number(f.rpm.value), timeoutMs: Number(f.timeoutMs.value), saldoAuto: auto.checked, tokensPorUsd: Number(f.tokensPorUsd.value), models: models.value.split("\n"), vision: vision.value.split("\n") };
    if (f.apiKey.value) body.apiKey = f.apiKey.value;
    if (f.saldo.value !== "" || p?.saldoInformado != null) body.saldo = f.saldo.value === "" ? null : Number(f.saldo.value);
    const saved = await api(p?.id ? `/admin/providers/${p.id}` : "/admin/providers", p?.id ? "PUT" : "POST", body);
    f.apiKey.value = ""; if (!keep) { modal.remove(); await load(); } return saved;
  }
  const modal = h("div", { class: "modal" }, h("div", { class: "box" },
    h("h1", {}, p ? "Editar provedor" : "Novo provedor"),
    h("label", {}, "Nome (aparece como nome/modelo)"), f.name, h("label", {}, "URL base (a que termina em /v1)"), f.baseURL, h("label", {}, "Chave da API"), f.apiKey,
    h("label", {}, "Modelos"), models, h("div", { style: "margin-top:8px" }, fetchBtn), list, h("label", {}, "Modelos que leem imagem (entram no pool-visao e nos pedidos com imagem)"), vision,
    h("label", {}, "Saldo atual em tokens (o pool desconta o que passar por ele)"), f.saldo,
    h("label", { style: "display:flex;gap:8px;align-items:center;color:var(--tx)" }, auto, "Consultar o saldo no próprio provedor (serviços estilo New-API, como o bansos.gratis)"),
    h("label", {}, "Tokens por US$ (usado na conversão do saldo do provedor)"), f.tokensPorUsd,
    h("div", { class: "row" }, h("div", { class: "grow" }, h("label", {}, "Limite por minuto (0 = sem)"), f.rpm), h("div", { class: "grow" }, h("label", {}, "Tempo limite (ms)"), f.timeoutMs)),
    msg, h("div", { class: "row", style: "margin-top:16px;justify-content:flex-end" }, h("button", { onclick: () => modal.remove() }, "Cancelar"),
      h("button", { class: "pri", onclick: async () => { try { await save(); } catch (x) { msg.className = "msg bad"; msg.textContent = x.message; } } }, "Salvar"))));
  document.body.append(modal);
}

async function logTable() {
  const { log } = await api("/admin/log"), okN = log.filter((l) => l.ok).length, avg = okN ? log.filter((l) => l.ok).reduce((a, l) => a + l.ms, 0) / okN / 1000 : null;
  const sum = h("div", { class: "usage lsum" }, stat("Chamadas registradas", String(log.length), "as últimas 200, guardadas em disco"),
    stat("Taxa de sucesso", log.length ? Math.round((okN / log.length) * 100) + "%" : "—", "", log.length && okN / log.length > 0.8 ? "ok" : ""), stat("Tempo médio (sucesso)", avg == null ? "—" : avg.toFixed(1).replace(".", ",") + " s"));
  const prog = (w) => !w ? "—" : /painel/.test(w.ua) ? "Painel (Testar)" : /opencode/i.test(w.ua) ? "OpenCode" : /curl/i.test(w.ua) ? "curl" : /python/i.test(w.ua) ? "Python" : /node|undici/i.test(w.ua) ? "Node" : (w.ua || "desconhecido").split(/[\/ ]/)[0].slice(0, 18);
  const rows = log.slice(0, 60).map((l) => { const w = l.who; return h("tr", {}, h("td", { title: new Date(l.t).toLocaleString("pt-BR") }, ago(l.t)),
    h("td", { title: w ? `${w.ua}\nIP ${w.ip || "—"}\nsessão ${w.sid || "—"}\n${w.msgs} mensagens` : "" }, h("b", {}, prog(w)), w?.sid ? h("span", { class: "mut sid" }, " " + w.sid.slice(-6)) : null, w?.snip ? h("div", { class: "mut snip" }, w.snip) : null),
    h("td", {}, h("b", {}, l.provider)), h("td", { class: "mono" }, l.model, w?.tent > 1 ? h("span", { class: "mut sid", title: "foi a " + w.tent + "ª tentativa (fallback)" }, ` ↪${w.tent}`) : null),
    h("td", {}, h("span", { class: "pill " + (l.ok ? "ok" : "bad"), title: l.ok ? "" : l.msg }, l.ok ? "ok" : `erro ${l.status || "rede"}`), l.ok ? null : h("span", { class: "mut lmsg" }, " " + l.msg)), h("td", {}, `${(l.ms / 1000).toFixed(1)} s`)); });
  return h("div", {}, sum, h("div", { class: "tbl" }, h("table", {}, h("thead", {}, h("tr", {}, ["Quando", "Quem chamou", "Provedor", "Modelo", "Resultado", "Tempo"].map((t) => h("th", {}, t)))), h("tbody", {}, rows.length ? rows : h("tr", {}, h("td", { colSpan: 6, class: "mut" }, "Nenhuma chamada ainda."))))));
}

async function render() {
  document.querySelectorAll(".modal").forEach((m) => m.remove());
  if (!key) return $app.replaceChildren(login());
  const url = `${location.origin}/v1`, fb = h("input", { type: "checkbox", checked: data.settings.fallbackAoEscolher });
  fb.addEventListener("change", () => api("/admin/settings", "PUT", { fallbackAoEscolher: fb.checked }));
  const est = h("select", {}, [["ordem", "Ordem da lista (de cima para baixo)"], ["rodizio", "Rodízio entre provedores (divide a carga)"], ["rapido", "O mais rápido primeiro (tempo médio medido)"]]
    .map(([v, t]) => h("option", { value: v, selected: (data.settings.estrategia || "ordem") === v }, t)));
  est.addEventListener("change", () => api("/admin/settings", "PUT", { estrategia: est.value }).then(load));
  const head = h("div", { class: "card hero" }, h("h1", {}, "Pool de APIs"),
    h("p", { class: "mut" }, "Uma saída só: se um provedor falhar, a chamada vai para o próximo. Provedor ocupado ou com 3 falhas seguidas descansa inteiro por alguns segundos."),
    h("div", { class: "row" }, h("span", { class: "mut" }, "URL:"), h("code", {}, url), h("button", { onclick: (e) => copy(url, e.target) }, "Copiar"),
      h("span", { class: "mut" }, "Modelos:"), h("code", {}, "pool-auto"), h("code", {}, "pool-visao"), h("span", { class: "mut" }, "Chave:"), h("button", { onclick: (e) => copy(key, e.target) }, "Copiar chave")),
    h("label", { style: "display:flex;gap:8px;align-items:center;color:var(--tx)" }, fb, "Se eu escolher um modelo específico e ele falhar, usar os outros"),
    h("div", { class: "row" }, h("span", { class: "mut" }, "Estratégia do pool-auto:"), est,
      h("span", { class: "mut", style: "font-size:12px" }, "A mesma conversa continua no provedor que respondeu por último enquanto ele estiver bem.")));
  const logBox = h("div", {}, await logTable().catch(() => h("div", { class: "mut" }, "sem registros")));
  $app.replaceChildren(head, summary(), h("h2", {}, "Últimas chamadas"), logBox, h("div", { class: "row", style: "margin-top:18px" }, h("h2", { class: "grow" }, "Provedores (ordem de prioridade)"),
    h("button", { onclick: async () => { await api("/admin/reset", "POST"); await load(); } }, "Zerar descansos"), h("button", { class: "pri", onclick: () => form() }, "+ Adicionar")),
    ...(data.providers.length ? data.providers.map(card) : [h("p", { class: "mut" }, "Nenhum provedor ainda. Clique em “Adicionar”.")]),
    connect());
}

// ---- consumo e saldo ----
function usageRow(p) {
  const s = p.state, u = s.used, rem = s.remaining;
  const share = rem != null && u.total + rem > 0 ? Math.min(100, (u.total / (u.total + rem)) * 100) : null;
  const src = s.source === "provedor" ? "informado pelo provedor" : s.source === "informado" ? "saldo informado menos o que o pool mediu" : "";
  return h("div", { class: "usage" },
    stat("Restante", rem == null ? "saldo não informado" : num(rem), src, rem == null ? "mut" : "ok"),
    stat("Consumido pelo pool", num(u.total), `${u.prompt} de entrada + ${u.completion} de saída`),
    stat("Chamadas", String(u.calls), u.est ? `${u.est} com tokens estimados (o provedor não informou)` : "todas com tokens informados pelo provedor"),
    share == null ? null : h("div", { class: "bar", title: "consumido pelo pool / (consumido + restante)" }, h("div", { style: `width:${share}%` })),
    s.balanceError ? h("div", { class: "msg bad" }, `Não consegui consultar o saldo no provedor: ${s.balanceError}`) : null);
}
function summary() {
  const ps = data.providers, used = ps.reduce((a, p) => a + p.state.used.total, 0), calls = ps.reduce((a, p) => a + p.state.used.calls, 0);
  const known = ps.filter((p) => p.state.remaining != null), rem = known.reduce((a, p) => a + p.state.remaining, 0);
  return h("div", { class: "card" }, h("b", {}, "Franquia de tokens"),
    h("div", { class: "usage" }, stat("Restante (todos juntos)", known.length ? num(rem) : "—", `${known.length} de ${ps.length} provedores com saldo`, "ok"),
      stat("Consumido pelo pool", num(used), "soma de todos os provedores, desde que o pool começou a medir"), stat("Chamadas", String(calls))),
    h("div", { class: "mut", style: "font-size:12px;margin-top:8px" }, "O consumo é o que passou por este pool. Se você usa a mesma chave em outro lugar, o saldo informado pelo provedor é o mais certo. Números sem “informado pelo provedor” dependem do saldo que você digitou."));
}

// ---- usar em outras plataformas ----
function connect() {
  const base = `${location.origin}/v1`, ids = ["pool-auto", "pool-visao"], vis = new Set(["pool-visao"]), names = { "pool-auto": "POOL Auto (fallback entre as APIs)", "pool-visao": "POOL Visão (só modelos que leem imagem)" };
  for (const p of data.providers.filter((x) => x.enabled)) for (const m of p.models) { if (!ids.includes(m)) ids.push(m); names[m] = `${p.name} · ${m}`; if (p.vision.includes(m)) vis.add(m); }
  const opencode = (k) => JSON.stringify({ $schema: "https://opencode.ai/config.json", provider: { pool: { npm: "@ai-sdk/openai-compatible", name: "POOL · várias APIs com fallback",
    options: { baseURL: base, apiKey: k, timeout: 600000, headerTimeout: 600000 },
    models: Object.fromEntries(ids.map((i) => [i, { name: names[i], tool_call: true, attachment: vis.has(i), modalities: { input: vis.has(i) ? ["text", "image"] : ["text"], output: ["text"] }, limit: { context: 198000, output: 32000 } }])) } } }, null, 2);
  const generic = (k) => JSON.stringify({ baseURL: base, apiKey: k, model: "pool-auto", models: ids }, null, 2);
  const env = (k) => `OPENAI_BASE_URL=${base}\nOPENAI_API_BASE=${base}\nOPENAI_API_KEY=${k}\nOPENAI_MODEL=pool-auto`;
  const curl = (k) => `curl ${base}/chat/completions \\\n  -H "Authorization: Bearer ${k}" -H "Content-Type: application/json" \\\n  -d '{"model":"pool-auto","messages":[{"role":"user","content":"oi"}]}'`;
  const block = (title, hint, fn, file) => {
    const pre = h("pre", { class: "code" }, fn("<SUA_CHAVE>"));
    return h("div", { class: "card" }, h("div", { class: "row" }, h("b", { class: "grow" }, title),
      h("button", { onclick: (e) => copy(fn(key), e.target) }, "Copiar com a chave"), h("button", { onclick: (e) => copy(fn("<SUA_CHAVE>"), e.target) }, "Copiar sem a chave"),
      file ? h("button", { onclick: () => { const a = h("a", { href: URL.createObjectURL(new Blob([fn(key)], { type: "application/json" })), download: file }); a.click(); } }, "Baixar") : null),
      h("div", { class: "mut", style: "font-size:12px;margin:4px 0 8px" }, hint), pre);
  };
  return h("div", {}, h("h2", {}, "Usar em outras plataformas"),
    h("div", { class: "mut", style: "font-size:13px" }, "Qualquer programa que aceite uma API “compatível com OpenAI” funciona: informe a URL base, a chave e o modelo pool-auto. A lista de modelos abaixo acompanha o que está cadastrado agora."),
    block("OpenCode (opencode.jsonc)", "Junte o bloco “pool” dentro de “provider” do seu arquivo. A chave pode ser trocada por {file:caminho/da/chave}.", opencode, "opencode-pool.json"),
    block("Genérico (Cline, Continue, Cursor, Open WebUI, LibreChat...)", "URL base, chave e modelo.", generic, "pool-conexao.json"),
    block("Variáveis de ambiente", "Para ferramentas e SDKs que leem as variáveis padrão da OpenAI.", env),
    block("curl (teste rápido)", "Cole no terminal para testar.", curl));
}

if (key) load().catch(() => render()); else render();
setInterval(() => { if (key && !document.querySelector(".modal")) load().catch(() => {}); }, 15000);

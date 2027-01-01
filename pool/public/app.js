// Painel do pool. Sem innerHTML: tudo é montado com textContent (nomes e erros vêm de fora).
// Visual inspirado no OmniRoute: menu lateral, páginas com cabeçalho, cartões com ícone, provedores em grade.
const $app = document.getElementById("app");
let key = localStorage.getItem("pool-key") || "", data = { providers: [], settings: {} }, log = [];

const h = (tag, props = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") el.className = v; else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== false) el[k] = v;
  }
  for (const c of kids.flat()) if (c != null) el.append(c.nodeType ? c : document.createTextNode(c));
  return el;
};
// Ícones (traços no estilo Lucide), desenhados aqui para não depender de biblioteca.
const ICONS = {
  home: "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  server: "M4 4h16v6H4zM4 14h16v6H4zM8 7h.01M8 17h.01",
  list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
  plug: "M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0zM12 18v4",
  refresh: "M3 12a9 9 0 0 1 15.5-6.2L21 8M21 3v5h-5M21 12a9 9 0 0 1-15.5 6.2L3 16M3 21v-5h5",
  logout: "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9",
  check: "M22 11.1V12a10 10 0 1 1-5.9-9.1M22 4 12 14l-3-3",
  alert: "M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z",
  play: "M6 4l14 8-14 8z",
  plus: "M12 5v14M5 12h14",
  coins: "M8 8a6 3 0 1 0 12 0 6 3 0 1 0-12 0M8 8v4c0 1.7 2.7 3 6 3s6-1.3 6-3V8M4 12c0 1.7 2.7 3 6 3M4 12V8",
  flame: "M12 22c4 0 7-3 7-7 0-4-3-6-4-9-1 2-2 3-4 3 0-2-1-4-2-6-1 4-4 6-4 12 0 4 3 7 7 7z",
  zap: "M13 2 3 14h9l-1 8 10-12h-9z",
  clock: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 6v6l4 2",
  activity: "M22 12h-4l-3 9L9 3l-3 9H2",
  route: "M6 19a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM18 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM9 16h6a3 3 0 0 0 0-6h-1",
  power: "M12 2v10M18.4 6.6a9 9 0 1 1-12.8 0",
  key: "M15 7a4 4 0 1 1-4.9 3.9L3 18v3h3l1-1v-2h2l1.5-1.5A4 4 0 0 1 15 7zM16 8h.01",
};
const ic = (name) => {
  const ns = "http://www.w3.org/2000/svg", s = document.createElementNS(ns, "svg"), p = document.createElementNS(ns, "path");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", "i"); s.setAttribute("aria-hidden", "true");
  p.setAttribute("d", ICONS[name]); s.append(p); return s;
};

async function api(path, method = "GET", body) {
  const r = await fetch(path, { method, headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (r.status === 401) { localStorage.removeItem("pool-key"); key = ""; render(); throw new Error("Chave inválida."); }
  if (!r.ok) throw new Error(j.error?.message || `Erro ${r.status}`);
  return j;
}
const ago = (t) => { if (!t) return "nunca"; const s = Math.round((Date.now() - t) / 1000); return s < 60 ? `${s}s atrás` : s < 3600 ? `${Math.round(s / 60)} min atrás` : `${Math.round(s / 3600)} h atrás`; };
// Formato de uso escolhido no painel: OpenAI (/v1/chat/completions) ou Anthropic (/v1/messages, Claude Code).
let formato = localStorage.getItem("pool-formato") === "anthropic" ? "anthropic" : "openai";
const seletorFormato = () => {
  const s = h("select", { title: "Formato da API que o seu programa usa" }, [["openai", "OpenAI (OpenCode, Cursor…)"], ["anthropic", "Anthropic (Claude Code)"]]
    .map(([v, t]) => h("option", { value: v, selected: formato === v }, t)));
  s.addEventListener("change", () => { formato = s.value; localStorage.setItem("pool-formato", formato); render(); });
  return s;
};
const claudeCmd = (k) => `ANTHROPIC_BASE_URL=${location.origin} ANTHROPIC_AUTH_TOKEN=${k} claude --continue`;
const copy = (txt, btn) => navigator.clipboard.writeText(txt).then(() => { const o = btn.textContent; btn.textContent = "Copiado"; setTimeout(() => (btn.textContent = o), 1200); });
const num = (n) => (n == null ? "—" : n >= 1e9 ? (n / 1e9).toFixed(2).replace(".", ",") + " bi" : n >= 1e6 ? (n / 1e6).toFixed(n >= 1e8 ? 0 : 1).replace(".", ",") + " mi" : n >= 1e3 ? (n / 1e3).toFixed(n >= 1e5 ? 0 : 1).replace(".", ",") + " mil" : String(n));
// Erro dos provedores vem como JSON: mostra só a mensagem.
const errText = (m) => (/"message"\s*:\s*"([^"]+)/.exec(m || "") || [, m || ""])[1];
const secs = (ms) => (ms == null ? "—" : (ms / 1000).toFixed(1).replace(".", ",") + " s");
const stat = (icon, label, value, hint, cls = "") => h("div", { class: "stat" }, h("div", { class: "lab" }, ic(icon), label), h("div", { class: "big " + cls }, value), hint ? h("div", { class: "hint" }, hint) : null);
const page = (crumb, title, sub, ...actions) => h("div", {}, h("div", { class: "crumb" }, "Painel › ", h("b", {}, crumb)),
  h("div", { class: "phd" }, h("div", {}, h("h1", {}, title), h("p", {}, sub)), h("div", { class: "row" }, ...actions)));

// IA do próprio PC: o botão do cartão liga e desliga o modelo, não só o cadastro.
const ehLocal = (p) => p.baseURL.includes("172.17.0.1:8095");
let local = null;
async function load() {
  const [d, l] = await Promise.all([api("/admin/providers"), api("/admin/log").catch(() => ({ log: [] }))]);
  if (d.providers.some(ehLocal)) local = await api("/admin/local").catch((e) => ({ fase: "desconhecido", erro: e.message }));
  data = d; log = l.log || []; render();
}

function login() {
  const inp = h("input", { type: "password", placeholder: "Chave do pool (arquivo data/key)", autofocus: true });
  const go = async () => { key = inp.value.trim(); localStorage.setItem("pool-key", key); try { await load(); } catch (e) { err.textContent = e.message; } };
  const err = h("div", { class: "msg bad" });
  inp.addEventListener("keydown", (e) => e.key === "Enter" && go());
  return h("div", { class: "card login" }, h("div", { class: "logo" }, "P"), h("h1", {}, "Pool de APIs"), h("p", { class: "mut", style: "margin:4px 0 14px" }, "Entre com a chave do pool."), inp,
    h("div", { class: "row", style: "margin-top:12px" }, h("button", { class: "pri", onclick: go }, "Entrar")), err);
}

// ---- estado de cada provedor ----
function stateOf(p) {
  const s = p.state;
  if (ehLocal(p) && local) {
    if (local.fase === "ligando" || local.fase === "carregando") return ["warn", "ligando o modelo… leva alguns minutos"];
    if (local.fase === "desligando") return ["warn", "desligando o modelo…"];
    if (local.fase === "desligado") return ["", "modelo desligado no PC"];
    if (!p.enabled && local.fase === "ligado") return ["warn", "modelo ligado no PC, mas fora do pool"];
  }
  if (!p.enabled) return ["", "desligado"];
  if (s.blocked) return ["bad", s.blocked];
  if (s.tripped) return ["warn", `${s.tripped.reason} — volta em ${s.tripped.seconds}s`];
  if (s.cooling.length >= Math.max(1, p.models.length)) return ["warn", "em descanso"];
  if (s.lastError && (!s.lastOk || s.lastOk < 1)) return ["bad", `falhou (${s.lastError.split(":")[0]})`];
  return s.ok ? ["ok", "funcionando"] : p.state.used.calls ? ["", "sem chamadas desde o reinício"] : ["", "nunca usado"];
}
const available = (p) => p.enabled && !p.state.blocked && !p.state.tripped && p.state.cooling.length < Math.max(1, p.models.length);
// Cor do ícone de cada provedor: tirada do nome, sempre a mesma.
const tint = (name) => { let x = 0; for (const c of name) x = (x * 31 + c.charCodeAt(0)) % 360; return [`hsl(${x} 55% 22%)`, `hsl(${x} 80% 75%)`]; };
const avatar = (name) => { const [bg, fg] = tint(name); const el = h("div", { class: "av" }, name.trim().charAt(0).toUpperCase() || "?"); el.style.background = bg; el.style.color = fg; return el; };

// ---- páginas ----
const VIEWS = {
  inicio: ["home", "Visão geral", "Saúde e consumo"],
  provedores: ["server", "Provedores", "Cadastro e ordem"],
  colab: ["power", "Colab", "Ligar, desligar e créditos"],
  videos: ["play", "Vídeos", "Foto vira Reels"],
  chamadas: ["list", "Chamadas", "Últimas 200"],
  conectar: ["plug", "Conectar", "OpenCode e outros"],
};
const view = () => (VIEWS[location.hash.slice(1)] ? location.hash.slice(1) : "inicio");

function sidebar() {
  const v = view();
  return h("aside", { class: "side" },
    h("div", { class: "brand" }, h("div", { class: "logo" }, "P"), h("div", {}, h("b", {}, "Pool de APIs"), h("span", {}, `${data.providers.length} provedores`))),
    h("div", { class: "sec" }, "Painel"),
    Object.entries(VIEWS).map(([id, [icon, title, sub]]) => h("a", { class: "nav" + (v === id ? " on" : ""), href: `#${id}` }, ic(icon), h("div", {}, title, h("small", {}, sub)))),
    h("div", { class: "bottom" },
      h("button", { class: "ghost", title: "Libera na hora os provedores e modelos que estão descansando", onclick: async () => { await api("/admin/reset", "POST"); await load(); } }, ic("refresh"), "Zerar descansos"),
      h("button", { class: "ghost", onclick: () => { localStorage.removeItem("pool-key"); key = ""; render(); } }, ic("logout"), "Sair")));
}

function banner() {
  const on = data.providers.filter((p) => p.enabled), ok = on.filter(available), rest = on.length - ok.length;
  if (!on.length) return h("div", { class: "banner warn" }, ic("alert"), "Nenhum provedor ligado. Cadastre um em Provedores.");
  if (!ok.length) return h("div", { class: "banner bad" }, ic("alert"), "Nenhum provedor disponível agora: todos estão descansando ou bloqueados.");
  if (rest) return h("div", { class: "banner warn" }, ic("alert"), `${ok.length} de ${on.length} provedores disponíveis · ${rest} descansando`);
  return h("div", { class: "banner ok" }, ic("check"), `Todos os ${on.length} provedores operando`);
}

function inicio() {
  const ps = data.providers, used = ps.reduce((a, p) => a + p.state.used.total, 0), calls = ps.reduce((a, p) => a + p.state.used.calls, 0);
  const known = ps.filter((p) => p.state.remaining != null), rem = known.reduce((a, p) => a + p.state.remaining, 0);
  const okN = log.filter((l) => l.ok).length, avg = okN ? log.filter((l) => l.ok).reduce((a, l) => a + l.ms, 0) / okN : null;
  const rate = log.length ? Math.round((okN / log.length) * 100) : null, on = ps.filter((p) => p.enabled);
  const fb = h("input", { type: "checkbox", checked: data.settings.fallbackAoEscolher });
  fb.addEventListener("change", () => api("/admin/settings", "PUT", { fallbackAoEscolher: fb.checked }));
  const est = h("select", { title: "Estratégia do pool-auto" }, [["ordem", "Ordem da lista"], ["rodizio", "Rodízio entre provedores"], ["rapido", "O mais rápido primeiro"]]
    .map(([v, t]) => h("option", { value: v, selected: (data.settings.estrategia || "ordem") === v }, t)));
  est.addEventListener("change", () => api("/admin/settings", "PUT", { estrategia: est.value }).then(load));
  const anth = formato === "anthropic", url = anth ? location.origin : `${location.origin}/v1`;
  const health = on.length ? on.map((p) => { const [cls, label] = stateOf(p);
    return h("div", { class: "health" }, h("span", { class: "dot " + cls }), avatar(p.name), h("div", { class: "nm" }, h("b", {}, p.name), h("div", { title: label }, label)),
      h("span", { class: "ms", title: "tempo médio de resposta" }, secs(p.state.avgMs)), h("span", { class: "ms" }, `${p.state.ok}✓ ${p.state.fail}✗`)); })
    : h("p", { class: "mut" }, "Nenhum provedor ligado.");
  return h("div", {}, page("Visão geral", "Visão geral", "Uma saída só para várias APIs, com fallback automático."), banner(),
    h("div", { class: "stats" },
      stat("coins", "Restante", known.length ? num(rem) : "—", `${known.length} de ${ps.length} com saldo`, "ok"),
      stat("flame", "Consumido", num(used), "tokens que passaram pelo pool"),
      stat("zap", "Chamadas", String(calls), "desde que o pool mede"),
      stat("activity", "Sucesso", rate == null ? "—" : rate + "%", "nas últimas 200 chamadas", rate != null && rate >= 80 ? "ok" : "acc"),
      stat("clock", "Tempo médio", secs(avg), "das chamadas com sucesso"),
      stat("server", "Disponíveis", `${on.filter(available).length}/${on.length}`, "provedores prontos agora")),
    h("div", { class: "cols", style: "margin-top:14px" },
      h("div", { class: "card" }, h("h2", { style: "margin-top:0" }, ic("activity"), "Saúde dos provedores"), health),
      h("div", { class: "card" }, h("h2", { style: "margin-top:0" }, ic("route"), "Endpoint"),
        h("div", { class: "kv" }, h("span", { class: "mut" }, "Formato"), seletorFormato()),
        h("div", { class: "kv" }, h("span", { class: "mut" }, "URL"), h("span", { class: "row" }, h("code", {}, url), h("button", { class: "ic", onclick: (e) => copy(url, e.currentTarget) }, "Copiar"))),
        anth ? h("div", { class: "kv" }, h("span", { class: "mut" }, "Modelos"), h("span", { class: "row" }, h("code", {}, "claude-* → pool-auto")))
          : h("div", { class: "kv" }, h("span", { class: "mut" }, "Modelos"), h("span", { class: "row" }, h("code", {}, "pool-auto"), h("code", {}, "pool-visao"), h("code", {}, "pool-obliterado"))),
        anth ? h("div", { class: "kv" }, h("span", { class: "mut" }, "Claude Code"), h("button", { class: "ic", onclick: (e) => copy(claudeCmd(key), e.currentTarget) }, "Copiar comando")) : null,
        h("div", { class: "kv" }, h("span", { class: "mut" }, "Chave"), h("button", { class: "ic", onclick: (e) => copy(key, e.currentTarget) }, ic("key"), "Copiar chave")),
        h("div", { class: "kv" }, h("span", { class: "mut" }, "Estratégia"), est),
        h("label", { class: "check" }, fb, "Modelo escolhido falhou? Usar os outros"),
        h("p", { class: "faint", style: "font-size:12px;margin-top:10px" }, "Provedor ocupado ou com 3 falhas seguidas descansa inteiro por alguns segundos. Em “Rodízio”, cada chamada divide a demanda entre os provedores; em “Ordem/Mais rápido”, a conversa mantém afinidade."))));
}

const openCards = new Set();
function tile(p, i) {
  const [cls, label] = stateOf(p), out = h("div", { class: "msg" }), isOpen = openCards.has(p.id);
  const btn = (txt, fn, c = "", icon, title = "") => h("button", { class: c, title, onclick: async (e) => { const b = e.currentTarget; b.disabled = true; try { await fn(); } catch (x) { out.className = "msg bad"; out.textContent = x.message; } b.disabled = false; } }, icon ? ic(icon) : null, txt);
  const test = btn("Testar", async () => {
    const r = await api(`/admin/providers/${p.id}/test`, "POST", {});
    out.className = "msg " + (r.ok ? "ok" : "bad"); out.textContent = r.ok ? `Respondeu em ${secs(r.ms)}: ${r.text}` : `Falhou (${r.status || "rede"}): ${r.msg}`;
    setTimeout(load, 1500);
  }, "", "play");
  const liga = btn(p.enabled ? "Desligar" : "Ligar", async () => { await api(`/admin/providers/${p.id}`, "PUT", { enabled: !p.enabled }); await load(); }, p.enabled ? "" : "pri");
  // só nas IAs próprias: os outros provedores podem recusar esse campo
  const pensa = ehLocal(p) || p.semPensar || /ia\.thinkoutbox|172\.17\.0\.1/.test(p.baseURL) ? btn(p.semPensar ? "Pensar: desligado" : "Pensar: ligado", async () => { await api(`/admin/providers/${p.id}`, "PUT", { semPensar: !p.semPensar }); await load(); }, "", null, p.semPensar ? "Responde direto, mais rápido. Clique para voltar a pensar antes." : "Pensa antes de responder, melhor em tarefa difícil. Clique para responder direto.") : null;
  const mudaLocal = (rota) => async () => {
    if (!confirm(rota === "ligar" ? "Ligar o modelo no PC? Ele usa a placa de vídeo e muita RAM: deixe uns 14 GB livres antes, senão fica lento."
      : "Desligar o modelo no PC? Libera a RAM e a placa de vídeo. Conversas em andamento nele são interrompidas.")) return;
    await api(`/admin/local/${rota}`, "POST", {}); await load();
  };
  const fase = ehLocal(p) && local?.fase, mudando = ["ligando", "desligando", "carregando"].includes(fase);
  const botoes = !fase || fase === "desconhecido" ? [liga]
    : mudando ? [h("button", { disabled: true }, fase === "desligando" ? "Desligando…" : "Ligando…")]
    : fase === "desligado" ? [btn("Ligar no PC", mudaLocal("ligar"), "pri", "power")]
    : [p.enabled ? null : liga, btn("Desligar do PC", mudaLocal("desligar"), "", "power")];
  if (fase && local.erro) { out.className = "msg bad"; out.textContent = local.erro; }
  const u = p.state.used, rem = p.state.remaining;
  const body = isOpen ? h("div", { class: "tbody" },
    h("div", { class: "url" }, p.baseURL),
    h("div", { class: "chips" }, p.models.length ? p.models.map((m) => { const c = p.state.cooling.find((x) => x.model === m); return h("span", { class: "chip" + (c ? " cool" : ""), title: c ? `${c.reason} — volta em ${c.seconds}s` : "" }, c ? `${m} (${c.seconds}s)` : m); }) : h("span", { class: "mut" }, "nenhum modelo cadastrado")),
    usageRow(p),
    h("div", { class: "foot" }, `chave ${p.keyMask} · ${p.rpm ? p.rpm + " chamadas/min" : "sem limite local"} · ok ${p.state.ok} / falhas ${p.state.fail} · último sucesso ${ago(p.state.lastOk)}${p.state.lastError ? " · último erro: " + p.state.lastError : ""}`),
    h("div", { class: "row" }, btn("Apagar provedor", async () => { if (confirm(`Apagar "${p.name}"?`)) { await api(`/admin/providers/${p.id}`, "DELETE"); await load(); } }, "del"))) : null;
  const toggle = h("button", { class: "ghost", onclick: () => { isOpen ? openCards.delete(p.id) : openCards.add(p.id); render(); } }, isOpen ? "Fechar" : "Detalhes");
  return h("div", { class: "tile" + (isOpen ? " open" : "") + (p.enabled ? "" : " off") },
    h("div", { class: "thead" }, avatar(p.name),
      h("div", { class: "tname" }, h("b", {}, `${i + 1}. ${p.name}`, h("span", { class: "dot " + cls })), h("span", { class: "pill " + cls, title: label }, label)),
      h("div", { class: "row" }, btn("↑", async () => { await api(`/admin/providers/${p.id}/move`, "POST", { dir: -1 }); await load(); }, "ic", null, "Subir na ordem"), btn("↓", async () => { await api(`/admin/providers/${p.id}/move`, "POST", { dir: 1 }); await load(); }, "ic", null, "Descer na ordem"))),
    h("div", { class: "tmet" }, h("span", {}, h("i", {}, "Restante"), h("b", { class: rem == null ? "mut" : "ok" }, rem == null ? "—" : num(rem))), h("span", {}, h("i", {}, "Consumido"), h("b", {}, num(u.total))), h("span", {}, h("i", {}, "Tempo médio"), h("b", {}, secs(p.state.avgMs)))),
    h("div", { class: "chips" }, p.models.slice(0, 3).map((m) => h("span", { class: "chip" }, m)), p.models.length > 3 ? h("span", { class: "chip more" }, `+${p.models.length - 3}`) : null),
    h("div", { class: "tact" }, botoes, pensa, test, btn("Editar", async () => form(p)), toggle),
    body, out);
}

function provedores() {
  const res = h("div", { class: "msg" });
  const testAll = h("button", { onclick: async (e) => {
    const b = e.currentTarget; b.disabled = true; let ok = 0, n = 0;
    for (const p of data.providers.filter((x) => x.enabled && x.models.length)) {
      res.className = "msg"; res.textContent = `Testando ${p.name}...`;
      try { const r = await api(`/admin/providers/${p.id}/test`, "POST", {}); n++; if (r.ok) ok++; } catch { n++; }
    }
    res.className = "msg " + (ok === n ? "ok" : "bad"); res.textContent = `${ok} de ${n} provedores responderam.`; b.disabled = false; setTimeout(load, 800);
  } }, ic("play"), "Testar todos");
  const grupo = (titulo, dica, obl, vazio) => { const ps = data.providers.filter((p) => !!p.obliterado === obl);
    return [h("h2", {}, ic(obl ? "flame" : "server"), titulo, h("span", { class: "pill" }, String(ps.length))), h("p", { class: "mut" }, dica),
      h("div", { class: "grid", style: "margin-top:10px" }, ps.length ? ps.map(tile) : h("p", { class: "mut" }, vazio))]; };
  return h("div", {}, page("Provedores", "Provedores", "Ordem de prioridade: no modo “ordem da lista”, o pool tenta de cima para baixo.", testAll, h("button", { class: "pri", onclick: () => form() }, ic("plus"), "Adicionar")),
    banner(), res,
    grupo("pool-auto", "APIs normais. O pool-auto usa só estas.", false, "Nenhuma API normal. Clique em “Adicionar”."),
    grupo("pool-obliterado", "Só as APIs marcadas como obliteradas. Se uma falhar, passa para outra daqui, nunca para as normais.", true, "Nenhuma API obliterada ainda. Ao cadastrar ou editar, marque “API obliterada”."));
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
  const obl = h("input", { type: "checkbox", checked: !!p?.obliterado });
  const semPensar = h("input", { type: "checkbox", checked: !!p?.semPensar });
  const geraImg = h("input", { type: "checkbox", checked: !!p?.midia?.includes("imagem") }), geraVid = h("input", { type: "checkbox", checked: !!p?.midia?.includes("video") });
  const fetchBtn = h("button", { onclick: async (e) => {
    const b = e.currentTarget; b.disabled = true; msg.className = "msg"; msg.textContent = "Buscando...";
    try {
      let id = p?.id;
      if (!id || f.apiKey.value) { // precisa salvar antes para o servidor poder consultar com a chave
        const saved = await save(true); id = saved.id; p = { ...(p || {}), id };
      }
      const r = await api(`/admin/providers/${id}/models`, "POST"), cur = new Set(models.value.split("\n").map((x) => x.trim()).filter(Boolean));
      list.hidden = false; list.replaceChildren(...r.models.map((m) => { const c = h("input", { type: "checkbox", checked: cur.has(m) }); c.addEventListener("change", () => { const s = new Set(models.value.split("\n").map((x) => x.trim()).filter(Boolean)); c.checked ? s.add(m) : s.delete(m); models.value = [...s].join("\n"); }); return h("label", {}, c, m); }));
      msg.textContent = `${r.models.length} modelos encontrados. Marque os que quer usar.`;
    } catch (x) { msg.className = "msg bad"; msg.textContent = x.message; }
    b.disabled = false;
  } }, "Buscar modelos do provedor");
  async function save(keep) {
    const body = { name: f.name.value, baseURL: f.baseURL.value, rpm: Number(f.rpm.value), timeoutMs: Number(f.timeoutMs.value), saldoAuto: auto.checked, tokensPorUsd: Number(f.tokensPorUsd.value), models: models.value.split("\n"), vision: vision.value.split("\n"), midia: [geraImg.checked && "imagem", geraVid.checked && "video"].filter(Boolean), obliterado: obl.checked, semPensar: semPensar.checked };
    if (f.apiKey.value) body.apiKey = f.apiKey.value;
    if (f.saldo.value !== "" || p?.saldoInformado != null) body.saldo = f.saldo.value === "" ? null : Number(f.saldo.value);
    const saved = await api(p?.id ? `/admin/providers/${p.id}` : "/admin/providers", p?.id ? "PUT" : "POST", body);
    f.apiKey.value = ""; if (!keep) { modal.remove(); await load(); } return saved;
  }
  const modal = h("div", { class: "modal" }, h("div", { class: "box" },
    h("h1", {}, p ? "Editar provedor" : "Novo provedor"),
    h("label", {}, "Nome (aparece como nome/modelo)"), f.name, h("label", {}, "URL base (a que termina em /v1)"), f.baseURL, h("label", {}, "Chave da API"), f.apiKey,
    h("label", { class: "check" }, obl, "API obliterada (entra só no pool-obliterado e sai do pool-auto)"),
    h("label", { class: "check" }, semPensar, "Responder sem pensar (mais rápido; só para IA própria, e alguns modelos deixam de usar ferramentas)"),
    h("label", {}, "Modelos"), models, h("div", { style: "margin-top:8px" }, fetchBtn), list, h("label", {}, "Modelos que leem imagem (entram no pool-visao e nos pedidos com imagem)"), vision,
    h("label", {}, "Gera mídia (entra em /v1/images/generations e /v1/videos/generations, na ordem da lista)"),
    h("div", { class: "row" }, h("label", { class: "check" }, geraImg, "Gera imagem"), h("label", { class: "check" }, geraVid, "Gera vídeo")),
    h("label", {}, "Saldo atual em tokens (o pool desconta o que passar por ele)"), f.saldo,
    h("label", { class: "check" }, auto, "Consultar o saldo no próprio provedor (serviços estilo New-API, como o bansos.gratis)"),
    h("label", {}, "Tokens por US$ (usado na conversão do saldo do provedor)"), f.tokensPorUsd,
    h("div", { class: "row" }, h("div", { class: "grow" }, h("label", {}, "Limite por minuto (0 = sem)"), f.rpm), h("div", { class: "grow" }, h("label", {}, "Tempo limite (ms)"), f.timeoutMs)),
    msg, h("div", { class: "row", style: "margin-top:16px;justify-content:flex-end" }, h("button", { onclick: () => modal.remove() }, "Cancelar"),
      h("button", { class: "pri", onclick: async () => { try { await save(); } catch (x) { msg.className = "msg bad"; msg.textContent = x.message; } } }, "Salvar"))));
  document.body.append(modal);
}

function chamadas() {
  const okN = log.filter((l) => l.ok).length, avg = okN ? log.filter((l) => l.ok).reduce((a, l) => a + l.ms, 0) / okN : null;
  const rate = log.length ? Math.round((okN / log.length) * 100) : null;
  const prog = (w) => !w ? "—" : /painel/.test(w.ua) ? "Painel (Testar)" : /opencode/i.test(w.ua) ? "OpenCode" : /curl/i.test(w.ua) ? "curl" : /python/i.test(w.ua) ? "Python" : /node|undici/i.test(w.ua) ? "Node" : (w.ua || "desconhecido").split(/[\/ ]/)[0].slice(0, 18);
  const rows = log.slice(0, 120).map((l) => { const w = l.who; return h("tr", {}, h("td", { title: new Date(l.t).toLocaleString("pt-BR") }, ago(l.t)),
    h("td", { title: w ? `${w.ua}\nIP ${w.ip || "—"}\nsessão ${w.sid || "—"}\n${w.msgs} mensagens` : "" }, h("b", {}, prog(w)), w?.sid ? h("span", { class: "mut sid" }, " " + w.sid.slice(-6)) : null, w?.snip ? h("div", { class: "mut snip" }, w.snip) : null),
    h("td", {}, h("span", { class: "row", style: "flex-wrap:nowrap" }, h("b", {}, l.provider))), h("td", { class: "mono" }, l.model, w?.tent > 1 ? h("span", { class: "mut sid", title: "foi a " + w.tent + "ª tentativa (fallback)" }, ` ↪${w.tent}`) : null),
    h("td", {}, h("span", { class: "pill " + (l.ok ? "ok" : "bad"), title: l.ok ? "" : l.msg }, l.ok ? "ok" : `erro ${l.status || "rede"}`), l.ok ? null : h("span", { class: "mut lmsg" }, " " + errText(l.msg))), h("td", {}, secs(l.ms))); });
  const fails = {}; for (const l of log) if (!l.ok) fails[l.provider] = (fails[l.provider] || 0) + 1;
  const worst = Object.entries(fails).sort((a, b) => b[1] - a[1])[0];
  return h("div", {}, page("Chamadas", "Chamadas", "As últimas 200 chamadas, guardadas em disco. O pool não grava prompts nem respostas."),
    h("div", { class: "stats" }, stat("list", "Registradas", String(log.length)), stat("activity", "Sucesso", rate == null ? "—" : rate + "%", "", rate != null && rate >= 80 ? "ok" : "acc"),
      stat("clock", "Tempo médio", secs(avg), "das chamadas com sucesso"), stat("alert", "Mais falhas", worst ? worst[0] : "—", worst ? `${worst[1]} falhas` : "nenhuma falha")),
    h("div", { class: "tbl", style: "margin-top:14px" }, h("table", {}, h("thead", {}, h("tr", {}, ["Quando", "Quem chamou", "Provedor", "Modelo", "Resultado", "Tempo"].map((t) => h("th", {}, t)))),
      h("tbody", {}, rows.length ? rows : h("tr", {}, h("td", { colSpan: 6, class: "mut" }, "Nenhuma chamada ainda."))))));
}

// ---- consumo e saldo de um provedor ----
function usageRow(p) {
  const s = p.state, u = s.used, rem = s.remaining;
  const share = rem != null && u.total + rem > 0 ? Math.min(100, (u.total / (u.total + rem)) * 100) : null;
  const src = s.source === "provedor" ? "informado pelo provedor" : s.source === "informado" ? "saldo informado menos o que o pool mediu" : "";
  const bar = share == null ? null : h("div", { class: "bar", title: "consumido pelo pool / (consumido + restante)" }, h("div", {}));
  if (bar) bar.firstChild.style.width = share + "%";
  return h("div", {}, h("div", { class: "stats" },
    stat("coins", "Restante", rem == null ? "saldo não informado" : num(rem), src, rem == null ? "mut" : "ok"),
    stat("flame", "Consumido pelo pool", num(u.total), `${u.prompt} de entrada + ${u.completion} de saída`),
    stat("zap", "Chamadas", String(u.calls), u.est ? `${u.est} com tokens estimados` : "tokens informados pelo provedor")),
    bar, s.balanceError ? h("div", { class: "msg bad", style: "margin-top:8px" }, `Não consegui consultar o saldo no provedor: ${s.balanceError}`) : null);
}

// ---- máquina do Colab ----
let colab = null, colabErro = "", colabIndo = false;
async function lerColab() {
  if (colabIndo) return; // ler o saldo pode levar dezenas de segundos: nunca empilha pedidos
  colabIndo = true;
  try { colab = await api("/admin/colab"); if (!colabAcao) colabErro = ""; } catch (e) { colabErro = e.message; colabAcao = false; }
  colabIndo = false;
  const c = document.getElementById("codigo");
  if (view() === "colab" && !c?.value && !document.querySelector(".modal") && !document.activeElement?.matches("select, input")) render();
}
let colabAcao = false; // o erro mostrado veio de um botão: fica na tela até a próxima ação
async function mandaColab(rota, corpo) {
  colabErro = ""; colabAcao = false;
  try { await api(`/admin/colab/${rota}`, "POST", corpo || {}); } catch (e) { colabErro = e.message; colabAcao = true; }
  try { colab = await api("/admin/colab"); } catch (e) { colabErro ||= e.message; }
  render();
}
function paginaColab() {
  const topo = page("Colab", "Máquina do Colab", "Liga uma GPU na sua conta Google e entra sozinha no pool-obliterado."), erro = h("div", { class: "msg bad", role: "alert" }, colabErro);
  if (!colab) return h("div", {}, topo, colabErro ? erro : h("p", { class: "mut" }, "Carregando…"));
  const m = colab.maquina, c = colab.conta, min = Math.max(0, Math.round((colab.agora - m.desde) / 60)), off = m.fase === "desligado";
  const nome = { desligado: "Desligada", ligando: "Ligando…", ligado: "Ligada", desligando: "Desligando…", falha_desligar: "Não confirmou o desligamento" }[m.fase];
  const cls = { desligado: "", ligado: "ok", falha_desligar: "bad" }[m.fase] ?? "acc";
  const dica = m.fase === "ligado" ? `há ${min} min · desliga sozinha em ${m.resta} min sem uso` : m.fase === "ligando" ? `há ${min} min · etapa ${m.etapa + 1} de ${colab.etapas.length}` : (off ? "" : m.erro || m.passo) || "nenhuma máquina ligada por aqui";
  const acao = (txt, rota, pri, corpo) => h("button", { class: pri ? "pri" : "", onclick: (e) => { e.currentTarget.disabled = true; mandaColab(rota, corpo?.()); } }, txt);
  const botao = off ? acao("Ligar", "ligar", true) : acao(m.fase === "ligando" ? "Cancelar e desligar" : "Desligar", "desligar", false);
  botao.disabled = m.fase === "desligando" || (off && !c.logado);
  const n1 = (x) => x.toFixed(1).replace(".", ","), extra = (c.maquinas || 0) - (off ? 0 : 1);
  const cod = h("input", { id: "codigo", placeholder: "Código que o Google mostrar", autocomplete: "off" });
  const oc = h("select", {}, [...new Set([10, 15, 30, 60, 120, m.ocioso])].sort((a, b) => a - b).map((v) => h("option", { value: v, selected: v === m.ocioso }, `${v} minutos`)));
  oc.addEventListener("change", () => { oc.blur(); mandaColab("ocioso", { minutos: Number(oc.value) }); });
  const au = h("select", {}, [["sim", "Sim"], ["nao", "Não"]].map(([v, t]) => h("option", { value: v, selected: (v === "sim") === !!m.auto }, t)));
  au.addEventListener("change", () => { au.blur(); mandaColab("auto", { ligado: au.value === "sim" }); });
  const mod = colab.modelos.find((x) => x.id === m.modelo), mil = (n) => `${Math.round(n / 1024)} mil`;
  const escolhe = (rotulo, itens, atual, envia) => {
    const s = h("select", { style: "max-width:100%" }, itens.map(([v, t]) => h("option", { value: v, selected: v === atual }, t)));
    s.disabled = !off;
    s.addEventListener("change", () => { s.blur(); mandaColab("escolher", envia(s.value)); });
    return h("label", { style: "display:block;margin-bottom:12px" }, h("span", { class: "mut", style: "display:block;margin-bottom:4px" }, rotulo), s);
  };
  // Placa que não serve ao modelo nem aparece; trocar o modelo volta para a mais barata em que ele cabe (a primeira da lista).
  const selModelo = escolhe("Modelo da IA", colab.modelos.map((x) => [x.id, x.nome + (x.contexto.T4 ? "" : " (pede L4 ou A100)")]), m.modelo,
    (v) => ({ modelo: v, placa: Object.keys(colab.modelos.find((x) => x.id === v).contexto)[0] }));
  const selPlaca = escolhe("Placa da máquina", Object.entries(colab.placas).filter(([k]) => mod.contexto[k]), m.placa, (v) => ({ modelo: m.modelo, placa: v }));
  return h("div", {}, topo, erro,
    h("div", { class: "stats" }, stat("power", "Máquina", nome, dica, cls),
      stat("coins", "Créditos", c.saldo == null ? "—" : n1(c.saldo), c.erro || (c.logado ? "disponíveis nesta conta" : "entre na conta para ver"), c.saldo < 10 ? "bad" : "ok"),
      stat("flame", "Gastando agora", c.taxa == null ? "—" : `${c.taxa.toFixed(2).replace(".", ",")}/h`, c.taxa > 0 && c.saldo <= 0 ? "sem créditos: pode cair a qualquer momento" : c.taxa > 0 ? `dura cerca de ${Math.floor(c.saldo / c.taxa)} h nesse ritmo` : "créditos por hora")),
    m.fase === "ligando" ? h("div", { class: "card", style: "margin-top:14px" }, h("h2", { style: "margin-top:0" }, ic("power"), "Ligando a máquina"),
      h("ol", { class: "etapas" }, colab.etapas.map((t, i) => h("li", { class: i < m.etapa ? "feita" : i === m.etapa ? "atual" : "" },
        h("span", { class: "bola" }, i < m.etapa ? "✓" : String(i + 1)), h("div", {}, h("b", {}, t), i === m.etapa ? h("small", { class: "mut" }, m.passo) : null))))) : null,
    m.fase === "ligado" ? h("div", { class: "banner ok", style: "margin-top:14px" }, ic("check"), "Pronta para usar. No jcode, escolha o modelo que começa com “Colab Abliterado”.") : null,
    m.erro && off ? h("div", { class: "banner bad", style: "margin-top:14px" }, ic("alert"), m.erro) : null,
    m.aviso ? h("div", { class: "banner warn", style: "margin-top:14px" }, ic("alert"), m.aviso) : null,
    extra > 0 ? h("div", { class: "banner warn", style: "margin-top:14px" }, ic("alert"), `Há ${extra} máquina(s) ligada(s) nesta conta que não foram criadas por este painel. Se não estiver usando, encerre em colab.research.google.com, em Gerenciar sessões.`) : null,
    h("div", { class: "cols", style: "margin-top:14px" },
      h("div", { class: "card" }, h("h2", { style: "margin-top:0" }, ic("power"), "Ligar e desligar"), selModelo, selPlaca,
        h("p", { class: "faint", style: "font-size:12px;margin-bottom:12px" }, `Conversa de até ${mil(mod.contexto[m.placa])} tokens.${off ? "" : " Para trocar, desligue a máquina."}`),
        h("div", { class: "row" }, botao),
        h("div", { class: "kv", style: "margin-top:12px" }, h("span", { class: "mut" }, "Desligar sozinha sem uso por"), oc),
        h("label", { class: "kv" }, h("span", { class: "mut" }, "Ligar sozinha quando chegar pergunta"), au),
        m.auto ? h("p", { class: "faint", style: "font-size:12px;margin-top:6px" }, "Vale para o pool-obliterado e para os modelos do Colab. A primeira pergunta recebe o aviso “está ligando”: mande de novo quando ficar pronta. Cada vez que liga, gasta créditos desta conta.") : null,
        h("p", { class: "faint", style: "font-size:12px;margin-top:10px" }, "Quem desliga é este computador. Antes de desligar ou suspender o PC, clique em Desligar.")),
      h("div", { class: "card" }, h("h2", { style: "margin-top:0" }, ic("key"), "Conta Google"),
        c.logado ? [h("div", { class: "kv" }, h("span", {}, c.email || "Conta conectada"), acao("Sair da conta", "sair"))]
          : colab.login_url ? [h("p", {}, "1. ", h("a", { href: colab.login_url, target: "_blank", rel: "noopener noreferrer" }, "Abra a página do Google"), ", escolha a conta e autorize."), h("p", { style: "margin:8px 0" }, "2. Cole o código aqui:"), cod,
              h("div", { class: "row", style: "margin-top:10px" }, acao("Confirmar", "codigo", true, () => ({ codigo: cod.value })), acao("Gerar outro link", "entrar"))]
            : acao("Entrar com o Google", "entrar", true))));
}

// ---- vídeos: foto do produto -> storyboard (Codex) -> vídeo (Muse) ----
let videos = null, videosErro = "", videosVisto = "", formVideo = null;
const midias = {}; // caminho -> elemento: reaproveitado a cada desenho, para o vídeo não parar de tocar
function midia(tag, caminho, versao, props = {}) {
  const k = `${caminho}?${versao}`;
  if (!midias[k]) {
    const el = (midias[k] = h(tag, props));
    fetch(`/admin/video/${caminho}`, { headers: { Authorization: `Bearer ${key}` } }).then((r) => (r.ok ? r.blob() : Promise.reject())).then((b) => { el.src = URL.createObjectURL(b); }).catch(() => { delete midias[k]; });
  }
  return midias[k];
}
async function lerVideos() {
  try { videos = await api("/admin/video"); videosErro = ""; } catch (e) { videosErro = e.message; }
  const novo = JSON.stringify([videos?.trabalhos, videosErro, videos?.trabalhos.some((t) => t.desde && ["storyboard", "video"].includes(t.fase)) && Math.floor(videos.agora / 15)]);
  if (novo !== videosVisto && view() === "videos" && !document.activeElement?.matches(".frase")) { videosVisto = novo; render(); }
}
async function mandaVideo(rota, corpo) {
  let erro = ""; try { await api(`/admin/video/${rota}`, "POST", corpo); } catch (e) { erro = e.message; }
  document.activeElement?.blur(); videosVisto = ""; await lerVideos();
  if (erro) { videosErro = erro; render(); }
  return !erro;
}
// Diminui no navegador: vários prints cabem num envio só, e o fundo transparente vira branco.
async function encolhe(f) {
  const img = await createImageBitmap(f).catch(() => null); if (!img) return null;
  const e = Math.min(1, 1920 / Math.max(img.width, img.height)), c = h("canvas"); c.width = Math.round(img.width * e); c.height = Math.round(img.height * e);
  const x = c.getContext("2d"); x.fillStyle = "#fff"; x.fillRect(0, 0, c.width, c.height); x.drawImage(img, 0, 0, c.width, c.height);
  return c.toDataURL("image/jpeg", 0.92);
}
const campoVideo = (t, el) => h("label", { style: "display:block;margin-bottom:12px" }, h("span", { class: "mut", style: "display:block;margin-bottom:4px" }, t), el);
const seletorVoz = (v) => { const s = h("select", { style: "max-width:100%" }, videos.vozes.map(([k, n]) => h("option", { value: k }, n))); s.value = v; return s; };
const caixa = (txt, ligado) => { const c = h("input", { type: "checkbox" }); c.checked = ligado; return [c, h("label", { class: "row", style: "gap:8px;margin-bottom:12px" }, c, txt)]; };
let colaVideo = null, coladas = []; // coladas: chegaram antes de a página carregar
// recebe imagens coladas (Ctrl+V) ou arrastadas em qualquer lugar da página Vídeos
function novoVideo() {
  let fotos = [], escolhido = "apresentacao_sistema";
  const entrada = h("input", { type: "file", multiple: true, accept: "image/jpeg,image/png,image/webp" }), lista = h("div", { class: "cenas" });
  const conta = h("b");
  const mostra = () => { conta.textContent = fotos.length ? `${fotos.length} de ${videos.max_fotos} imagens.${fotos.length < videos.max_fotos ? " Pode juntar mais." : ""}` : (videos.sem_foto.includes(escolhido) ? "Neste estilo a foto é opcional." : "Nenhuma imagem ainda."); lista.replaceChildren(...fotos.map((d, i) => h("figure", { class: "envio" }, h("img", { src: d, alt: `Imagem ${i + 1}` }), h("figcaption", {}, h("span", { class: "grow" }, `${i + 1}`),
    i ? h("button", { title: "Trazer para antes", ariaLabel: `Trazer a imagem ${i + 1} para antes`, onclick: () => { [fotos[i - 1], fotos[i]] = [fotos[i], fotos[i - 1]]; mostra(); } }, "←") : null,
    h("button", { title: "Tirar", ariaLabel: `Tirar a imagem ${i + 1}`, onclick: () => { fotos.splice(i, 1); mostra(); } }, "×"))))); };
  const aviso = h("p", { class: "bad", role: "alert" });
  let vez = Promise.resolve(); // um envio por vez, para manter a ordem e o limite
  const junta = (arquivos) => (vez = vez.then(() => poe(arquivos)));
  const poe = async (arquivos) => {
    aviso.textContent = "";
    for (const f of arquivos) {
      if (fotos.length >= videos.max_fotos) { aviso.textContent = `São até ${videos.max_fotos} imagens por vídeo. As outras ficaram de fora.`; break; }
      const d = await encolhe(f); if (d) fotos.push(d); else aviso.textContent = `Não consegui abrir ${f.name}.`;
    }
    mostra();
  };
  entrada.addEventListener("change", () => { junta([...entrada.files]); entrada.value = ""; });
  colaVideo = async (arquivos) => { await junta(arquivos); form.scrollIntoView({ behavior: "smooth", block: "nearest" }); };
  const escolher = h("button", { onclick: () => entrada.click() }, "Escolher imagens"); entrada.hidden = true;
  const area = h("div", { class: "solta" }, h("p", {}, "Cole com ", h("b", {}, "Ctrl+V"), ", arraste para cá ou"), escolher, entrada, conta);
  const nomeEscolhido = h("b"), oque = h("p", { class: "mut", style: "margin:4px 0 14px" }), voz = seletorVoz("simpatica"), [musica, campoMusica] = caixa("Música de fundo", true);
  const formato = h("select", { style: "max-width:100%" }, videos.formatos.map((f) => h("option", { value: f }, { "4:5": "4:5 (feed do Instagram)", "1:1": "1:1 (quadrado)", "9:16": "9:16 (Stories)", "16:9": "16:9 (deitado)" }[f])));
  const campoFormato = campoVideo("Formato da imagem", formato), campoVoz = campoVideo("Narração (com legenda)", voz);
  const pedido = h("textarea", { rows: 3, maxLength: 600, placeholder: "Opcional. Ex.: fale que o sistema economiza tempo; clima leve, público jovem" });
  const cartoes = {};
  const escolhe = (id) => {
    escolhido = id; const img = id in videos.imagens;
    for (const [k, c] of Object.entries(cartoes)) { c.classList.toggle("on", k === id); c.ariaPressed = String(k === id); }
    nomeEscolhido.textContent = videos.estilos[id] || videos.imagens[id]; oque.textContent = videos.explica[id];
    campoFormato.hidden = !img; campoVoz.hidden = campoMusica.hidden = img; botao.textContent = img ? "Criar imagens" : "Criar cenas e roteiro"; mostra();
  };
  const grade = (o) => h("div", { class: "estilos" }, Object.entries(o).map(([id, nome]) => (cartoes[id] = h("button", { class: "estilo", onclick: () => { escolhe(id); form.scrollIntoView({ behavior: "smooth", block: "nearest" }); } },
    h("img", { src: `/exemplos/${id}.jpg`, alt: "", loading: "lazy" }), h("b", {}, nome), h("span", { class: "mut" }, videos.explica[id])))));
  const botao = h("button", { class: "pri", onclick: async () => {
    if (!fotos.length && !videos.sem_foto.includes(escolhido)) { aviso.textContent = "Escolha ao menos uma foto ou print."; return; }
    botao.disabled = true;
    if (await mandaVideo("criar", { fotos, estilo: escolhido, formato: formato.value, pedido: pedido.value, voz: voz.value, musica: musica.checked })) { formVideo = null; render(); }
    botao.disabled = false;
  } });
  const form = h("div", { class: "card" }, h("h2", { style: "margin-top:0" }, ic("plus"), "2. Mande as imagens"), h("div", {}, "Estilo: ", nomeEscolhido), oque,
    h("p", { class: "mut", style: "margin-bottom:4px" }, `Fotos do produto ou prints do sistema, na ordem em que devem aparecer (até ${videos.max_fotos})`), area, lista, aviso, campoVideo("O que você quer", pedido), campoVoz, campoMusica, campoFormato, botao,
    h("p", { class: "faint", style: "font-size:12px;margin-top:10px" }, "Use prints com dados de exemplo, sem nome ou telefone de cliente. As cenas usam o limite do seu plano do Codex, o clipe sai pelo Muse e a narração usa o crédito da Modal."));
  const tudo = h("div", {}, h("div", { class: "card", style: "margin-bottom:14px" }, h("h2", { style: "margin-top:0" }, "1. Escolha o estilo"), h("h3", {}, "Vídeo"), grade(videos.estilos), h("h3", {}, "Só imagem"), grade(videos.imagens)), form);
  escolhe(escolhido);
  if (coladas.length) junta(coladas.splice(0));
  return tudo;
}
let imagemAberta = {}; // trabalho -> número da imagem escolhida
function cartaoVideo(t) {
  if (t.so_imagem) return cartaoImagem(t);
  const indo = ["storyboard", "video", "frase"].includes(t.fase), min = Math.max(0, Math.floor((videos.agora - t.desde) / 60)), ocupado = videos.trabalhos.some((x) => ["storyboard", "video", "frase"].includes(x.fase));
  const fase = { storyboard: `Codex criando as cenas… há ${min} min (leva de 3 a 5)`, storyboard_pronto: "Cenas prontas. Confira as imagens e o texto da narração antes de gerar o vídeo.", video: `Muse gerando o vídeo… há ${min} min (leva de 1 a 6)`, frase: "Montando: narração, legenda, telas e música… (1 a 3 min)", pronto: "Pronto", erro: t.erro }[t.fase];
  const acao = (txt, rota, pri, corpo) => { const b = h("button", { class: pri ? "pri" : "", onclick: () => { b.disabled = true; mandaVideo(rota, { id: t.id, ...corpo?.() }); } }, txt); b.disabled = ocupado; return b; };
  const frase = h("input", { class: "frase", value: t.frase, maxLength: 88, placeholder: "Frase no final (vazio = sem frase)" });
  const tem = t.quadros.length > 0, v = t.desde, prints = t.telas?.length || 0, fotos = Array.from({ length: t.fotos ?? 1 }, (_, i) => `produto${i ? `-${i + 1}` : ""}.jpg`);
  const partes = t.narracao?.length ? t.narracao : Array(prints + 2).fill(""), voz = seletorVoz(t.voz || ""), [musica, campoMusica] = caixa("Música de fundo", t.musica !== false);
  const falas = partes.map((x) => h("textarea", { class: "frase", rows: 2, maxLength: 260, value: x }));
  const textos = () => ({ frase: frase.value, narracao: falas.map((x) => x.value), voz: voz.value, musica: musica.checked });
  const roteiro = tem ? h("details", { open: t.fase === "storyboard_pronto" }, h("summary", { class: "mut" }, "Narração, frase e música"), h("div", { style: "margin-top:10px" },
    falas.map((x, i) => campoVideo(i === 0 ? "Fala das cenas" : i === falas.length - 1 ? "Fala do final" : `Fala do print ${i}`, x)), campoVideo("Frase escrita no final", frase), campoVideo("Voz", voz), campoMusica)) : null;
  return h("div", { class: "card", style: "margin-top:14px" },
    h("div", { class: "row" }, h("b", { class: "grow" }, t.titulo || videos.estilos[t.estilo]), h("span", { class: "mut", style: "font-size:12px" }, new Date(t.criado * 1000).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }))),
    h("p", { class: t.fase === "erro" ? "bad" : indo ? "acc" : "mut", role: "status", style: "margin:4px 0 10px" }, fase),
    h("div", { class: "cenas" }, fotos.map((f) => midia("img", `${t.id}/${f}`, "", { alt: "Imagem enviada" })),
      tem ? [...t.quadros, { cena: "Quadro final" }].map((q, i) => midia("img", `${t.id}/quadro-${i + 1}.png`, t.versao, { alt: q.cena, title: q.cena })) : null),
    tem ? h("details", {}, h("summary", { class: "mut" }, "Ver o roteiro"), h("ol", {}, t.quadros.map((q) => h("li", {}, q.cena, " ", h("span", { class: "mut" }, q.movimento))))) : null,
    t.tem_video && t.fase !== "frase" ? [midia("video", `${t.id}/video.mp4`, v, { controls: true, playsInline: true, class: "filme" }),
      t.aviso ? h("p", { class: "bad", role: "status", style: "margin-bottom:10px" }, t.aviso) : null] : null,
    roteiro,
    h("div", { class: "row" },
      t.tem_video && t.fase !== "frase" ? h("button", { class: "pri", onclick: () => { const el = midia("video", `${t.id}/video.mp4`, v); if (el.src) h("a", { href: el.src, download: `video-${t.id}.mp4` }).click(); } }, "Baixar vídeo") : null,
      t.tem_video ? acao("Montar de novo com esses textos", "frase", false, textos) : null,
      tem ? acao(t.tem_video ? "Gerar outro clipe no Muse" : "Gerar vídeo", "video", !t.tem_video, textos) : null,
      acao("Refazer as cenas", "refazer")));
}
function cartaoImagem(t) {
  const indo = t.fase === "storyboard", ocupado = videos.trabalhos.some((x) => ["storyboard", "video", "frase"].includes(x.fase)), n = Math.min(imagemAberta[t.id] || t.quadros.length, t.quadros.length);
  const fase = indo ? `Codex criando as imagens… há ${Math.max(0, Math.floor((videos.agora - t.desde) / 60))} min (cerca de 1 min por imagem)` : t.fase === "erro" ? t.erro : "Clique numa imagem para ver grande, baixar ou mudar uma parte.";
  const foto = (i) => midia("img", `${t.id}/quadro-${i}.png`, t.versao, { alt: t.quadros[i - 1].cena, title: t.quadros[i - 1].cena });
  const muda = h("input", { class: "frase", maxLength: 600, placeholder: "Ex.: troque só o fundo por uma parede azul" });
  const acao = (txt, rota, corpo) => { const b = h("button", { onclick: () => { b.disabled = true; delete imagemAberta[t.id]; mandaVideo(rota, { id: t.id, ...corpo?.() }); } }, txt); b.disabled = ocupado; return b; };
  return h("div", { class: "card", style: "margin-top:14px" },
    h("div", { class: "row" }, h("b", { class: "grow" }, t.titulo || videos.imagens[t.estilo]), h("span", { class: "mut", style: "font-size:12px" }, new Date(t.criado * 1000).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }))),
    h("p", { class: t.fase === "erro" ? "bad" : indo ? "acc" : "mut", role: "status", style: "margin:4px 0 10px" }, fase),
    h("div", { class: "cenas" }, t.fotos === 0 ? null : midia("img", `${t.id}/produto.jpg`, "", { alt: "Foto enviada" }),
      t.quadros.map((_, i) => h("button", { class: "foto" + (i + 1 === n ? " on" : ""), "ariaPressed": String(i + 1 === n), onclick: () => { imagemAberta[t.id] = i + 1; render(); } }, foto(i + 1)))),
    n ? [h("div", { class: "grande" }, midia("img", `${t.id}/quadro-${n}.png`, `${t.versao}g`, { alt: t.quadros[n - 1].cena })), h("p", { class: "mut", style: "font-size:13px;margin-bottom:10px" }, t.quadros[n - 1].cena),
      h("div", { class: "row", style: "margin-bottom:10px" }, h("div", { class: "grow" }, muda), acao("Mudar só isso", "mudar", () => ({ n, pedido: muda.value })))] : null,
    h("div", { class: "row" }, n ? h("button", { class: "pri", onclick: () => { const el = foto(n); if (el.src) h("a", { href: el.src, download: `imagem-${t.id}-${n}.png` }).click(); } }, "Baixar imagem") : null, acao("Refazer tudo", "refazer")));
}
// Aprendizados: o que o dono corrigiu entra em todos os próximos pedidos ao Codex.
function aprendizados() {
  const novo = h("input", { class: "frase", maxLength: 200, placeholder: "Ex.: mostre o produto logo no primeiro segundo", ariaLabel: "O que melhorar nos próximos" });
  const guarda = async () => { if (novo.value.trim() && await mandaVideo("licao", { texto: novo.value })) formLicao = null, render(); };
  novo.addEventListener("keydown", (e) => { if (e.key === "Enter") guarda(); });
  return h("div", { class: "card", style: "margin-top:14px" }, h("h2", { style: "margin-top:0" }, "O que melhorar nos próximos"),
    h("p", { class: "mut", style: "margin-bottom:10px" }, "Não gostou de algo? Escreva aqui. O Codex segue isso em todos os próximos vídeos e imagens."),
    h("div", { class: "row" }, h("div", { class: "grow" }, novo), h("button", { onclick: guarda }, "Guardar")),
    videos.licoes.length ? h("ul", { style: "margin:10px 0 0;padding-left:18px" }, videos.licoes.map((x) => h("li", { style: "margin-bottom:6px" }, x, " ", h("button", { title: "Apagar", ariaLabel: `Apagar: ${x}`, onclick: async () => { if (await mandaVideo("licao", { texto: x, apagar: true })) formLicao = null, render(); } }, "×")))) : null);
}
let formLicao = null;
function paginaVideos() {
  const topo = page("Vídeos", "Vídeos e imagens", "Escolha o estilo e mande as fotos ou os prints. O Codex cria as cenas e o texto, você confere, o Muse anima e o vídeo sai com narração, legenda e música."), erro = h("div", { class: "msg bad", role: "alert" }, videosErro);
  if (!videos) return h("div", {}, topo, videosErro ? erro : h("p", { class: "mut" }, "Carregando…"));
  return h("div", {}, topo, erro, (formVideo ||= novoVideo()), (formLicao ||= aprendizados()), videos.trabalhos.map(cartaoVideo));
}

// ---- usar em outras plataformas ----
function conectar() {
  const base = `${location.origin}/v1`, ids = ["pool-auto", "pool-visao", "pool-obliterado"], vis = new Set(["pool-visao"]), names = { "pool-auto": "POOL Auto (fallback entre as APIs)", "pool-visao": "POOL Visão (só modelos que leem imagem)", "pool-obliterado": "POOL Obliterado (só APIs obliteradas)" };
  for (const p of data.providers.filter((x) => x.enabled)) for (const m of p.models) { if (!ids.includes(m)) ids.push(m); names[m] = `${p.name} · ${m}`; if (p.vision.includes(m)) { vis.add(m); if (p.obliterado) vis.add("pool-obliterado"); } }
  const opencode = (k) => JSON.stringify({ $schema: "https://opencode.ai/config.json", provider: { pool: { npm: "@ai-sdk/openai-compatible", name: "POOL · várias APIs com fallback",
    options: { baseURL: base, apiKey: k, timeout: 600000, headerTimeout: 600000 },
    models: Object.fromEntries(ids.map((i) => [i, { name: names[i], tool_call: true, attachment: vis.has(i), modalities: { input: vis.has(i) ? ["text", "image"] : ["text"], output: ["text"] }, limit: { context: 198000, output: 32000 } }])) } } }, null, 2);
  const generic = (k) => JSON.stringify({ baseURL: base, apiKey: k, model: "pool-auto", models: ids }, null, 2);
  const env = (k) => `OPENAI_BASE_URL=${base}\nOPENAI_API_BASE=${base}\nOPENAI_API_KEY=${k}\nOPENAI_MODEL=pool-auto`;
  const curl = (k) => `curl ${base}/chat/completions \\\n  -H "Authorization: Bearer ${k}" -H "Content-Type: application/json" \\\n  -d '{"model":"pool-auto","messages":[{"role":"user","content":"oi"}]}'`;
  const block = (title, hint, fn, file) => h("div", { class: "card block" }, h("div", { class: "row" }, h("b", { class: "grow" }, title),
      h("button", { onclick: (e) => copy(fn(key), e.currentTarget) }, "Copiar com a chave"), h("button", { onclick: (e) => copy(fn("<SUA_CHAVE>"), e.currentTarget) }, "Copiar sem a chave"),
      file ? h("button", { onclick: () => { const a = h("a", { href: URL.createObjectURL(new Blob([fn(key)], { type: "application/json" })), download: file }); a.click(); } }, "Baixar") : null),
    h("div", { class: "mut", style: "font-size:12px;margin:4px 0 10px" }, hint), h("pre", { class: "code" }, fn("<SUA_CHAVE>")));
  const topo = h("div", { class: "card row", style: "margin-bottom:14px" }, h("b", { class: "grow" }, "Formato da API do seu programa"), seletorFormato());
  if (formato === "anthropic") {
    const o = location.origin;
    const envA = (k) => `export ANTHROPIC_BASE_URL=${o}\nexport ANTHROPIC_AUTH_TOKEN=${k}\n# opcional: fixar um modelo do pool\n# export ANTHROPIC_MODEL=provedor/modelo`;
    const curlA = (k) => `curl ${o}/v1/messages \\\n  -H "x-api-key: ${k}" -H "Content-Type: application/json" \\\n  -d '{"model":"pool-auto","max_tokens":100,"messages":[{"role":"user","content":"oi"}]}'`;
    return h("div", {}, page("Conectar", "Conectar", "Formato Anthropic (/v1/messages): Claude Code e SDKs da Anthropic. Sem /v1 no fim da URL; modelos claude-* viram pool-auto."), topo,
      block("Claude Code (retomar a conversa pelo pool)", "Cole no terminal. Volte para a assinatura abrindo o claude sem essas variáveis.", claudeCmd),
      block("Variáveis de ambiente", "Para o Claude Code e SDKs da Anthropic.", envA),
      block("curl (teste rápido)", "Cole no terminal para testar.", curlA));
  }
  return h("div", {}, page("Conectar", "Conectar", "Qualquer programa que aceite uma API compatível com OpenAI: URL base, chave e o modelo pool-auto."), topo,
    block("OpenCode (opencode.jsonc)", "Junte o bloco “pool” dentro de “provider” do seu arquivo. A chave pode ser trocada por {file:caminho/da/chave}.", opencode, "opencode-pool.json"),
    block("Genérico (Cline, Continue, Cursor, Open WebUI, LibreChat...)", "URL base, chave e modelo.", generic, "pool-conexao.json"),
    block("Variáveis de ambiente", "Para ferramentas e SDKs que leem as variáveis padrão da OpenAI.", env),
    block("curl (teste rápido)", "Cole no terminal para testar.", curl));
}

function render() {
  document.querySelectorAll(".modal").forEach((m) => m.remove());
  if (!key) return $app.replaceChildren(login());
  const pages = { inicio, provedores, colab: paginaColab, videos: paginaVideos, chamadas, conectar };
  $app.replaceChildren(h("div", { class: "shell" }, sidebar(), h("main", { class: "content" }, pages[view()]())));
}

const imagensDe = (d) => [...(d?.files || [])].filter((f) => f.type.startsWith("image/"));
const recebeImagens = (a) => { if (colaVideo) colaVideo(a); else coladas.push(...a); };
document.addEventListener("paste", (e) => { const a = imagensDe(e.clipboardData); if (a.length && key && view() === "videos") { e.preventDefault(); recebeImagens(a); } });
document.addEventListener("dragover", (e) => { if (view() === "videos" && e.dataTransfer?.types.includes("Files")) e.preventDefault(); });
document.addEventListener("drop", (e) => { if (view() !== "videos" || !e.dataTransfer?.files.length) return; e.preventDefault(); if (key) recebeImagens(imagensDe(e.dataTransfer)); });
window.addEventListener("hashchange", () => { render(); if (view() === "colab") lerColab(); if (view() === "videos") lerVideos(); });
setInterval(() => { if (key && view() === "videos" && !document.hidden) lerVideos(); }, 4000);
setInterval(() => { if (key && view() === "colab" && !document.hidden) lerColab(); }, 4000);
setInterval(() => { if (key && view() !== "colab" && view() !== "videos" && ["ligando", "desligando", "carregando"].includes(local?.fase) && !document.querySelector(".modal")) load().catch(() => {}); }, 4000);
if (key) load().catch(() => render()); else render();
setInterval(() => { if (key && view() !== "colab" && view() !== "videos" && !document.querySelector(".modal") && !document.activeElement?.matches("select, input")) load().catch(() => {}); }, 15000);

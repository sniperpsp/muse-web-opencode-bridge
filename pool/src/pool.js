import http from "node:http";
import https from "node:https";
// Núcleo: escolhe o próximo provedor/modelo, chama e, se falhar, passa para o seguinte.
// Falhas viram "descanso" (cooldown) para não bater de novo num provedor que acabou de cair.
const dec = new TextDecoder();
// Remove o raciocínio <think>...</think> que alguns provedores misturam ao texto. Aceita tags partidas entre chunks.
export class ThinkFilter {
  constructor() { this.inThink = false; this.carry = ""; this.trim = false; }
  feed(s, last = false) {
    s = this.carry + s; this.carry = ""; let out = "";
    for (;;) {
      const tag = this.inThink ? "</think>" : "<think>", i = s.indexOf(tag);
      if (i >= 0) { if (!this.inThink) out += s.slice(0, i); s = s.slice(i + tag.length); if (this.inThink) this.trim = true; this.inThink = !this.inThink; continue; }
      let k = 0; if (!last) for (let n = Math.min(tag.length - 1, s.length); n > 0; n--) if (tag.startsWith(s.slice(-n))) { k = n; break; }
      this.carry = s.slice(s.length - k); if (!this.inThink) out += s.slice(0, s.length - k);
      break;
    }
    if (this.trim && out) { out = out.replace(/^\s+/, ""); if (out) this.trim = false; }
    return out;
  }
}
export const stripThink = (t) => new ThinkFilter().feed(t, true);

// Pega o último objeto "usage" no final de um stream SSE (só existe se o cliente pediu include_usage).
function lastUsage(tail) {
  let u = null;
  for (const m of String(tail).matchAll(/"usage"\s*:\s*(\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\})/g)) { try { u = JSON.parse(m[1]); } catch {} }
  return u;
}
// 503 de "ocupado/fila cheia" é do provedor inteiro, não do modelo: trocar de modelo no mesmo provedor não adianta.
const BUSY = /busy|queue|overload|capacity|temporarily unavailable|admission|try again later/i;
const STICKY_MS = 30 * 60000;
// Modelo que não lê imagem: imagens viram o texto "[imagem]" (evita recusa e corpo gigante com prints antigos).
export function semImagem(body, ve) {
  if (ve || !body.messages?.some((m) => Array.isArray(m.content) && m.content.some((c) => c?.type === "image_url"))) return body;
  return { ...body, messages: body.messages.map((m) => !Array.isArray(m.content) ? m
    : { ...m, content: m.content.map((c) => (c?.type === "image_url" ? { type: "text", text: "[imagem]" } : c)) }) };
}
export const AUTO = ["pool-auto", "pool-visao", "pool-obliterado"];
const COLAB = "Colab Abliterado"; // nome que colab/painel.py usa ao cadastrar a máquina
export const STRATEGIES = ["ordem", "rodizio", "rapido"];
const retryMs = (h) => { const n = Number(h); return Number.isFinite(n) && n > 0 ? Math.min(n * 1000, 600000) : 0; };

export class Pool {
  constructor(store, { fetchImpl = fetch, now = () => Date.now() } = {}) {
    Object.assign(this, { store, fetchImpl, now });
    this.cool = new Map();     // "id|modelo" -> {until, reason, fails}
    this.blocked = new Map();  // id -> {until, reason}   (chave recusada)
    this.hits = new Map();     // id -> [timestamps] (limite local por minuto)
    this.stats = new Map();    // id -> {ok, fail, lastOk, lastError, lastMs}
    this.log = store.log;      // mesmo array do Store (persistido em data/log.json)
    this.bal = new Map();      // id -> saldo consultado no provedor {at, usd, tokens}
    this.trip = new Map();     // id -> {until, reason, n}   disjuntor do provedor inteiro (ocupado ou falhas seguidas)
    this.sticky = new Map();   // sessão -> {id, model, t}   a conversa fica no provedor que respondeu
    this.lat = new Map();      // "id|modelo" -> tempo médio (ms) até a resposta/primeiro pedaço
    this.rr = {};              // vez do rodízio, uma por grupo
  }
  // Dois grupos que nunca se misturam: normais (pool-auto/pool-visao) e obliteradas (pool-obliterado).
  pairs(obliterado) {
    return this.store.providers.filter((p) => p.enabled && (obliterado === undefined || !!p.obliterado === obliterado))
      .flatMap((p) => p.models.map((model) => ({ p, model })));
  }
  // Pedido com imagem, ou modelo "pool-visao": só vão modelos marcados como "lê imagem".
  // Se nenhum estiver marcado/ligado, usa todos (melhor tentar do que recusar).
  order(requested, body) {
    // Modelo escolhido pelo nome: o fallback fica no grupo dele. Mesmo nome nos dois grupos: vale o normal (use provedor/modelo para o outro).
    const pediu = (x) => requested === `${x.p.name}/${x.model}` || requested === x.model;
    const obl = requested === "pool-obliterado" || (!this.pairs(false).some(pediu) && this.pairs(true).some(pediu));
    let all = this.pairs(obl);
    // Só a última mensagem do usuário conta: print antigo no histórico (comum no Claude Code) não pode prender o pedido nos modelos de visão.
    const ultima = [...(body?.messages || [])].reverse().find((m) => m?.role === "user");
    const temImagem = Array.isArray(ultima?.content) && ultima.content.some((c) => c?.type === "image_url" || c?.type === "image");
    if (requested === "pool-visao" || temImagem) {
      // Quem lê imagem vai primeiro; os outros ficam de reserva (recebem "[imagem]" no lugar, ver semImagem).
      const v = all.filter((x) => x.p.vision?.includes(x.model));
      if (v.length) all = requested === "pool-visao" ? v : [...v, ...all.filter((x) => !v.includes(x))];
    }
    if (!requested || AUTO.includes(requested)) return this.arrange(all);
    const hit = all.filter(pediu);
    if (!hit.length) return all;
    return this.store.settings.fallbackAoEscolher ? [...hit, ...all.filter((x) => !hit.includes(x))] : hit;
  }
  // Estratégia do pool-auto/pool-visao: ordem do painel, rodízio entre provedores, ou o mais rápido primeiro.
  arrange(all) {
    const st = this.store.settings.estrategia;
    if (st === "rapido") return [...all].sort((a, b) => (this.lat.get(`${a.p.id}|${a.model}`) ?? 0) - (this.lat.get(`${b.p.id}|${b.model}`) ?? 0));
    if (st !== "rodizio") return all;
    const ids = [...new Set(all.map((x) => x.p.id))]; if (ids.length < 2) return all;
    const g = all[0].p.obliterado ? "obl" : "auto", k = (this.rr[g] = (this.rr[g] ?? -1) + 1) % ids.length, rot = [...ids.slice(k), ...ids.slice(0, k)];
    return rot.flatMap((id) => all.filter((x) => x.p.id === id));
  }
  // Devolve o motivo de estar indisponível, ou null se está livre.
  busy(p, model) {
    const t = this.now();
    const b = this.blocked.get(p.id); if (b && b.until > t) return b.reason;
    const tr = this.trip.get(p.id); if (tr && tr.until > t) return tr.reason;
    const c = this.cool.get(`${p.id}|${model}`); if (c && c.until > t) return c.reason;
    if (p.rpm > 0) {
      const h = (this.hits.get(p.id) || []).filter((x) => t - x < 60000);
      this.hits.set(p.id, h);
      if (h.length >= p.rpm) return "limite local de chamadas por minuto";
    }
    return null;
  }
  stat(p) { if (!this.stats.has(p.id)) this.stats.set(p.id, { ok: 0, fail: 0 }); return this.stats.get(p.id); }
  markOk(p, model, ms, ctx) {
    const key = `${p.id}|${model}`, l = this.lat.get(key);
    this.cool.delete(key); this.trip.delete(p.id); this.stat(p).streak = 0;
    this.lat.set(key, l == null ? ms : Math.round(l * 0.7 + ms * 0.3));
    Object.assign(this.stat(p), { lastOk: this.now(), lastMs: ms }); this.stat(p).ok++;
    this.record(p, model, true, 200, ms, "", ctx);
  }
  markFail(p, model, e, ms, ctx) {
    const t = this.now(), key = `${p.id}|${model}`, s = e.status;
    const st = this.stat(p); st.fail++; st.lastError = `${s || "rede"}: ${e.msg}`.slice(0, 160);
    const busy = (s === 503 || s === 529) && BUSY.test(e.msg || "");
    if (s !== 400 && s !== 422 && s !== 404) st.streak = (st.streak || 0) + 1;
    // Disjuntor: provedor ocupado, ou 3 falhas seguidas em qualquer modelo dele -> o provedor inteiro descansa 15 s, 30 s, 60 s... até 2 min.
    if (busy || st.streak >= 3) {
      const n = (this.trip.get(p.id)?.n || 0) + 1;
      this.trip.set(p.id, { until: t + Math.min(15000 * 2 ** (n - 1), 120000), reason: busy ? `provedor ocupado (${s})` : `${st.streak} falhas seguidas`, n });
    }
    if (busy) { /* o modelo não tem culpa: não entra em descanso próprio */ }
    else if (s === 401) this.blocked.set(p.id, { until: t + 600000, reason: "chave recusada (401)" });
    else if (s === 402 || s === 403) this.cool.set(key, { until: t + 600000, reason: `sem acesso/saldo (${s})`, fails: 1 });
    else if (s === 429) this.cool.set(key, { until: t + (retryMs(e.retryAfter) || 30000), reason: "limite do provedor (429)", fails: 1 });
    else if (s === 404) this.cool.set(key, { until: t + 300000, reason: "modelo não encontrado (404)", fails: 1 });
    else if (s !== 400 && s !== 422) { // 5xx, rede, tempo esgotado: espera cresce 20s, 40s, 80s... até 5 min
      const fails = (this.cool.get(key)?.fails || 0) + 1;
      this.cool.set(key, { until: t + Math.min(20000 * 2 ** (fails - 1), 300000), reason: `instável (${s || "rede"})`, fails });
    }
    this.record(p, model, false, s, ms, e.msg, ctx);
  }
  // Conta tokens: usa o "usage" que o provedor devolve; se não vier, estima (4 caracteres ~ 1 token) e marca como estimado.
  account(p, model, usage, inChars, outChars) {
    const u = (this.store.usage[p.id] ||= { prompt: 0, completion: 0, total: 0, calls: 0, est: 0, byModel: {}, since: this.now() });
    let pt, ct, est = false;
    if (usage && (usage.total_tokens || usage.prompt_tokens)) { pt = Number(usage.prompt_tokens) || 0; ct = Number(usage.completion_tokens) || Math.max(0, (Number(usage.total_tokens) || 0) - pt); }
    else { pt = Math.ceil(inChars / 4); ct = Math.ceil(outChars / 4); est = true; }
    u.prompt += pt; u.completion += ct; u.total += pt + ct; u.calls++; if (est) u.est++;
    const m = (u.byModel[model] ||= { total: 0, calls: 0 }); m.total += pt + ct; m.calls++;
    this.store.saveUsage();
  }
  // Saldo informado pelo próprio provedor (estilo New-API: /dashboard/billing/subscription, em US$ x tokens por US$).
  async refreshBalance(p) {
    if (!p.saldoAuto) return;
    const t = this.now(), c = this.bal.get(p.id);
    if (c && t - c.at < 60000) return;
    this.bal.set(p.id, { ...c, at: t });
    try {
      const res = await this.fetchImpl(`${p.baseURL.replace(/\/+$/, "")}/dashboard/billing/subscription`, { headers: { Authorization: `Bearer ${p.apiKey}` }, signal: AbortSignal.timeout(15000) });
      const j = await res.json(), usd = Number(j.soft_limit_usd ?? j.hard_limit_usd);
      if (!res.ok || !Number.isFinite(usd)) throw new Error("sem saldo na resposta");
      this.bal.set(p.id, { at: t, usd, tokens: Math.round(usd * (p.tokensPorUsd || 10000)) });
    } catch (e) { this.bal.set(p.id, { ...this.bal.get(p.id), at: t, error: String(e.message || e).slice(0, 80) }); }
  }
  record(p, model, ok, status, ms, msg, ctx) {
    this.log.unshift({ t: this.now(), provider: p.name, model, ok, status, ms, msg: String(msg).slice(0, 160), ...(ctx && { who: ctx }) });
    this.log.length = Math.min(this.log.length, 200);
    this.store.saveLog();
  }
  async attempt(p, model, body, signal, sid) {
    const ctl = new AbortController();
    const onAbort = () => ctl.abort();
    signal?.addEventListener("abort", onAbort, { once: true });
    const timer = setTimeout(() => ctl.abort(), p.timeoutMs || 120000);
    try {
      const res = await this.fetchImpl(`${p.baseURL.replace(/\/+$/, "")}/chat/completions`, {
        method: "POST", signal: ctl.signal,
        // Pontes de navegador (muse/deepseek/chatgpt) exigem um ID de sessão estável por conversa.
        headers: { Authorization: `Bearer ${p.apiKey}`, "Content-Type": "application/json", "User-Agent": "pool-bridge/0.1", ...(sid && { "X-OpenCode-Session-Id": sid }) },
        // "Responder sem pensar": quem desliga o raciocínio é o modelo de conversa do servidor (llama.cpp, Strata, vLLM).
        body: JSON.stringify({ ...semImagem(body, p.vision?.includes(model)), model, ...(p.semPensar && { chat_template_kwargs: { ...body.chat_template_kwargs, enable_thinking: false } }) }),
      });
      if (!res.ok) return { err: { status: res.status, retryAfter: res.headers.get("retry-after"), msg: (await res.text()).slice(0, 200) } };
      if (body.stream) {
        const reader = res.body.getReader();
        // Alguns provedores mandam ": ping" (comentário SSE) e só depois o erro: vale o primeiro dado de verdade; os pings ficam guardados e seguem junto.
        const bufs = []; let acc = "", real = "", done = false;
        while (!real && !done) {
          const c = await reader.read();
          done = c.done;
          if (c.value) { bufs.push(c.value); acc += dec.decode(c.value, { stream: true }); }
          real = acc.split("\n").filter((l) => l.trim() && !l.startsWith(":")).join("\n");
        }
        if (!real || /^\s*data:\s*\{\s*"error"/.test(real)) { reader.cancel().catch(() => {}); return { err: { status: 502, msg: real ? real.slice(0, 160) : "stream vazio" } }; }
        return { stream: { reader, first: Buffer.concat(bufs), type: res.headers.get("content-type") || "text/event-stream" } };
      }
      const text = await res.text();
      let json; try { json = JSON.parse(text); } catch { return { err: { status: 502, msg: "resposta não é JSON" } }; }
      if (!json.choices?.length) return { err: { status: 502, msg: json.error?.message || "resposta sem choices" } };
      for (const c of json.choices) if (c.message) { delete c.message.reasoning_content; delete c.message.reasoning; }
      for (const c of json.choices) if (typeof c.message?.content === "string" && c.message.content.includes("<think>")) c.message.content = stripThink(c.message.content);
      return { json };
    } catch (e) {
      return { err: { status: 0, msg: ctl.signal.aborted && !signal?.aborted ? "tempo esgotado" : String(e.message || e) } };
    } finally { clearTimeout(timer); signal?.removeEventListener("abort", onAbort); }
  }
  // Tenta em ordem. Se tudo estiver "descansando", força até 3 tentativas ignorando o descanso (só não força chave recusada).
  // Máquina do Colab desligada e ninguém do grupo obliterado respondeu: pede para ela ligar e explica na resposta (ver acordar em colab/painel.py).
  // 409 e não 503: no 503 o jcode insiste calado por minutos; no 409 mostra o aviso na hora.
  async route(body, signal, who = {}) {
    const ligados = this.pairs(), colab = this.store.providers.find((p) => p.name === COLAB), pedido = String(body.model || "");
    const pediuColab = !colab?.enabled && (pedido.startsWith(`${COLAB}/`) || (!!colab?.models.includes(pedido) && !ligados.some((x) => x.model === pedido)));
    const acorda = async () => { const r = await this.acordar?.().catch(() => null); if (r?.auto && r.msg) throw Object.assign(new Error(r.msg), { status: 409, attempts: [] }); };
    if (pediuColab) await acorda(); // sem isto o pedido cairia nas APIs normais
    const grupo = pedido === "pool-obliterado" || ligados.some((x) => x.p.obliterado && (pedido === x.model || pedido === `${x.p.name}/${x.model}`));
    try { return await this.tentar(body, signal, who); }
    catch (e) { if (grupo && !signal?.aborted) await acorda(); throw e; }
  }
  async tentar(body, signal, who = {}) {
    const order = this.order(body.model, body), attempts = [], ctx = { ...who, req: body.model || "" };
    if (!order.length && body.model === "pool-obliterado") throw Object.assign(new Error("Nenhuma API obliterada ligada. No painel, edite o provedor e marque “API obliterada”."), { attempts });
    // Afinidade: a mesma sessão volta para o provedor/modelo que respondeu por último (só fora do rodízio; no rodízio cada chamada alterna de conta).
    const auto = !body.model || AUTO.includes(body.model), stk = ctx.sid && this.sticky.get(ctx.sid);
    if (auto && this.store.settings.estrategia !== "rodizio" && stk && this.now() - stk.t < STICKY_MS) {
      const i = order.findIndex((x) => x.p.id === stk.id && x.model === stk.model);
      if (i > 0) order.unshift(...order.splice(i, 1));
    }
    for (const force of [false, true]) {
      let tried = 0;
      for (const { p, model } of order) {
        if (signal?.aborted || (force && tried >= 3)) break;
        const why = force ? (this.blocked.get(p.id)?.until > this.now() ? "chave recusada" : null) : this.busy(p, model);
        if (why) { if (!force) attempts.push({ provider: p.name, model, skip: why }); continue; }
        tried++;
        const hits = this.hits.get(p.id) || []; hits.push(this.now()); this.hits.set(p.id, hits);
        const sid = ctx.sid || (ctx.ip && `pool-${ctx.ip}`.replace(/[^\w.-]/g, "")) || undefined;
        const t0 = this.now(), r = await this.attempt(p, model, body, signal, sid), ms = this.now() - t0;
        if (!r.err) {
          this.markOk(p, model, ms, { ...ctx, tent: tried });
          if (ctx.sid) { this.sticky.set(ctx.sid, { id: p.id, model, t: this.now() }); if (this.sticky.size > 500) this.sticky.delete(this.sticky.keys().next().value); }
          const inChars = JSON.stringify(body.messages || []).length;
          const finish = r.json ? () => this.account(p, model, r.json.usage, inChars, JSON.stringify(r.json.choices).length)
            : (tail, bytes) => this.account(p, model, lastUsage(tail), inChars, bytes);
          if (r.json) finish();
          return { ...r, finish, via: { provider: p.name, model } };
        }
        this.markFail(p, model, r.err, ms, { ...ctx, tent: tried });
        attempts.push({ provider: p.name, model, status: r.err.status, msg: r.err.msg.slice(0, 120) });
      }
      if (tried || signal?.aborted) break;
    }
    const e = new Error("Nenhum provedor respondeu."); e.attempts = attempts; throw e;
  }
  // Imagem/vídeo: provedores marcados com "gera imagem"/"gera vídeo", na ordem da lista; falhou, vai para o próximo.
  // http/https direto: o fetch do Node desiste se a resposta não começa em 300 s, e vídeo pode passar disso.
  async routeMedia(kind, body) {
    const obl = body.model === "pool-obliterado", attempts = [];
    const lista = this.store.providers.filter((p) => p.enabled && !!p.obliterado === obl && p.midia?.includes(kind));
    if (obl) { body = { ...body }; delete body.model; } // nome só do pool: o provedor usa o modelo padrão dele
    if (!lista.length) throw Object.assign(new Error(`Nenhum provedor ${obl ? "obliterado " : ""}marcado para gerar ${kind}.`), { attempts });
    const rota = kind === "video" ? "/videos/generations" : "/images/generations";
    for (const p of lista) {
      const why = this.blocked.get(p.id)?.until > this.now() ? "chave recusada" : this.trip.get(p.id)?.until > this.now() ? "descansando" : null;
      if (why) { attempts.push({ provider: p.name, skip: why }); continue; }
      const t0 = this.now(), r = await this.postLongo(`${p.baseURL.replace(/\/+$/, "")}${rota}`, p.apiKey, body, kind === "video" ? Math.max(p.timeoutMs || 0, 600000) : Math.max(p.timeoutMs || 0, 300000));
      const ms = this.now() - t0, ok = r.status === 200 && Array.isArray(r.json?.data) && r.json.data.length;
      if (ok) { this.markOk(p, kind, ms, { req: kind }); return { json: r.json, via: p.name }; }
      const err = { status: r.status, msg: r.json?.error?.message || r.text?.slice(0, 160) || "sem mídia na resposta" };
      this.markFail(p, kind, err, ms, { req: kind });
      attempts.push({ provider: p.name, status: r.status, msg: err.msg.slice(0, 120) });
    }
    throw Object.assign(new Error(`Nenhum provedor gerou ${kind}.`), { attempts });
  }
  postLongo(url, key, body, timeoutMs) {
    return new Promise((resolve) => {
      const u = new URL(url), data = JSON.stringify(body), mod = u.protocol === "https:" ? https : http;
      const rq = mod.request(u, { method: "POST", headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json", "Content-Length": Buffer.byteLength(data) } }, (res) => {
        const parts = []; res.on("data", (d) => parts.push(d));
        res.on("end", () => { const text = Buffer.concat(parts).toString(); let json = null; try { json = JSON.parse(text); } catch {} resolve({ status: res.statusCode, json, text }); });
      });
      rq.setTimeout(timeoutMs, () => rq.destroy(new Error("tempo esgotado")));
      rq.on("error", (e) => resolve({ status: 0, json: null, text: e.message }));
      rq.end(data);
    });
  }
  async test(p, model) {
    const t0 = this.now();
    const r = await this.attempt(p, model, { messages: [{ role: "user", content: "Responda apenas: oi" }], max_tokens: 400 }, undefined, `pool-test-${this.now().toString(36)}`);
    const ms = this.now() - t0;
    if (r.err) { this.markFail(p, model, r.err, ms, { ua: "painel", msgs: 1 }); return { ok: false, ms, status: r.err.status, msg: r.err.msg }; }
    this.markOk(p, model, ms, { ua: "painel", msgs: 1 });
    return { ok: true, ms, text: (r.json.choices[0].message?.content || "(sem texto, só raciocínio)").slice(0, 80) };
  }
  async fetchModels(p) {
    const res = await this.fetchImpl(`${p.baseURL.replace(/\/+$/, "")}/models`, { headers: { Authorization: `Bearer ${p.apiKey}` }, signal: AbortSignal.timeout(20000) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const j = await res.json();
    return (j.data || []).map((m) => m.id).filter(Boolean);
  }
  state(p) {
    const t = this.now(), b = this.blocked.get(p.id);
    const cooling = p.models.map((m) => ({ m, c: this.cool.get(`${p.id}|${m}`) })).filter((x) => x.c?.until > t)
      .map((x) => ({ model: x.m, reason: x.c.reason, seconds: Math.ceil((x.c.until - t) / 1000) }));
    const used = this.store.usage[p.id] || { prompt: 0, completion: 0, total: 0, calls: 0, est: 0, byModel: {} };
    const bal = this.bal.get(p.id);
    let remaining = null, source = null;
    if (p.saldoAuto && bal?.tokens != null) { remaining = bal.tokens; source = "provedor"; }
    else if (p.quota) { remaining = Math.max(0, p.quota.tokens - (used.total - p.quota.asOfTotal)); source = "informado"; }
    const tr = this.trip.get(p.id), lat = p.models.map((m) => this.lat.get(`${p.id}|${m}`)).filter((x) => x != null);
    return { blocked: b?.until > t ? b.reason : null, tripped: tr?.until > t ? { reason: tr.reason, seconds: Math.ceil((tr.until - t) / 1000) } : null,
      avgMs: lat.length ? Math.round(lat.reduce((a, x) => a + x, 0) / lat.length) : null, cooling, ...this.stat(p), used, remaining, source, balanceError: p.saldoAuto ? bal?.error || null : null };
  }
  resetCooldowns() { this.cool.clear(); this.blocked.clear(); this.trip.clear(); }
}

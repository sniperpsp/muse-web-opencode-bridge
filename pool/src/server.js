import http from "node:http";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { Store } from "./store.js";
import { Pool, ThinkFilter, STRATEGIES, AUTO } from "./pool.js";
import { toOpenAI, fromOpenAI, StreamAnthropic, estimar, erroAnthropic } from "./anthropic.js";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const STATIC = { "/": ["index.html", "text/html; charset=utf-8"], "/app.js": ["app.js", "text/javascript; charset=utf-8"], "/style.css": ["style.css", "text/css; charset=utf-8"] };
const CSP = "default-src 'self'; img-src 'self' data: blob:; media-src blob:; frame-ancestors 'none'";

const same = (a, b) => { const x = Buffer.from(a), y = Buffer.from(b); return x.length === y.length && crypto.timingSafeEqual(x, y); };
const mask = (k) => (k.length > 10 ? `${k.slice(0, 3)}…${k.slice(-4)}` : "•••");

// Validação na borda: tudo que o painel manda passa por aqui.
function clean(b, old) {
  const e = (m) => Object.assign(new Error(m), { status: 400 });
  const name = String(b.name ?? old?.name ?? "").trim();
  if (!/^[\w .-]{1,40}$/u.test(name)) throw e("Nome: 1 a 40 letras, números, espaço, ponto ou hífen.");
  let baseURL = String(b.baseURL ?? old?.baseURL ?? "").trim().replace(/\/+$/, "");
  try { if (!/^https?:$/.test(new URL(baseURL).protocol)) throw 0; } catch { throw e("URL inválida (precisa começar com http:// ou https://)."); }
  const apiKey = String(b.apiKey || old?.apiKey || "").trim();
  if (!apiKey) throw e("Informe a chave da API.");
  const models = [...new Set((Array.isArray(b.models) ? b.models : old?.models || []).map((m) => String(m).trim()).filter(Boolean))].slice(0, 200);
  const rpm = Number(b.rpm ?? old?.rpm ?? 0), timeoutMs = Number(b.timeoutMs ?? old?.timeoutMs ?? 120000);
  if (!Number.isInteger(rpm) || rpm < 0 || rpm > 10000) throw e("Limite por minuto: número de 0 a 10000 (0 = sem limite).");
  if (!Number.isInteger(timeoutMs) || timeoutMs < 5000 || timeoutMs > 600000) throw e("Tempo limite: de 5000 a 600000 ms.");
  // Tamanho máximo da conversa (tokens) que o provedor aceita; 0 = não informado.
  const contexto = Number(b.contexto ?? old?.contexto ?? 0);
  if (!Number.isInteger(contexto) || contexto < 0 || contexto > 1e7) throw e("Contexto: número inteiro de tokens (0 = não informado).");
  const vision = (Array.isArray(b.vision) ? b.vision : old?.vision || []).map((m) => String(m).trim()).filter((m) => models.includes(m));
  const saldoAuto = !!(b.saldoAuto ?? old?.saldoAuto ?? false);
  const tokensPorUsd = Number(b.tokensPorUsd ?? old?.tokensPorUsd ?? 10000);
  if (!(tokensPorUsd > 0 && tokensPorUsd <= 1e9)) throw e("Tokens por US$: número maior que 0.");
  const midia = (Array.isArray(b.midia) ? b.midia : old?.midia || []).filter((m) => m === "imagem" || m === "video");
  return { name, baseURL, apiKey, models, vision, midia: [...new Set(midia)], obliterado: !!(b.obliterado ?? old?.obliterado ?? false), contexto, semPensar: !!(b.semPensar ?? old?.semPensar ?? false), rpm, timeoutMs, saldoAuto, tokensPorUsd, quota: old?.quota, enabled: b.enabled ?? old?.enabled ?? true };
}

export function createServer({ store, pool }) {
  const fails = new Map(); // ip -> [timestamps] de logins errados
  const json = (res, code, obj, h = {}) => { res.writeHead(code, { "Content-Type": "application/json", "Cache-Control": "no-store", ...h }); res.end(JSON.stringify(obj)); };
  const body = (req, max) => new Promise((ok, no) => {
    let n = 0; const c = [];
    req.on("data", (d) => { n += d.length; if (n > max) { no(Object.assign(new Error("Corpo grande demais."), { status: 413 })); req.destroy(); } else c.push(d); });
    req.on("end", () => { try { ok(c.length ? JSON.parse(Buffer.concat(c)) : {}); } catch { no(Object.assign(new Error("JSON inválido."), { status: 400 })); } });
    req.on("error", no);
  });
  const auth = (req, res) => {
    const ip = req.socket.remoteAddress, t = Date.now();
    const f = (fails.get(ip) || []).filter((x) => t - x < 60000); fails.set(ip, f);
    if (f.length >= 10) { json(res, 429, { error: { message: "Muitas tentativas. Aguarde 1 minuto." } }, { "Retry-After": "60" }); return false; }
    // Bearer (OpenAI, ANTHROPIC_AUTH_TOKEN) ou x-api-key (ANTHROPIC_API_KEY do Claude Code).
    // Aceita se qualquer um dos dois bater: o Claude Code pode mandar o token da assinatura num e a chave do pool no outro.
    const ks = [(req.headers.authorization || "").replace(/^Bearer\s+/i, ""), String(req.headers["x-api-key"] || "")];
    if (ks.some((k) => k && same(k, store.key))) return true;
    f.push(t); json(res, 401, { error: { message: "Chave inválida." } }); return false;
  };
  // Saldo que a pessoa informa: guarda o consumo medido naquele momento, para descontar só o que gastar depois.
  const setSaldo = (p, b) => {
    if (b.saldo === undefined || b.saldo === "") return;
    if (b.saldo === null) { delete p.quota; return; }
    const n = Number(b.saldo);
    if (!Number.isFinite(n) || n < 0) throw Object.assign(new Error("Saldo: número de tokens (0 ou mais)."), { status: 400 });
    p.quota = { tokens: Math.round(n), asOfTotal: store.usage[p.id]?.total || 0, at: Date.now() };
  };
  const view = (p) => ({ id: p.id, name: p.name, baseURL: p.baseURL, keyMask: mask(p.apiKey), models: p.models, vision: p.vision || [], midia: p.midia || [], obliterado: !!p.obliterado, contexto: p.contexto || 0, semPensar: !!p.semPensar, rpm: p.rpm, timeoutMs: p.timeoutMs, saldoAuto: !!p.saldoAuto, tokensPorUsd: p.tokensPorUsd || 10000, saldoInformado: p.quota?.tokens ?? null, enabled: p.enabled, state: pool.state(p) });

  async function chat(req, res) {
    const b = await body(req, 50 * 1024 * 1024);
    if (!Array.isArray(b.messages)) return json(res, 400, { error: { message: "Falta 'messages'." } });
    const ctl = new AbortController(); res.on("close", () => { if (!res.writableEnded) ctl.abort(); });
    try {
      const h = req.headers, last = [...b.messages].reverse().find((m) => m?.role === "user")?.content;
      const txt = typeof last === "string" ? last : Array.isArray(last) ? last.map((x) => x?.text || "").join(" ") : "";
      const who = { ip: String(h["x-forwarded-for"] || req.socket.remoteAddress || "").split(",")[0].replace("::ffff:", "").slice(0, 45), ua: String(h["user-agent"] || "").slice(0, 80),
        sid: String(h["x-opencode-session-id"] || h["x-chatgpt-session-id"] || h["x-session-id"] || "").slice(0, 40), msgs: b.messages.length, snip: txt.replace(/\s+/g, " ").trim().slice(0, 70) };
      const r = await pool.route(b, ctl.signal, who);
      const via = { "X-Pool-Provider": r.via.provider, "X-Pool-Model": r.via.model };
      if (r.json) return json(res, 200, r.json, via);
      res.writeHead(200, { "Content-Type": r.stream.type, "Cache-Control": "no-cache", ...via });
      res.on("close", () => r.stream.reader.cancel().catch(() => {}));
      let tail = "", bytes = 0, done = false, buf = "";
      const fim = () => { if (!done) { done = true; r.finish(tail, bytes); } };
      res.on("close", fim);
      const dec = new TextDecoder(), tf = new ThinkFilter();
      // Reescreve linha a linha: tira o <think> do delta.content; o resto passa igual.
      const line = (l) => {
        const m = /^data:\s*(\{.*\})\s*$/.exec(l);
        if (m) { try { const j = JSON.parse(m[1]), d = j.choices?.[0]?.delta; if (d) { delete d.reasoning_content; delete d.reasoning; } if (typeof d?.content === "string") { d.content = tf.feed(d.content); if (!d.content && !d.role && !j.choices[0].finish_reason && !j.usage) return ""; l = "data: " + JSON.stringify(j); } } catch {} }
        return l + "\n";
      };
      const push = (chunk) => { bytes += chunk.length; const t = dec.decode(chunk, { stream: true }); tail = (tail + t).slice(-6000); buf += t; const ls = buf.split("\n"); buf = ls.pop(); for (const l of ls) res.write(line(l.replace(/\r$/, ""))); };
      push(r.stream.first);
      for (;;) { const c = await r.stream.reader.read(); if (c.done) break; push(c.value); }
      if (buf) res.write(line(buf));
      res.end(); fim();
    } catch (e) {
      if (res.headersSent) { res.end(); return; }
      json(res, e.status || 502, { error: { message: e.message, type: "pool_error", attempts: e.attempts || [] } });
    }
  }

  // Formato Anthropic (/v1/messages): traduz para OpenAI, usa o mesmo roteamento/fallback e traduz a resposta de volta.
  async function messages(req, res) {
    const b = await body(req, 50 * 1024 * 1024);
    if (!Array.isArray(b.messages)) return json(res, 400, erroAnthropic(400, "Falta 'messages'."));
    const ctl = new AbortController(); res.on("close", () => { if (!res.writableEnded) ctl.abort(); });
    const modelo = String(b.model || "pool-auto"), entrada = estimar(b);
    try {
      const h = req.headers, ob = toOpenAI(b, pool.pairs().flatMap((x) => [x.model, `${x.p.name}/${x.model}`]));
      const who = { ip: String(req.socket.remoteAddress || "").replace("::ffff:", "").slice(0, 45), ua: String(h["user-agent"] || "").slice(0, 80),
        sid: String(h["x-claude-code-session-id"] || h["x-session-id"] || "").slice(0, 40), msgs: b.messages.length, snip: "(anthropic)" };
      const r = await pool.route(ob, ctl.signal, who);
      const via = { "X-Pool-Provider": r.via.provider, "X-Pool-Model": r.via.model };
      if (r.json) return json(res, 200, fromOpenAI(r.json, modelo, entrada), via);
      res.writeHead(200, { "Content-Type": "text/event-stream", "Cache-Control": "no-cache", ...via });
      res.on("close", () => r.stream.reader.cancel().catch(() => {}));
      const conv = new StreamAnthropic(modelo, entrada), dec = new TextDecoder();
      let tail = "", bytes = 0, buf = "", done = false;
      const fim = () => { if (!done) { done = true; r.finish(tail, bytes); } };
      res.on("close", fim);
      res.write(conv.inicio());
      const push = (chunk) => { bytes += chunk.length; const t = dec.decode(chunk, { stream: true }); tail = (tail + t).slice(-6000); buf += t; const ls = buf.split("\n"); buf = ls.pop(); for (const l of ls) res.write(conv.linha(l.replace(/\r$/, ""))); };
      push(r.stream.first);
      for (;;) { const c = await r.stream.reader.read(); if (c.done) break; push(c.value); }
      if (buf) res.write(conv.linha(buf));
      res.write(conv.final()); res.end(); fim();
    } catch (e) {
      if (res.headersSent) { res.end(); return; }
      json(res, 502, erroAnthropic(502, `${e.message} ${(e.attempts || []).map((a) => `${a.provider}/${a.model}: ${a.status ?? a.skip}`).join("; ")}`.trim()));
    }
  }

  // Página Colab: repassa ao serviço da máquina (colab/painel.py), que o contêiner alcança por um soquete de arquivo.
  const VIDEO = { sock: process.env.VIDEO_SOCK || "/colab/video.sock", nome: "de vídeos", servico: "video-painel" };
  const colab = (method, rota, corpo, { sock = process.env.COLAB_SOCK || "/colab/painel.sock", nome = "do Colab", servico = "colab-painel", res } = {}) => new Promise((ok, no) => {
    const fora = (m) => no(Object.assign(new Error(m), { status: 503 }));
    const rq = http.request({ socketPath: sock, path: rota, method, headers: { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(corpo) } }, (r) => {
      if (res && r.statusCode === 200) { // arquivo: passa direto, sem juntar na memória
        res.writeHead(200, { "Content-Type": r.headers["content-type"], "Content-Length": r.headers["content-length"], "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" });
        r.on("error", () => res.destroy()); res.on("close", ok); r.pipe(res); return;
      }
      const c = []; r.on("data", (d) => c.push(d)); r.on("error", () => fora(`O serviço ${nome} caiu no meio da resposta.`));
      r.on("end", () => { try { ok({ code: r.statusCode, j: JSON.parse(Buffer.concat(c)) }); } catch { fora(`Resposta inválida do serviço ${nome}.`); } });
    });
    rq.on("error", () => fora(`O serviço ${nome} não está rodando. No WSL: systemctl --user restart ${servico}`));
    rq.setTimeout(120000, () => rq.destroy(new Error("tempo")));
    rq.end(corpo);
  });

  pool.acordar ??= async () => (await colab("POST", "/api/acordar", "{}")).j;

  async function admin(req, res, url) {
    const [, , ...seg] = url.pathname.split("/"); // /admin/<recurso>/<id>/<ação>
    const [rec, id, act] = seg, m = req.method, list = store.providers;
    const find = () => list.find((p) => p.id === id) || Promise.reject(Object.assign(new Error("Provedor não encontrado."), { status: 404 }));
    if (rec === "providers" && !id && m === "GET") { list.forEach((p) => pool.refreshBalance(p)); return json(res, 200, { providers: list.map(view), settings: store.settings }); }
    if (rec === "providers" && !id && m === "POST") {
      const b = await body(req, 1e6), p = { id: crypto.randomUUID(), ...clean(b) }; setSaldo(p, b); list.push(p); store.save(); return json(res, 201, view(p));
    }
    if (rec === "providers" && id && !act && m === "PUT") { const p = await find(), b = await body(req, 1e6); Object.assign(p, clean(b, p)); setSaldo(p, b); store.save(); pool.bal.delete(p.id); return json(res, 200, view(p)); }
    if (rec === "providers" && id && !act && m === "DELETE") { const p = await find(); list.splice(list.indexOf(p), 1); store.save(); return json(res, 200, { ok: true }); }
    if (rec === "providers" && act === "move" && m === "POST") {
      const p = await find(), i = list.indexOf(p), d = Number((await body(req, 1e4)).dir) < 0 ? -1 : 1;
      let j = i + d; while (list[j] && !!list[j].obliterado !== !!p.obliterado) j += d; // troca com o vizinho do mesmo grupo
      if (j >= 0 && j < list.length) { [list[i], list[j]] = [list[j], list[i]]; store.save(); }
      return json(res, 200, { ok: true });
    }
    if (rec === "providers" && act === "test" && m === "POST") {
      const p = await find(), model = String((await body(req, 1e4)).model || p.models[0] || "");
      if (!model) return json(res, 400, { error: { message: "Cadastre ao menos um modelo." } });
      return json(res, 200, await pool.test(p, model));
    }
    if (rec === "providers" && act === "models" && m === "POST") {
      const p = await find();
      try { return json(res, 200, { models: await pool.fetchModels(p) }); } catch (e) { return json(res, 502, { error: { message: `Não consegui listar modelos: ${e.message}` } }); }
    }
    if (rec === "colab" && (id ? m === "POST" && /^(entrar|codigo|sair|ligar|desligar|ocioso|escolher|auto)$/.test(id) : m === "GET") && !act) {
      const r = await colab(m, id ? `/api/${id}` : "/api", id ? JSON.stringify(await body(req, 1e4)) : "");
      return json(res, r.code, r.code < 400 ? r.j : { error: { message: r.j.erro } });
    }
    // Página Vídeos (video/estudio.py): foto -> storyboard no Codex -> vídeo no Muse.
    if (rec === "video" && (id ? m === "POST" && /^(criar|refazer|mudar|video|frase|licao)$/.test(id) : m === "GET") && !act) {
      const r = await colab(m, id ? `/api/${id}` : "/api", id ? JSON.stringify(await body(req, 21e6)) : "", VIDEO);
      return json(res, r.code, r.code < 400 ? r.j : { error: { message: r.j.erro } });
    }
    if (rec === "video" && m === "GET" && /^[\w-]{1,40}$/.test(id) && /^[\w.-]{1,40}$/.test(act || "")) {
      const r = await colab("GET", `/arquivo/${id}/${act}`, "", { ...VIDEO, res });
      return r?.code ? json(res, r.code, { error: { message: r.j.erro } }) : undefined;
    }
    // IA do próprio PC (Strata): o mesmo serviço liga e desliga.
    if (rec === "local" && (id ? m === "POST" && /^(ligar|desligar)$/.test(id) : m === "GET") && !act) {
      const r = await colab(m, id ? `/api/local/${id}` : "/api/local", id ? "{}" : "");
      return json(res, r.code, r.code < 400 ? r.j : { error: { message: r.j.erro } });
    }
    if (rec === "log" && m === "GET") return json(res, 200, { log: pool.log });
    if (rec === "reset" && m === "POST") { pool.resetCooldowns(); return json(res, 200, { ok: true }); }
    if (rec === "settings" && m === "PUT") {
      const b = await body(req, 1e4);
      if (b.fallbackAoEscolher !== undefined) store.settings.fallbackAoEscolher = !!b.fallbackAoEscolher;
      if (b.estrategia !== undefined) { if (!STRATEGIES.includes(b.estrategia)) return json(res, 400, { error: { message: "Estratégia: ordem, rodizio ou rapido." } }); store.settings.estrategia = b.estrategia; }
      store.save(); return json(res, 200, store.settings);
    }
    json(res, 404, { error: { message: "Rota não encontrada." } });
  }

  return http.createServer(async (req, res) => {
    const url = new URL(req.url, "http://x");
    try {
      if (req.method === "GET" && STATIC[url.pathname]) {
        const [f, type] = STATIC[url.pathname];
        res.writeHead(200, { "Content-Type": type, "Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff", "Cache-Control": "no-cache" });
        return res.end(fs.readFileSync(path.join(root, "public", f)));
      }
      const exemplo = req.method === "GET" && /^\/exemplos\/([a-z_]{2,40})\.jpg$/.exec(url.pathname);
      if (exemplo) {
        const f = path.join(root, "public", "exemplos", `${exemplo[1]}.jpg`);
        if (!fs.existsSync(f)) return json(res, 404, { error: { message: "Não encontrado." } });
        res.writeHead(200, { "Content-Type": "image/jpeg", "X-Content-Type-Options": "nosniff", "Cache-Control": "max-age=86400" });
        return res.end(fs.readFileSync(f));
      }
      if (url.pathname === "/health") return json(res, 200, { ok: true, providers: store.providers.length });
      if (!url.pathname.startsWith("/v1/") && !url.pathname.startsWith("/admin/")) return json(res, 404, { error: { message: "Não encontrado." } });
      if (!auth(req, res)) return;
      if (url.pathname === "/v1/models" && req.method === "GET") {
        // Sem context_length o jcode supõe 200 mil, não compacta a tempo e trava no 400 da IA local.
        // Obliterada sem contexto informado: 32768, o que o painel do Colab usa. pool-obliterado usa o menor das ligadas, para a conversa caber em qualquer uma.
        const ctx = (p) => p?.contexto || (p?.obliterado ? 32768 : 0), pares = pool.pairs(), ligadas = pares.filter((x) => x.p.obliterado).map((x) => x.p);
        const obl = (ligadas.length ? ligadas : store.providers.filter((p) => p.obliterado)).map(ctx); // todas desligadas: vale o cadastro, senão o jcode supõe 200 mil
        const item = (id, n) => ({ id, object: "model", owned_by: "pool", ...(n && { context_length: n }) });
        return json(res, 200, { object: "list", data: [...AUTO.map((id) => item(id, id === "pool-obliterado" && obl.length && Math.min(...obl))), ...pares.map((x) => item(`${x.p.name}/${x.model}`, ctx(x.p)))] });
      }
      if (url.pathname === "/v1/chat/completions" && req.method === "POST") return await chat(req, res);
      if (url.pathname === "/v1/messages" && req.method === "POST") return await messages(req, res);
      if ((url.pathname === "/v1/images/generations" || url.pathname === "/v1/videos/generations") && req.method === "POST") {
        const b = await body(req, 60 * 1024 * 1024), kind = url.pathname.includes("video") ? "video" : "imagem";
        if (typeof b.prompt !== "string" || !b.prompt.trim()) return json(res, 400, { error: { message: "Falta 'prompt'." } });
        try { const r = await pool.routeMedia(kind, b); return json(res, 200, r.json, { "X-Pool-Provider": r.via }); }
        catch (e) { return json(res, 502, { error: { message: e.message, type: "pool_error", attempts: e.attempts || [] } }); }
      }
      if (url.pathname === "/v1/messages/count_tokens" && req.method === "POST") return json(res, 200, { input_tokens: estimar(await body(req, 50 * 1024 * 1024)) });
      if (url.pathname.startsWith("/admin/")) return await admin(req, res, url);
      json(res, 404, { error: { message: "Rota não encontrada." } });
    } catch (e) {
      if (!res.headersSent) json(res, e.status || 500, { error: { message: e.status ? e.message : "Erro interno." } });
      else res.end();
    }
  });
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const store = new Store(process.env.POOL_DATA || path.join(root, "data"));
  const port = Number(process.env.PORT || 4380), host = process.env.HOST || "127.0.0.1";
  createServer({ store, pool: new Pool(store) }).listen(port, host, () => console.log(`pool em http://${host}:${port}  (${store.providers.length} provedores)`));
}

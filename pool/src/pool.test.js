import test from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { Store } from "./store.js";
import { Pool } from "./pool.js";
import { stripThink, ThinkFilter } from "./pool.js";
import { createServer } from "./server.js";

// Provedor falso: responde conforme o "modo" (ok, 503, 429, 401, vazio, stream).
const fakes = [];
function fake(mode) {
  const s = http.createServer((req, res) => {
    s.calls++;
    let b = ""; req.on("data", (d) => (b += d)); req.on("end", () => {
      if (req.url === "/v1/models") { res.setHeader("Content-Type", "application/json"); return res.end(JSON.stringify({ data: [{ id: "m1" }, { id: "m2" }] })); }
      const j = JSON.parse(b || "{}");
      if (mode === "ok") { res.setHeader("Content-Type", "application/json"); return res.end(JSON.stringify({ choices: [{ message: { content: `ok-${j.model}` } }], usage: { prompt_tokens: 10, completion_tokens: 5, total_tokens: 15 } })); }
      if (mode === "empty") { res.setHeader("Content-Type", "application/json"); return res.end("{}"); }
      if (mode === "stream") { res.setHeader("Content-Type", "text/event-stream"); res.write('data: {"choices":[{"delta":{"content":"a"}}]}\n\n'); return res.end("data: [DONE]\n\n"); }
      if (mode === "pingerro") { res.setHeader("Content-Type", "text/event-stream"); res.write(": ping\n\n"); return setTimeout(() => res.end('data: {"error":{"message":"The stream was interrupted","code":"LX-503"}}\n\ndata: [DONE]\n\n'), 30); }
      if (mode === "busy") { res.statusCode = 503; return res.end('{"error":{"message":"The service is busy and the admission queue is full."}}'); }
      res.statusCode = Number(mode); res.end("falhou");
    });
  });
  s.calls = 0; fakes.push(s);
  return new Promise((ok) => s.listen(0, "127.0.0.1", () => ok(s)));
}
const prov = (name, s, extra = {}) => ({ id: name, name, baseURL: `http://127.0.0.1:${s.address().port}/v1`, apiKey: "sk-teste-1234567890", models: ["m1"], rpm: 0, timeoutMs: 5000, enabled: true, ...extra });
function mk(list) {
  const store = new Store(fs.mkdtempSync(path.join(os.tmpdir(), "pool-")));
  store.data.providers = list;
  return { store, pool: new Pool(store) };
}
test.after(() => fakes.forEach((s) => s.close()));

test("cai para o próximo quando o primeiro dá 503, e não bate de novo no que caiu", async () => {
  const a = await fake("503"), b = await fake("ok");
  const { pool } = mk([prov("A", a), prov("B", b)]);
  const r = await pool.route({ model: "pool-auto", messages: [] });
  assert.equal(r.via.provider, "B"); assert.equal(a.calls, 1);
  await pool.route({ model: "pool-auto", messages: [] });
  assert.equal(a.calls, 1, "A está em descanso, não deve ser chamado");
});
test("429 e resposta vazia também passam para o próximo", async () => {
  const a = await fake("429"), b = await fake("empty"), c = await fake("ok");
  const { pool } = mk([prov("A", a), prov("B", b), prov("C", c)]);
  assert.equal((await pool.route({ messages: [] })).via.provider, "C");
});
test("401 bloqueia o provedor inteiro", async () => {
  const a = await fake("401"), b = await fake("ok");
  const { pool } = mk([prov("A", a, { models: ["m1", "m2"] }), prov("B", b)]);
  await pool.route({ messages: [] }); await pool.route({ messages: [] });
  assert.equal(a.calls, 1); assert.match(pool.state(pool.store.providers[0]).blocked, /401/);
});
test("limite local por minuto pula o provedor sem chamar", async () => {
  const a = await fake("ok"), b = await fake("ok");
  const { pool } = mk([prov("A", a, { rpm: 1 }), prov("B", b)]);
  await pool.route({ messages: [] });
  assert.equal((await pool.route({ messages: [] })).via.provider, "B"); assert.equal(a.calls, 1);
});
test("modelo escolhido vai primeiro; sem fallback só ele", async () => {
  const a = await fake("ok"), b = await fake("503");
  const { pool, store } = mk([prov("A", a), prov("B", b)]);
  assert.equal((await pool.route({ model: "B/m1", messages: [] })).via.provider, "A");
  store.settings.fallbackAoEscolher = false; pool.resetCooldowns();
  await assert.rejects(pool.route({ model: "B/m1", messages: [] }), /Nenhum provedor/);
});
test("tudo em descanso: ainda tenta (força) em vez de recusar de cara", async () => {
  const a = await fake("503");
  const { pool } = mk([prov("A", a)]);
  await assert.rejects(pool.route({ messages: [] })); await assert.rejects(pool.route({ messages: [] }));
  assert.equal(a.calls, 2);
});
test("pedido com imagem e pool-visao só usam modelos marcados como visão", async () => {
  const a = await fake("ok"), b = await fake("ok");
  const { pool } = mk([prov("A", a), prov("B", b, { vision: ["m1"] })]);
  const img = [{ role: "user", content: [{ type: "text", text: "?" }, { type: "image_url", image_url: { url: "data:image/png;base64,AA" } }] }];
  assert.equal((await pool.route({ model: "pool-auto", messages: img })).via.provider, "B");
  // modelo de visão caiu: segue para os outros em vez de desistir
  const c = await fake("503"), d = await fake("ok");
  const { pool: p2 } = mk([prov("D", d), prov("C", c, { vision: ["m1"] })]);
  assert.equal((await p2.route({ model: "pool-auto", messages: img })).via.provider, "D");
  assert.equal((await pool.route({ model: "pool-visao", messages: [] })).via.provider, "B");
  assert.equal((await pool.route({ model: "pool-auto", messages: [] })).via.provider, "A");
  // print antigo no histórico não prende nos modelos de visão
  assert.equal((await pool.route({ model: "pool-auto", messages: [...img, { role: "assistant", content: "vi" }, { role: "user", content: "e agora?" }] })).via.provider, "A");
});
test("modelo sem visão recebe [imagem] no lugar das imagens", async () => {
  const { semImagem } = await import("./pool.js");
  const b = { messages: [{ role: "user", content: [{ type: "text", text: "a" }, { type: "image_url", image_url: { url: "data:x" } }] }] };
  assert.deepEqual(semImagem(b, false).messages[0].content[1], { type: "text", text: "[imagem]" });
  assert.equal(semImagem(b, true), b);
});
test("conta tokens (real e estimado), desconta do saldo informado e persiste", async () => {
  const a = await fake("ok"), b = await fake("stream");
  const { pool, store } = mk([prov("A", a), prov("B", b)]);
  await pool.route({ model: "A/m1", messages: [{ role: "user", content: "oi" }] });
  assert.equal(store.usage.A.total, 15); assert.equal(store.usage.A.est, 0);
  const r = await pool.route({ model: "B/m1", stream: true, messages: [{ role: "user", content: "oi oi oi oi" }] });
  r.finish('data: {"choices":[]}\n\n', 80);   // stream sem usage -> estimado
  assert.equal(store.usage.B.est, 1); assert.ok(store.usage.B.total > 0);
  const r2 = await pool.route({ model: "B/m1", stream: true, messages: [] });
  r2.finish('data: {"usage":{"prompt_tokens":7,"completion_tokens":3,"total_tokens":10}}\n\n', 0);
  assert.equal(store.usage.B.est, 1); assert.ok(store.usage.B.total >= 10);
  store.providers[0].quota = { tokens: 1000, asOfTotal: 0 };
  assert.equal(pool.state(store.providers[0]).remaining, 985); assert.equal(pool.state(store.providers[0]).source, "informado");
  await new Promise((ok) => setTimeout(ok, 1200));
  assert.equal(JSON.parse(fs.readFileSync(store.usageFile, "utf8")).A.total, 15);
});
test("stream que manda ': ping' e só depois o erro passa para o próximo provedor", async () => {
  const a = await fake("pingerro"), b = await fake("stream");
  const { pool } = mk([prov("A", a), prov("B", b)]);
  const r = await pool.route({ model: "pool-auto", stream: true, messages: [{ role: "user", content: "oi" }] });
  assert.equal(r.via.provider, "B");
  assert.match(Buffer.from(r.stream.first).toString(), /"content":"a"/);
});
test("saldo consultado no provedor (US$ x tokens por US$)", async () => {
  const s = http.createServer((req, res) => { res.setHeader("Content-Type", "application/json"); res.end(JSON.stringify({ soft_limit_usd: 59999.5 })); });
  await new Promise((ok) => s.listen(0, "127.0.0.1", ok)); fakes.push(s);
  const { pool } = mk([prov("A", s, { saldoAuto: true, tokensPorUsd: 10000 })]);
  await pool.refreshBalance(pool.store.providers[0]);
  const st = pool.state(pool.store.providers[0]); assert.equal(st.remaining, 599995000); assert.equal(st.source, "provedor");
});
test("servidor: exige chave, entrega stream e mostra o provedor usado", async () => {
  const a = await fake("503"), b = await fake("stream");
  const { store, pool } = mk([prov("A", a), prov("B", b)]);
  const srv = createServer({ store, pool }); await new Promise((ok) => srv.listen(0, "127.0.0.1", ok));
  const base = `http://127.0.0.1:${srv.address().port}`; fakes.push(srv);
  assert.equal((await fetch(`${base}/v1/models`)).status, 401);
  const h = { Authorization: `Bearer ${store.key}`, "Content-Type": "application/json" };
  const r = await fetch(`${base}/v1/chat/completions`, { method: "POST", headers: h, body: JSON.stringify({ model: "pool-auto", stream: true, messages: [{ role: "user", content: "oi" }] }) });
  assert.equal(r.headers.get("x-pool-provider"), "B"); assert.match(await r.text(), /DONE/);
  const list = await (await fetch(`${base}/admin/providers`, { headers: h })).json();
  assert.ok(!JSON.stringify(list).includes("sk-teste-1234567890"), "a chave nunca sai pela API do painel");
  const bad = await fetch(`${base}/admin/providers`, { method: "POST", headers: h, body: JSON.stringify({ name: "x", baseURL: "ftp://x", apiKey: "k" }) });
  assert.equal(bad.status, 400);
});

test("remove <think> do texto, mesmo partido entre chunks", () => {
  assert.equal(stripThink("<think>pensando\n</think>\n\nBom dia!"), "Bom dia!");
  const f = new ThinkFilter(), o = ["<thi", "nk>x</th", "ink>\n\nOl", "á"].map((c) => f.feed(c)).join("");
  assert.equal(o, "Olá");
});

test("provedor ocupado (503 busy) descansa inteiro: não tenta os outros modelos dele", async () => {
  const a = await fake("busy"), b = await fake("ok");
  const { pool } = mk([prov("A", a, { models: ["m1", "m2", "m3"] }), prov("B", b)]);
  assert.equal((await pool.route({ messages: [] })).via.provider, "B");
  assert.equal(a.calls, 1, "só um modelo do A foi tentado");
  assert.match(pool.state(pool.store.providers[0]).tripped.reason, /ocupado/);
  assert.equal(pool.state(pool.store.providers[0]).cooling.length, 0, "o modelo não leva a culpa");
});
test("3 falhas seguidas em modelos diferentes desligam o provedor por um tempo", async () => {
  const a = await fake("500"), b = await fake("ok");
  const { pool } = mk([prov("A", a, { models: ["m1", "m2", "m3", "m4"] }), prov("B", b)]);
  await pool.route({ messages: [] });
  assert.equal(a.calls, 3); assert.match(pool.state(pool.store.providers[0]).tripped.reason, /3 falhas/);
});
test("afinidade: no modo ordem, a mesma sessão volta para o provedor que respondeu", async () => {
  const a = await fake("ok"), b = await fake("ok");
  const { pool, store } = mk([prov("A", a), prov("B", b)]); store.settings.estrategia = "ordem";
  const first = (await pool.route({ model: "pool-auto", messages: [] }, undefined, { sid: "s1" })).via.provider;
  for (let i = 0; i < 3; i++) assert.equal((await pool.route({ model: "pool-auto", messages: [] }, undefined, { sid: "s1" })).via.provider, first);
});
test("rodízio alterna entre provedores mesmo com sessão fixa", async () => {
  const a = await fake("ok"), b = await fake("ok");
  const { pool, store } = mk([prov("A", a), prov("B", b)]); store.settings.estrategia = "rodizio";
  const got = []; for (let i = 0; i < 4; i++) got.push((await pool.route({ model: "pool-auto", messages: [] }, undefined, { sid: "s1" })).via.provider);
  assert.deepEqual(got, ["A", "B", "A", "B"]);
});
test("o mais rápido primeiro usa o tempo médio medido", async () => {
  const a = await fake("ok"), b = await fake("ok");
  const { pool, store } = mk([prov("A", a), prov("B", b)]); store.settings.estrategia = "rapido";
  pool.lat.set("A|m1", 5000); pool.lat.set("B|m1", 300);
  assert.equal((await pool.route({ messages: [] })).via.provider, "B");
});
test("pool-obliterado só usa APIs marcadas, e o pool-auto nunca usa essas", async () => {
  const a = await fake("ok"), o = await fake("503"), o2 = await fake("ok");
  const { pool, store } = mk([prov("O", o, { obliterado: true, models: ["mo"] }), prov("A", a), prov("O2", o2, { obliterado: true, models: ["mo2"] })]);
  assert.equal((await pool.route({ model: "pool-auto", messages: [] })).via.provider, "A");
  assert.equal((await pool.route({ messages: [] })).via.provider, "A");
  assert.equal(o.calls + o2.calls, 0);
  assert.equal((await pool.route({ model: "pool-obliterado", messages: [] })).via.provider, "O2");
  assert.equal((await pool.route({ model: "O/mo", messages: [] })).via.provider, "O2", "modelo escolhido: fallback no mesmo grupo");
  assert.equal(a.calls, 2);
  store.providers[2].enabled = false; pool.resetCooldowns();
  await assert.rejects(pool.route({ model: "pool-obliterado", messages: [] }), /Nenhum provedor respondeu/);
  assert.equal(a.calls, 2, "obliterado falhou: não pode cair no normal");
  const img = [{ role: "user", content: [{ type: "image_url", image_url: { url: "data:," } }] }];
  assert.ok(pool.order("pool-obliterado", { messages: img }).every((x) => x.p.obliterado));
  assert.ok(pool.order("pool-visao", { messages: img }).every((x) => !x.p.obliterado));
  store.providers[0].enabled = false;
  await assert.rejects(pool.route({ model: "pool-obliterado", messages: [] }), /Nenhuma API obliterada ligada/);
});
test("obliterada: cadastro guarda a marca, edição sem o campo mantém, e mover troca dentro do grupo", async () => {
  const { store, pool } = mk([]), srv = createServer({ store, pool });
  await new Promise((ok) => srv.listen(0, "127.0.0.1", ok)); fakes.push(srv);
  const call = async (p, method, body) => (await fetch(`http://127.0.0.1:${srv.address().port}${p}`, { method, headers: { Authorization: `Bearer ${store.key}` }, body: body && JSON.stringify(body) })).json();
  const novo = (name, obliterado) => call("/admin/providers", "POST", { name, baseURL: "http://x.test/v1", apiKey: "sk-1", models: ["m"], obliterado });
  const a = await novo("A"), o = await novo("O", true), b = await novo("B");
  assert.deepEqual([a.obliterado, o.obliterado, b.obliterado], [false, true, false]);
  assert.equal((await call(`/admin/providers/${o.id}`, "PUT", { rpm: 5 })).obliterado, true);
  await call(`/admin/providers/${b.id}/move`, "POST", { dir: -1 });
  assert.deepEqual(store.providers.map((p) => p.name), ["B", "O", "A"]);
  const ctx = async (id) => (await call("/v1/models", "GET")).data.find((m) => m.id === id).context_length;
  assert.deepEqual([await ctx("pool-obliterado"), await ctx("pool-auto")], [32768, undefined]);
  await call(`/admin/providers/${o.id}`, "PUT", { contexto: 65536 });
  assert.equal((await call(`/admin/providers/${o.id}`, "PUT", { rpm: 6 })).contexto, 65536, "edição sem o campo mantém");
  assert.deepEqual([await ctx("pool-obliterado"), await ctx("O/m")], [65536, 65536]);
  const o2 = await novo("O2", true); assert.equal(await ctx("pool-obliterado"), 32768, "vale o menor das ligadas");
  await call(`/admin/providers/${o2.id}`, "PUT", { enabled: false }); assert.equal(await ctx("pool-obliterado"), 65536);
  assert.match((await call(`/admin/providers/${o.id}`, "PUT", { contexto: -1 })).error.message, /Contexto/);
});

test("página Colab: repassa ao soquete com a chave, traduz o erro e avisa quando o serviço está fora", async () => {
  const sock = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "colab-")), "s"); process.env.COLAB_SOCK = sock;
  const { store, pool } = mk([]), srv = createServer({ store, pool });
  await new Promise((ok) => srv.listen(0, "127.0.0.1", ok)); fakes.push(srv);
  const call = async (p, method = "GET", k = store.key, body) => { const r = await fetch(`http://127.0.0.1:${srv.address().port}/admin/colab${p}`, { method, headers: { Authorization: `Bearer ${k}` }, body }); return [r.status, await r.json()]; };
  assert.equal((await call(""))[0], 503);
  const visto = [], f = http.createServer(async (q, r) => { let c = ""; for await (const d of q) c += d; visto.push([q.method, q.url, c]); r.writeHead(q.url === "/api/ligar" ? 400 : 200); r.end(q.url === "/api/ligar" ? '{"erro":"já ligada"}' : '{"ok":true}'); });
  await new Promise((ok) => f.listen(sock, ok)); fakes.push(f);
  assert.equal((await call("", "GET", "errada"))[0], 401);
  assert.deepEqual(await call(""), [200, { ok: true }]);
  assert.deepEqual(await call("/ocioso", "POST", undefined, '{"minutos":15}'), [200, { ok: true }]);
  assert.deepEqual(await call("/ligar", "POST"), [400, { error: { message: "já ligada" } }]);
  assert.equal((await call("/outra", "POST"))[0], 404);
  assert.deepEqual(visto, [["GET", "/api", ""], ["POST", "/api/ocioso", '{"minutos":15}'], ["POST", "/api/ligar", "{}"]]);
});
test("semPensar: manda enable_thinking false só para o provedor marcado, e a edição sem o campo mantém", async () => {
  const corpos = [], f = async (_u, o) => { corpos.push(JSON.parse(o.body)); return new Response(JSON.stringify({ choices: [{ message: { content: "ok" } }] })); };
  const { store, pool } = mk([]), srv = createServer({ store, pool }); pool.fetchImpl = f;
  await new Promise((ok) => srv.listen(0, "127.0.0.1", ok)); fakes.push(srv);
  const call = async (p, method, body) => (await fetch(`http://127.0.0.1:${srv.address().port}${p}`, { method, headers: { Authorization: `Bearer ${store.key}` }, body: JSON.stringify(body) })).json();
  const a = await call("/admin/providers", "POST", { name: "A", baseURL: "http://x.test/v1", apiKey: "sk-1", models: ["m"], semPensar: true });
  await call("/admin/providers", "POST", { name: "B", baseURL: "http://x.test/v1", apiKey: "sk-1", models: ["m"] });
  assert.equal((await call(`/admin/providers/${a.id}`, "PUT", { rpm: 5 })).semPensar, true);
  await pool.route({ model: "A/m", messages: [], chat_template_kwargs: { x: 1 } }); await pool.route({ model: "B/m", messages: [] });
  assert.deepEqual(corpos.map((c) => c.chat_template_kwargs), [{ x: 1, enable_thinking: false }, undefined]);
});

test("Colab desligado: pedido obliterado acorda a máquina; API normal e provedor que responde não acordam", async () => {
  const ok = await fake("ok"), ruim = await fake("503"), obl = { obliterado: true };
  const colab = prov("Colab Abliterado", ruim, { ...obl, enabled: false, models: ["q"] });
  const { store, pool } = mk([prov("normal", ok), colab, prov("velho", ruim, obl)]);
  let n = 0, resp = { auto: true, msg: "ligando" }; pool.acordar = async () => { n++; return resp; };
  const pede = (model) => pool.route({ model, messages: [] });
  for (const m of ["pool-obliterado", "Colab Abliterado/q", "q", "velho/m1"]) await assert.rejects(pede(m), (e) => e.status === 409 && e.message === "ligando");
  assert.equal(n, 4); assert.equal(ok.calls, 0);
  assert.ok((await pede("pool-auto")).json); assert.equal(n, 4);
  resp = { auto: false }; await assert.rejects(pede("pool-obliterado"), (e) => !e.status);   // desativado: erro de sempre
  store.data.providers.push(prov("PC Local", ok, obl)); n = 0;
  assert.equal((await pede("pool-obliterado")).via.provider, "PC Local"); assert.equal(n, 0);
  delete pool.acordar; assert.ok((await pede("q")).json);
});

import test from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { Store } from "./store.js";
import { Pool } from "./pool.js";
import { createServer } from "./server.js";
import { toOpenAI } from "./anthropic.js";

// Provedor OpenAI falso: guarda o último pedido; responde texto, ferramenta ou stream com ferramenta.
let ultimo;
const prov = http.createServer((req, res) => {
  let b = ""; req.on("data", (d) => (b += d)); req.on("end", () => {
    ultimo = JSON.parse(b);
    const ferr = ultimo.tools?.length;
    if (ultimo.stream) {
      res.setHeader("Content-Type", "text/event-stream");
      const w = (o) => res.write(`data: ${JSON.stringify(o)}\n\n`);
      w({ choices: [{ delta: { content: "<think>hum</think>Vou ler" } }] });
      if (ferr) {
        w({ choices: [{ delta: { tool_calls: [{ index: 0, id: "call_1", function: { name: "Read", arguments: '{"file_' } }] } }] });
        w({ choices: [{ delta: { tool_calls: [{ index: 0, function: { arguments: 'path":"/a"}' } }] } }] });
      }
      w({ choices: [{ delta: {}, finish_reason: ferr ? "tool_calls" : "stop" }] });
      w({ choices: [], usage: { prompt_tokens: 50, completion_tokens: 7, total_tokens: 57 } });
      return res.end("data: [DONE]\n\n");
    }
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify(ferr
      ? { choices: [{ message: { content: null, tool_calls: [{ id: "call_9", type: "function", function: { name: "Bash", arguments: '{"command":"ls"}' } }] }, finish_reason: "tool_calls" }], usage: { prompt_tokens: 20, completion_tokens: 4, total_tokens: 24 } }
      : { choices: [{ message: { content: "oi" }, finish_reason: "stop" }], usage: { prompt_tokens: 3, completion_tokens: 1, total_tokens: 4 } }));
  });
});
let srv, base;
test.before(async () => {
  await new Promise((ok) => prov.listen(0, "127.0.0.1", ok));
  const store = new Store(fs.mkdtempSync(path.join(os.tmpdir(), "pool-a-")));
  store.data.providers = [{ id: "P", name: "P", baseURL: `http://127.0.0.1:${prov.address().port}/v1`, apiKey: "sk-teste-1234567890", models: ["m1"], rpm: 0, timeoutMs: 5000, enabled: true }];
  srv = createServer({ store, pool: new Pool(store) });
  await new Promise((ok) => srv.listen(0, "127.0.0.1", ok));
  base = `http://127.0.0.1:${srv.address().port}`;
  test.chave = store.key;
});
test.after(() => { prov.close(); srv.close(); });
const msg = (corpo, h = { "x-api-key": test.chave }) => fetch(`${base}/v1/messages`, { method: "POST", headers: { "content-type": "application/json", ...h }, body: JSON.stringify(corpo) });
const TOOLS = [{ name: "Read", description: "lê", input_schema: { type: "object", properties: { file_path: { type: "string" } } } }];

test("converte histórico com ferramentas e imagem para o formato OpenAI", () => {
  const o = toOpenAI({ model: "claude-opus-5-5", system: [{ type: "text", text: "sis" }], max_tokens: 100, tools: TOOLS, tool_choice: { type: "any" }, messages: [
    { role: "user", content: [{ type: "text", text: "lê /a" }, { type: "image", source: { type: "base64", media_type: "image/png", data: "AAA" } }] },
    { role: "assistant", content: [{ type: "thinking", thinking: "x" }, { type: "text", text: "ok" }, { type: "tool_use", id: "t1", name: "Read", input: { file_path: "/a" } }] },
    { role: "user", content: [{ type: "tool_result", tool_use_id: "t1", content: [{ type: "text", text: "conteúdo" }] }, { type: "text", text: "e agora?" }] },
  ] });
  assert.equal(o.model, "pool-auto");
  assert.deepEqual(o.messages.map((m) => m.role), ["system", "user", "assistant", "tool", "user"]);
  assert.equal(o.messages[1].content[1].image_url.url, "data:image/png;base64,AAA");
  assert.deepEqual(o.messages[2].tool_calls[0], { id: "t1", type: "function", function: { name: "Read", arguments: '{"file_path":"/a"}' } });
  assert.deepEqual(o.messages[3], { role: "tool", tool_call_id: "t1", content: "conteúdo" });
  assert.equal(o.tool_choice, "required");
  assert.equal(o.tools[0].function.parameters.type, "object");
});

test("sem chave: 401 no formato Anthropic", async () => {
  const r = await msg({ model: "x", max_tokens: 10, messages: [{ role: "user", content: "oi" }] }, {});
  assert.equal(r.status, 401);
});

test("resposta simples e com ferramenta (sem stream)", async () => {
  let j = await (await msg({ model: "claude-haiku", max_tokens: 10, messages: [{ role: "user", content: "oi" }] })).json();
  assert.deepEqual(j.content, [{ type: "text", text: "oi" }]);
  assert.equal(j.stop_reason, "end_turn");
  assert.equal(j.usage.input_tokens, 3);
  j = await (await msg({ model: "claude-opus", max_tokens: 10, tools: TOOLS, messages: [{ role: "user", content: "lista" }] })).json();
  assert.deepEqual(j.content[0], { type: "tool_use", id: "call_9", name: "Bash", input: { command: "ls" } });
  assert.equal(j.stop_reason, "tool_use");
});

test("stream: texto sem <think>, ferramenta com input_json_delta e fim com tool_use", async () => {
  const r = await msg({ model: "claude-opus", max_tokens: 10, stream: true, tools: TOOLS, messages: [{ role: "user", content: "lê /a" }] }, { authorization: `Bearer ${test.chave}` });
  const evs = (await r.text()).split("\n\n").filter(Boolean).map((b) => JSON.parse(b.split("\n")[1].slice(6)));
  assert.deepEqual(evs.map((e) => e.type), ["message_start", "content_block_start", "content_block_delta", "content_block_stop", "content_block_start", "content_block_delta", "content_block_delta", "content_block_stop", "message_delta", "message_stop"]);
  assert.equal(evs[2].delta.text, "Vou ler");
  assert.equal(evs[4].content_block.name, "Read");
  assert.equal(JSON.parse(evs[5].delta.partial_json + evs[6].delta.partial_json).file_path, "/a");
  assert.equal(evs[8].delta.stop_reason, "tool_use");
  assert.equal(evs[8].usage.output_tokens, 7);
  assert.equal(ultimo.stream_options.include_usage, true);
});

test("count_tokens estima", async () => {
  const r = await fetch(`${base}/v1/messages/count_tokens`, { method: "POST", headers: { "x-api-key": test.chave, "content-type": "application/json" }, body: JSON.stringify({ messages: [{ role: "user", content: "x".repeat(400) }] }) });
  assert.ok((await r.json()).input_tokens >= 100);
});

test("aceita a chave do pool no x-api-key mesmo com outro Bearer (token da assinatura)", async () => {
  const r = await msg({ model: "x", max_tokens: 10, messages: [{ role: "user", content: "oi" }] }, { authorization: "Bearer sk-ant-oat-da-assinatura", "x-api-key": test.chave });
  assert.equal(r.status, 200);
});

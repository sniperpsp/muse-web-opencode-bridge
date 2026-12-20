// Tradutor formato Anthropic (/v1/messages, usado pelo Claude Code) <-> formato OpenAI (o que o pool fala com os provedores).
// Cobre texto, imagem, ferramentas (tool_use/tool_result) e streaming. "thinking" e cache_control são ignorados.
import crypto from "node:crypto";
import { ThinkFilter } from "./pool.js";

const texto = (c) => (typeof c === "string" ? c : Array.isArray(c) ? c.filter((b) => b?.type === "text").map((b) => b.text).join("\n") : "");
const imagem = (b) => b.source?.type === "base64" ? { type: "image_url", image_url: { url: `data:${b.source.media_type};base64,${b.source.data}` } }
  : b.source?.type === "url" ? { type: "image_url", image_url: { url: b.source.url } } : null;
const toolId = () => `toolu_${crypto.randomBytes(12).toString("hex")}`;

// Modelos "claude-*" que o Claude Code pede viram pool-auto; nome de modelo do pool passa direto.
export function toOpenAI(b, conhecidos = []) {
  const msgs = [];
  const sys = texto(b.system);
  if (sys) msgs.push({ role: "system", content: sys });
  for (const m of b.messages || []) {
    const blocos = typeof m.content === "string" ? [{ type: "text", text: m.content }] : m.content || [];
    if (m.role === "assistant") {
      const tool_calls = blocos.filter((x) => x.type === "tool_use").map((x) => ({ id: x.id, type: "function", function: { name: x.name, arguments: JSON.stringify(x.input ?? {}) } }));
      const t = texto(blocos);
      msgs.push({ role: "assistant", content: t || null, ...(tool_calls.length && { tool_calls }) });
      continue;
    }
    // user: resultados de ferramenta viram mensagens "tool" (vêm antes); o resto vira uma mensagem user.
    const extra = [];
    for (const r of blocos.filter((x) => x.type === "tool_result")) {
      const partes = typeof r.content === "string" ? [{ type: "text", text: r.content }] : r.content || [];
      for (const p of partes) if (p.type === "image" && imagem(p)) extra.push(imagem(p));
      msgs.push({ role: "tool", tool_call_id: r.tool_use_id, content: (r.is_error ? "[erro] " : "") + (texto(partes) || "(sem saída)") });
    }
    const resto = blocos.filter((x) => x.type === "text" || x.type === "image").map((x) => (x.type === "text" ? { type: "text", text: x.text } : imagem(x))).filter(Boolean).concat(extra);
    if (resto.length) msgs.push({ role: "user", content: resto.every((x) => x.type === "text") ? resto.map((x) => x.text).join("\n") : resto });
  }
  const out = { model: conhecidos.includes(b.model) || /^pool-/.test(b.model || "") ? b.model : "pool-auto", messages: msgs };
  if (b.max_tokens) out.max_tokens = b.max_tokens;
  for (const k of ["temperature", "top_p"]) if (b[k] != null) out[k] = b[k];
  if (b.stop_sequences?.length) out.stop = b.stop_sequences;
  if (b.tools?.length) {
    out.tools = b.tools.filter((t) => t.input_schema).map((t) => ({ type: "function", function: { name: t.name, description: t.description || "", parameters: t.input_schema } }));
    if (!out.tools.length) delete out.tools;
  }
  const tc = b.tool_choice;
  if (out.tools && tc) out.tool_choice = tc.type === "any" ? "required" : tc.type === "tool" ? { type: "function", function: { name: tc.name } } : tc.type === "none" ? "none" : "auto";
  if (b.stream) { out.stream = true; out.stream_options = { include_usage: true }; }
  return out;
}

const PARADA = { stop: "end_turn", length: "max_tokens", tool_calls: "tool_use", function_call: "tool_use", content_filter: "end_turn" };
const args = (s) => { try { return s ? JSON.parse(s) : {}; } catch { return { _raw: s }; } };
export const estimar = (b) => Math.ceil(JSON.stringify([b.system, b.messages, b.tools]).length / 4);

export function fromOpenAI(j, modelo, entrada) {
  const msg = j.choices?.[0]?.message || {}, content = [];
  const t = new ThinkFilter().feed(msg.content || "", true);
  if (t) content.push({ type: "text", text: t });
  for (const c of msg.tool_calls || []) content.push({ type: "tool_use", id: c.id || toolId(), name: c.function?.name, input: args(c.function?.arguments) });
  const fim = j.choices?.[0]?.finish_reason;
  return {
    id: `msg_${crypto.randomBytes(12).toString("hex")}`, type: "message", role: "assistant", model: modelo, content,
    stop_reason: msg.tool_calls?.length ? "tool_use" : PARADA[fim] || "end_turn", stop_sequence: null,
    usage: { input_tokens: j.usage?.prompt_tokens ?? entrada, output_tokens: j.usage?.completion_tokens ?? Math.ceil(JSON.stringify(content).length / 4) },
  };
}

// Recebe as linhas SSE do provedor (OpenAI) e devolve eventos SSE no formato Anthropic.
export class StreamAnthropic {
  constructor(modelo, entrada) {
    Object.assign(this, { modelo, entrada, idx: -1, aberto: null, tools: new Map(), fim: null, uso: null, saida: 0, terminou: false });
    this.tf = new ThinkFilter();
  }
  ev(tipo, dados) { return `event: ${tipo}\ndata: ${JSON.stringify({ type: tipo, ...dados })}\n\n`; }
  inicio() {
    return this.ev("message_start", { message: { id: `msg_${crypto.randomBytes(12).toString("hex")}`, type: "message", role: "assistant", model: this.modelo, content: [], stop_reason: null, stop_sequence: null, usage: { input_tokens: this.entrada, output_tokens: 0 } } });
  }
  fechar() { if (this.aberto == null) return ""; this.aberto = null; return this.ev("content_block_stop", { index: this.idx }); }
  abrir(bloco) { let s = this.fechar(); this.idx++; this.aberto = bloco.type; return s + this.ev("content_block_start", { index: this.idx, content_block: bloco }); }
  linha(l) {
    const m = /^data:\s*(.*)$/.exec(l);
    if (!m || this.terminou) return "";
    if (m[1].trim() === "[DONE]") return this.final();
    let j; try { j = JSON.parse(m[1]); } catch { return ""; }
    if (j.usage) this.uso = j.usage;
    const ch = j.choices?.[0]; if (!ch) return "";
    let s = "";
    const d = ch.delta || {};
    const t = typeof d.content === "string" ? this.tf.feed(d.content) : "";
    if (t) {
      if (this.aberto !== "text") s += this.abrir({ type: "text", text: "" });
      s += this.ev("content_block_delta", { index: this.idx, delta: { type: "text_delta", text: t } }); this.saida += t.length;
    }
    for (const c of d.tool_calls || []) {
      const k = c.index ?? 0;
      if (!this.tools.has(k)) { s += this.abrir({ type: "tool_use", id: c.id || toolId(), name: c.function?.name || "", input: {} }); this.tools.set(k, this.idx); }
      const a = c.function?.arguments;
      if (a) { s += this.ev("content_block_delta", { index: this.tools.get(k), delta: { type: "input_json_delta", partial_json: a } }); this.saida += a.length; }
    }
    if (ch.finish_reason) this.fim = ch.finish_reason;
    return s;
  }
  final() {
    if (this.terminou) return "";
    this.terminou = true;
    const stop = this.tools.size ? "tool_use" : PARADA[this.fim] || "end_turn";
    return this.fechar() + this.ev("message_delta", { delta: { stop_reason: stop, stop_sequence: null }, usage: { output_tokens: this.uso?.completion_tokens ?? Math.ceil(this.saida / 4) } }) + this.ev("message_stop", {});
  }
}

export const erroAnthropic = (status, message) => ({ type: "error", error: { type: status === 401 ? "authentication_error" : status === 429 ? "rate_limit_error" : status === 400 ? "invalid_request_error" : "api_error", message } });

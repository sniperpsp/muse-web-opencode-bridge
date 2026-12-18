import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

// Guarda provedores e chave do pool em disco (arquivos 600). Sem banco: são poucas linhas.
export class Store {
  constructor(dir) {
    this.dir = dir;
    fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
    this.file = path.join(dir, "providers.json");
    this.key = process.env.POOL_KEY || this.loadKey();
    this.data = this.load();
    this.usageFile = path.join(dir, "usage.json");
    try { this.usage = JSON.parse(fs.readFileSync(this.usageFile, "utf8")); } catch { this.usage = {}; }
    this.logFile = path.join(dir, "log.json");
    try { this.log = JSON.parse(fs.readFileSync(this.logFile, "utf8")); } catch { this.log = []; }
    if (!Array.isArray(this.log)) this.log = [];
  }
  // Histórico das últimas chamadas: sobrevive a reinício. Mesmo atraso de 1 s.
  saveLog() {
    if (this.logTimer) return;
    this.logTimer = setTimeout(() => {
      this.logTimer = null;
      try { const t = this.logFile + ".tmp"; fs.writeFileSync(t, JSON.stringify(this.log), { mode: 0o600 }); fs.renameSync(t, this.logFile); } catch {}
    }, 1000);
    this.logTimer.unref?.();
  }
  // Consumo por provedor (tokens). Grava com atraso de 1 s para não escrever a cada chamada.
  saveUsage() {
    if (this.usageTimer) return;
    this.usageTimer = setTimeout(() => {
      this.usageTimer = null;
      try { const t = this.usageFile + ".tmp"; fs.writeFileSync(t, JSON.stringify(this.usage), { mode: 0o600 }); fs.renameSync(t, this.usageFile); } catch {}
    }, 1000);
    this.usageTimer.unref?.();
  }
  loadKey() {
    const f = path.join(this.dir, "key");
    try { return fs.readFileSync(f, "utf8").trim(); } catch {
      const k = "pool-" + crypto.randomBytes(24).toString("hex");
      fs.writeFileSync(f, k, { mode: 0o600 });
      return k;
    }
  }
  load() {
    const base = { providers: [], settings: { fallbackAoEscolher: true, estrategia: "ordem" } };
    try {
      const d = JSON.parse(fs.readFileSync(this.file, "utf8"));
      return { providers: d.providers || [], settings: { ...base.settings, ...d.settings } };
    } catch { return base; }
  }
  save() {
    const tmp = this.file + ".tmp";
    fs.writeFileSync(tmp, JSON.stringify(this.data, null, 2), { mode: 0o600 });
    fs.renameSync(tmp, this.file);
  }
  get providers() { return this.data.providers; }
  get settings() { return this.data.settings; }
}

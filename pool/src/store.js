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
    const base = { providers: [], settings: { fallbackAoEscolher: true } };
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

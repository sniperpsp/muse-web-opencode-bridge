"""Simula o Colab CLI e o pool. Rodar: python3 test_painel.py (não liga nada de verdade)."""
import json, os, stat, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

d = Path(tempfile.mkdtemp())
falso = d / "colab"
falso.write_text(f"""#!{sys.executable}
import sys, pathlib
d = pathlib.Path({str(d)!r}); a = sys.argv[1:]; tem = lambda n: (d / n).exists()
if a[0] == "logout": (d / "tok").unlink(missing_ok=True); sys.exit()
if not tem("tok"):
    print("  https://accounts.google.com/o/oauth2/auth?prompt=consent&x=1", file=sys.stderr, flush=True)
    print("After approving, Google will display an authorization code.", file=sys.stderr, flush=True)
    if input() != "4/codigo-certo": sys.exit(1)
    (d / "tok").touch()
if a[0] == "usage": print("Current balance: " + ("0.00" if tem("zerada") else "199.50") + " compute units\\nUsage rate: 1.20/hr\\nActive assignments: 1")
if a[0] in ("new", "exec"): (d / a[0]).write_text(" ".join(a))
if a[0] == "new":
    import time; time.sleep(1.0 if tem("lento") else 0); (d / "vm").touch()
if a[0] == "sessions": print("[ia-pool] x | Hardware: T4" if tem("vm") else "[colab] No active sessions found on server.")
if a[0] == "stop":
    if tem("trava"): print("backend 503", file=sys.stderr); sys.exit(1)
    (d / "vm").unlink()
if a[0] == "exec":
    if tem("quebra"): print("ETAPA 1 x", flush=True); print("RuntimeError: sem disco"); sys.exit(1)
    if tem("surda"):
        import time; (d / "surda").unlink(); time.sleep(60)
    print("ETAPA 2 12 de 36 GB (33%)", flush=True); print("AVISO Lento.", flush=True); print("MODELO nome-servido", flush=True);
""")
falso.chmod(falso.stat().st_mode | stat.S_IEXEC)
prov = {"id": "1", "name": "Colab Abliterado", "enabled": False}
log = []


class Pool(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _r(self):
        n = int(self.headers.get("Content-Length") or 0); b = json.loads(self.rfile.read(n) or b"{}")
        if self.command == "PUT" or self.path == "/admin/providers" and self.command == "POST": prov.update(b)
        s = json.dumps({"providers": [prov], "log": log}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(s))); self.end_headers(); self.wfile.write(s)
    do_GET = do_PUT = do_POST = _r


srv = HTTPServer(("127.0.0.1", 0), Pool); threading.Thread(target=srv.serve_forever, daemon=True).start()
(d / "key").write_text("k")
os.environ.update(COLAB_BIN=str(falso), COLAB_PY="/bin/false", POOL_URL=f"http://127.0.0.1:{srv.server_port}", POOL_KEY_FILE=str(d / "key"), ESTADO=str(d / "e.json"), SOQUETE=str(d / "s" / "p.sock"), MINUTO="0.02", MUDO="2")
import painel as m


def ate(p, fase):
    for _ in range(200):
        if p.e["fase"] == fase: return
        time.sleep(0.05)
    raise AssertionError(f"esperava {fase}, está {p.e}")


p = m.Painel(); p.abre_ponte = lambda: None; p.espera_ponte = lambda u, c: None
p.ver_conta(True); assert p.conta["logado"] is False
assert "select_account" in p.entrar()["url"]
try: p.codigo("4/codigo-errado"); raise AssertionError("aceitou código errado")
except m.Erro: pass
p.entrar(); p.codigo("4/codigo-certo"); assert p.conta["saldo"] == 199.5
# liga e atualiza o pool
p.ligar(); ate(p, "ligado"); assert prov["enabled"] and prov["baseURL"] == "http://172.17.0.1:8096/v1"
try: p.sair(); raise AssertionError("saiu com máquina ligada")
except m.Erro: pass
assert p.e["aviso"] == "Lento." and "--gpu T4" in (d / "new").read_text() and prov["contexto"] == 102400 and p.e["etapa"] == 5 and prov["models"] == ["nome-servido"]
assert "IA_CHAVE=" + prov["apiKey"] in (d / "exec").read_text() and len(prov["apiKey"]) > 20
# placa e modelo: só da lista, só se couber, só desligada; a escolha chega à máquina e ao pool
G = "gsq-rco-chips-iq3_xxs"
def recusa(*a):
    try: p.escolher(*a)
    except m.Erro: return
    raise AssertionError(f"aceitou {a}")
recusa("L4", G); p.desligar(esperar=True)
for a in (("T4", G), ("L4", "x"), ("K80", G), (None, []), ({}, G)): recusa(*a)
p.escolher("L4", G); assert m.Painel().e["modelo"] == G
p.ligar(); ate(p, "ligado"); assert "--gpu L4" in (d / "new").read_text() and f"IA_MODELO={G} --env IA_FAMILIA=glimmer --env IA_CTX=65536" in (d / "exec").read_text()
assert prov["contexto"] == 65536
p.desligar(esperar=True); p.escolher("T4", m.MODELO); p.ligar(); ate(p, "ligado")
# conta sem créditos: recusa antes de criar a máquina, e desliga se acabarem no meio
(d / "zerada").touch(); p.batida = 0; p.ronda(); assert p.e["fase"] == "desligado" and "acabaram" in p.e["erro"]
try: p.ligar(); raise AssertionError("ligou sem créditos")
except m.Erro as x: assert "sem créditos" in str(x)
(d / "zerada").unlink(); p.ligar(); ate(p, "ligado")
# uso recente segura; sem uso desliga
p.e["uso"] = 0; log.append({"t": time.time() * 1000 + 300, "provider": "Colab Abliterado", "ok": True}); p.ronda(); assert p.e["fase"] == "ligado"
log.clear(); p.e["uso"] = 0; p.ronda(); assert p.e["fase"] == "desligado" and not (d / "vm").exists() and prov["enabled"] is False
# falha ao desligar nunca vira "desligado"; o vigia insiste
p.ligar(); ate(p, "ligado"); (d / "trava").touch(); p.desligar(esperar=True); assert p.e["fase"] == "falha_desligar"
assert m.Painel().e["fase"] == "falha_desligar"
(d / "trava").unlink(); p.ronda(); assert p.e["fase"] == "desligado" and not (d / "vm").exists()
# preparo quebrou: não deixa máquina ligada
(d / "quebra").touch(); p.ligar(); time.sleep(0.2); ate(p, "desligado"); assert not (d / "vm").exists() and "sem disco" in p.e["erro"]
# Colab derrubou a máquina
(d / "quebra").unlink(); p.ligar(); ate(p, "ligado"); (d / "vm").unlink(); p.e["uso"] = time.time() + 5; p.batida = 0; p.ronda(); assert p.e["fase"] == "desligado" and "encerrou" in p.e["erro"]
# cancelar enquanto a máquina ainda está nascendo
(d / "lento").touch(); p.ligar(); time.sleep(0.2); p.desligar(esperar=True); time.sleep(2); ate(p, "desligado"); assert not (d / "vm").exists()
# cadastro apagado no pool: desligar não quebra e ligar recria completo
prov.clear(); prov.update(id="2", name="outro"); p.ligar(); ate(p, "ligado")
assert prov["name"] == "Colab Abliterado" and prov["apiKey"] and prov["obliterado"] and prov["models"] == ["nome-servido"] and prov["baseURL"].endswith("/v1")
p.desligar(esperar=True); assert p.e["fase"] == "desligado"
p.sair(); p.ver_conta(True); assert p.conta["logado"] is False
# máquina nossa que sobrou é aproveitada, sem criar outra
(d / "tok").touch(); (d / "lento").unlink(missing_ok=True); (d / "vm").touch(); (d / "new").unlink(); p.ligar(); ate(p, "ligado"); assert not (d / "new").exists(); p.desligar(esperar=True); (d / "tok").unlink()
# máquina recém-criada que perde o primeiro pedido: reenvia sozinho
(d / "tok").touch(); (d / "surda").touch(); p.ligar(); ate(p, "ligado"); assert not (d / "surda").exists(); p.desligar(esperar=True); (d / "tok").unlink()
# ligar sozinha quando chega pergunta: só se ativado, uma vez só, e com pausa depois de desligar à mão ou falhar
(d / "tok").touch(); p.ver_conta(True); assert p.acordar() == {"auto": False} and p.e["fase"] == "desligado"
p.muda(auto=True, pausa=time.time() + 100); assert p.acordar()["fase"] == "pausa" and p.e["fase"] == "desligado"
p.muda(pausa=0); (d / "lento").touch(); assert "Liguei" in p.acordar()["msg"] and "está ligando" in p.acordar()["msg"]; ate(p, "ligado"); (d / "lento").unlink()
assert p.acordar() == {"auto": True, "fase": "ligado", "msg": ""} and m.Painel().e["auto"] is True; p.desligar(esperar=True)
(d / "zerada").touch(); assert p.acordar()["fase"] == "erro" and p.e["fase"] == "desligado"; (d / "zerada").unlink()
m.MINUTO = 60; (d / "quebra").touch(); p.acordar(); time.sleep(0.3); ate(p, "desligado"); assert p.acordar()["fase"] == "pausa" and "sem disco" in p.acordar()["msg"]
(d / "quebra").unlink(); p.muda(auto=False, pausa=0); m.MINUTO = 0.02; (d / "tok").unlink()
assert all(set(x["contexto"]) <= set(m.PLACAS) and x["familia"] for x in m.MODELOS.values()) and sum("T4" in x["contexto"] for x in m.MODELOS.values()) >= 5
# soquete: só o dono abre, e responde
sv = m.criar(p, m.Local()); threading.Thread(target=sv.serve_forever, daemon=True).start()
assert stat.S_IMODE(m.SOQUETE.stat().st_mode) == 0o600
c = m.socket.socket(m.socket.AF_UNIX); c.connect(str(m.SOQUETE)); c.sendall(b"GET /api HTTP/1.0\r\n\r\n")
r = b"".join(iter(lambda: c.recv(9999), b"")); assert b" 200 " in r and b'"fase": "desligado"' in r
# IA do PC: um Strata falso que guarda se está ligado
w = d / "st"; (w / "python").mkdir(parents=True); (w / "python/py").symlink_to(sys.executable); m.LOCAL_PY = str(w / "python/py")
(w / "strata.py").write_text("""import sys, pathlib, json, time
d = pathlib.Path(__file__).parent; a = sys.argv[2:]; on = d / "on"
if "--status" in a: print(json.dumps({"running": [{"name": "abliterado", "state": "ready"}] if on.exists() else []})); print("texto extra")
elif (d / "falha").exists(): print("sem memoria", file=sys.stderr); sys.exit(3)
elif "--stop" in a: on.unlink()
else: time.sleep(0.5); on.touch()
""")
prov.clear(); prov.update(id="3", name="PC Local", baseURL="http://172.17.0.1:8095/v1", enabled=False); L = m.Local()
def fim():
    for _ in range(200):
        if not L.indo: return
        time.sleep(0.05)
    raise AssertionError("não terminou")
assert L.ver() == {"fase": "desligado", "erro": ""}
L.mudar(True); assert L.ver()["fase"] == "ligando" and not prov["enabled"]
try: L.mudar(False); raise AssertionError("aceitou duas operações")
except m.Erro: pass
fim(); assert L.ver() == {"fase": "ligado", "erro": ""} and prov["enabled"]
L.mudar(False); fim(); assert L.ver() == {"fase": "desligado", "erro": ""} and prov["enabled"] is False
(w / "falha").touch(); L.mudar(True); fim(); assert L.ver() == {"fase": "desligado", "erro": "sem memoria"} and prov["enabled"] is False
print("tudo certo")

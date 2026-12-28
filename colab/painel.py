#!/usr/bin/env python3
"""Controle do Colab: entra na conta, liga e desliga a máquina, e desliga sozinho sem uso.

A tela é a página Colab do painel do pool. Sem porta: atende num soquete de arquivo que só este usuário abre.
Uma conta por vez, trocada à mão. Usa o Colab CLI oficial.
"""
import json
import os
import re
import socket
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).resolve().parent
SOQUETE = Path(os.environ.get("SOQUETE", str(Path.home() / ".config/colab-painel/sock/painel.sock")))
COLAB = os.environ.get("COLAB_BIN", str(Path.home() / ".local/bin/colab"))
COLAB_PY = os.environ.get("COLAB_PY", str(Path.home() / ".local/share/uv/tools/google-colab-cli/bin/python"))
POOL = os.environ.get("POOL_URL", "http://127.0.0.1:4380")
POOL_KEY = Path(os.environ.get("POOL_KEY_FILE", str(AQUI.parent / "pool/data/key")))
ESTADO = Path(os.environ.get("ESTADO", str(Path.home() / ".config/colab-painel/estado.json")))
PROVEDOR = os.environ.get("PROVEDOR", "Colab Abliterado")
PLACAS = {"T4": "T4 · 16 GB, a mais barata (~1,34 crédito/h)", "L4": "L4 · 24 GB, gasta mais", "A100": "A100 · 40 GB, a que mais gasta"}
# modelo: (nome na tela, {placa: tamanho máximo da conversa em tokens}). Placa ausente = o modelo não cabe nela.
# Ao incluir outro: arquivo único (o Ollama não junta GGUF dividido) e, para o jcode, com suporte a ferramentas.
MODELOS = {
    "hf.co/mradermacher/DeepSeek-R1-Distill-Qwen-14B-abliterated-v2-GGUF:Q4_K_M": ("DeepSeek R1 14B · só conversa, sem ferramentas", {"T4": 32768, "L4": 65536, "A100": 65536}),
    "huihui_ai/qwen3.5-abliterated:9b": ("Qwen 3.5 9B · leve, usa ferramentas (jcode)", {"T4": 32768, "L4": 65536, "A100": 65536}),
    "huihui_ai/qwen3-abliterated:14b-v2": ("Qwen 3 14B · usa ferramentas (jcode)", {"T4": 32768, "L4": 40960, "A100": 40960}),
    "huihui_ai/qwen3.8-abliterated:27b": ("Qwen 3.8 27B · o mais forte, usa ferramentas (jcode)", {"L4": 65536, "A100": 65536}),
}
MODELO = next(iter(MODELOS))  # padrão
SESSAO = "ia-pool"
CICLO = float(os.environ.get("CICLO", "60"))  # segundos entre as checagens do vigia
MINUTO = float(os.environ.get("MINUTO", "60"))  # só o teste encurta
# WSL sem cofre de senhas: o token fica em arquivo 0600 na pasta do usuário.
ENV = {**os.environ, "PYTHON_KEYRING_BACKEND": "keyrings.alt.file.PlaintextKeyring", "NO_COLOR": "1", "COLUMNS": "400"}


class Erro(Exception):
    pass


def colab(*args, espera=90):
    """Roda o CLI sem terminal: se ele pedir login, falha em vez de travar."""
    try:
        r = subprocess.run([COLAB, *args], env=ENV, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=espera)
    except subprocess.TimeoutExpired:
        raise Erro(f"O Colab não respondeu em {espera} s.")
    saida = r.stdout + r.stderr
    if "authorization code" in saida:
        raise Erro("Entre na conta Google primeiro.")
    if r.returncode:
        linhas = [x for x in saida.strip().splitlines() if x.strip()]
        raise Erro(linhas[-1][:300] if linhas else "O Colab CLI falhou.")
    return saida


def pool(metodo, rota, corpo=None):
    req = urllib.request.Request(POOL + rota, json.dumps(corpo).encode() if corpo is not None else None, method=metodo,
                                 headers={"Authorization": "Bearer " + POOL_KEY.read_text().strip(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def pool_provedor(**mudanca):
    p = next((x for x in pool("GET", "/admin/providers")["providers"] if x["name"] == PROVEDOR), None)
    if p:
        pool("PUT", "/admin/providers/" + p["id"], mudanca)
    elif mudanca.get("baseURL"):
        # Cadastro apagado: recria inteiro. O Ollama não confere a chave, mas o pool exige uma.
        pool("POST", "/admin/providers", {"name": PROVEDOR, "apiKey": "ollama", "obliterado": True, **mudanca})


class Painel:
    def __init__(self):
        self.trava = threading.RLock()
        # fase: desligado | ligando | ligado | desligando | falha_desligar
        self.e = {"fase": "desligado", "desde": 0, "uso": 0, "url": "", "passo": "", "erro": "", "aviso": "", "ocioso": 30, "placa": "T4", "modelo": MODELO}
        try:
            self.e.update(json.loads(ESTADO.read_text()))
        except (OSError, ValueError):
            pass
        if self.e["placa"] not in MODELOS.get(self.e["modelo"], ("", {}))[1]:
            self.e.update(placa="T4", modelo=MODELO)
        # O painel caiu no meio de uma operação: pode haver máquina ligada gastando. O vigia desliga.
        if self.e["fase"] in ("ligando", "desligando"):
            self.e.update(fase="falha_desligar", erro="O painel reiniciou no meio da operação; desligando por segurança.")
        self.proc = None  # exec em andamento, para o Desligar poder interromper
        self.login = None
        self.login_url = ""
        self.conta = {"em": 0, "logado": None}
        self.batida = time.time()

    def muda(self, **k):
        with self.trava:
            self.e.update(k)
            ESTADO.parent.mkdir(parents=True, exist_ok=True)
            tmp = ESTADO.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.e, ensure_ascii=False))
            tmp.replace(ESTADO)

    # ---------- conta ----------
    def ver_conta(self, forcar=False):
        if not forcar and time.time() - self.conta["em"] < 60:
            return
        self.conta["em"] = time.time()
        novo = {"em": time.time(), "logado": False, "erro": ""}
        try:
            t = colab("usage", espera=40)
            pega = lambda r: float(re.search(r, t).group(1))
            novo.update(logado=True, saldo=pega(r"balance:\s*([\d.]+)"), taxa=pega(r"rate:\s*([\d.]+)"), maquinas=int(pega(r"assignments:\s*(\d+)")))
            novo["email"] = self.conta.get("email") or self.email()
        except Erro as x:
            if "Entre na conta" not in str(x):
                novo = {**self.conta, "em": time.time(), "erro": str(x)}
        except (AttributeError, ValueError):
            novo.update(logado=True, erro="Não consegui ler o saldo.")
        self.conta = novo

    def email(self):
        cod = ("from colab_cli.auth import get_credentials as g;"
               "print(g().get('https://openidconnect.googleapis.com/v1/userinfo',timeout=15).json().get('email',''))")
        try:
            r = subprocess.run([COLAB_PY, "-c", cod], env=ENV, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
            return r.stdout.strip().splitlines()[-1] if r.returncode == 0 and r.stdout.strip() else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def entrar(self):
        with self.trava:
            if self.login and self.login.poll() is None:
                self.login.kill()
            self.login_url = ""
            self.login = p = subprocess.Popen([COLAB, "usage"], env=ENV, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for linha in p.stdout:
            m = re.search(r"https://accounts\.google\.com/\S+", linha)
            if m:
                # Sempre mostra a escolha de conta, em vez de usar a que já está aberta no navegador.
                self.login_url = m.group(0).replace("prompt=consent", "prompt=select_account%20consent")
                return {"url": self.login_url}
        self.ver_conta(True)
        if self.conta["logado"]:
            return {"url": ""}
        raise Erro("O Colab CLI não gerou o link de login.")

    def codigo(self, cod):
        cod = str(cod).strip()
        if not re.fullmatch(r"[\w/.\-]{10,400}", cod):
            raise Erro("Código inválido. Copie o código inteiro da página do Google.")
        p = self.login
        if not p or p.poll() is not None:
            raise Erro("O login expirou. Clique em Entrar de novo.")
        try:
            p.communicate(cod + "\n", timeout=60)
        except subprocess.TimeoutExpired:
            p.kill()
            raise Erro("O Google não respondeu. Tente de novo.")
        self.login, self.login_url, self.conta = None, "", {"em": 0, "logado": None}
        self.ver_conta(True)
        if not self.conta["logado"]:
            raise Erro("O Google recusou o código. Clique em Entrar e tente de novo.")

    def sair(self):
        # Sair com a máquina ligada deixaria ela gastando sem ninguém para desligar.
        if self.e["fase"] != "desligado":
            raise Erro("Desligue a máquina antes de sair da conta.")
        colab("logout")
        self.conta = {"em": time.time(), "logado": False}

    # ---------- máquina ----------
    def escolher(self, placa, modelo):
        if not isinstance(modelo, str) or modelo not in MODELOS or not isinstance(placa, str) or placa not in PLACAS:
            raise Erro("Escolha uma placa e um modelo da lista.")
        if placa not in MODELOS[modelo][1]:
            raise Erro(f"Esse modelo não cabe na {placa}. Escolha uma placa maior.")
        with self.trava:
            if self.e["fase"] != "desligado":
                raise Erro("Desligue a máquina para trocar a placa ou o modelo.")
            self.muda(placa=placa, modelo=modelo)

    def ligar(self):
        with self.trava:
            if self.e["fase"] != "desligado":
                raise Erro("A máquina já está ligada ou mudando de estado.")
            self.muda(fase="ligando", desde=time.time(), uso=0, url="", erro="", aviso="", passo=f"Pedindo uma GPU {self.e['placa']} ao Colab")
            escolha = (self.e["placa"], self.e["modelo"])
        threading.Thread(target=self._ligar, args=escolha, daemon=True).start()

    def _ligar(self, placa, modelo):
        ctx = MODELOS[modelo][1][placa]
        try:
            colab("new", "-s", SESSAO, "--gpu", placa, espera=300)
            with self.trava:
                if self.e["fase"] != "ligando":
                    # Cancelaram enquanto o Colab criava a máquina: ela nasceu depois do desligar. O vigia repete se falhar.
                    self.muda(fase="falha_desligar", erro="Cancelado enquanto a máquina era criada.")
                    self.desligar("Cancelado.")
                    return
                self.proc = subprocess.Popen([COLAB, "exec", "-s", SESSAO, "--timeout", "900", "--env", "IA_MODELO=" + modelo, "--env", f"IA_CTX={ctx}", "-f", str(AQUI / "maquina.py")],
                                             env=ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            url, fim = "", []
            for linha in self.proc.stdout:
                linha = linha.strip()
                fim = (fim + [linha])[-8:] if linha else fim
                if linha.startswith("AVISO "):
                    self.muda(aviso=(self.e["aviso"] + " " + linha[6:200]).strip())
                elif linha.startswith("PASSO "):
                    self.muda(passo=linha[6:200])
                elif linha.startswith("TUNEL "):
                    url = linha[6:].strip()
            self.proc.wait()
            if self.e["fase"] != "ligando":
                return  # o usuário mandou desligar no meio
            if not re.fullmatch(r"https://[a-z0-9-]+\.trycloudflare\.com", url):
                raise Erro("A máquina não terminou de preparar: " + (fim[-1][:250] if fim else "sem saída"))
            self.muda(passo="Testando o túnel")
            self.espera_tunel(url)
            pool_provedor(baseURL=url + "/v1", models=[modelo], contexto=ctx, enabled=True, timeoutMs=300000)
            pool("POST", "/admin/reset", {})
            with self.trava:
                if self.e["fase"] == "ligando":
                    self.muda(fase="ligado", desde=time.time(), uso=time.time(), url=url, passo="")
                    self.batida = time.time()
        except Exception as x:  # qualquer falha: não deixar máquina ligada gastando
            if self.e["fase"] == "ligando":
                self.desligar(f"Não consegui ligar: {x}", esperar=True)
        finally:
            self.conta["em"] = 0

    def espera_tunel(self, url):
        for _ in range(30):
            try:
                req = urllib.request.Request(url + "/v1/models", headers={"User-Agent": "pool-bridge/0.1"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    if json.load(r).get("data"):
                        return
            except (OSError, ValueError):
                pass
            time.sleep(3)
        raise Erro("O túnel abriu, mas o modelo não respondeu por ele.")

    def desligar(self, motivo="", esperar=False):
        with self.trava:
            if self.e["fase"] in ("desligado", "desligando"):
                return
            self.muda(fase="desligando", erro=motivo, passo="Desligando a máquina")
            if self.proc and self.proc.poll() is None:
                self.proc.kill()
        t = threading.Thread(target=self._desligar, args=(motivo,), daemon=True)
        t.start()
        if esperar:
            t.join()

    def _desligar(self, motivo):
        try:
            pool_provedor(enabled=False)
        except Exception as x:
            motivo = (motivo + f" (não consegui desativar no pool: {x})").strip()
        try:
            if SESSAO in colab("sessions"):
                colab("stop", "-s", SESSAO, espera=120)
                if SESSAO in colab("sessions"):
                    raise Erro("o Colab ainda lista a máquina como ligada")
            self.muda(fase="desligado", desde=0, url="", passo="", aviso="", erro=motivo)
        except Exception as x:
            self.muda(fase="falha_desligar", passo="", erro=f"A máquina pode continuar ligada: {x}. Vou tentar de novo.")
        self.conta["em"] = 0

    def vigia(self):
        while True:
            time.sleep(CICLO)
            try:
                self.ronda()
            except Exception as x:
                print("vigia:", x, flush=True)

    def ronda(self):
        if self.e["fase"] == "falha_desligar":
            return self.desligar(self.e["erro"], esperar=True)
        if self.e["fase"] != "ligado":
            return
        try:
            usos = [x["t"] / 1000 for x in pool("GET", "/admin/log")["log"] if x["provider"] == PROVEDOR and x["ok"]]
            if usos and max(usos) > self.e["uso"]:
                self.muda(uso=max(usos))
        except (OSError, ValueError, KeyError):
            pass  # pool fora do ar também conta como sem uso
        parado = time.time() - self.e["uso"]
        if parado > self.e["ocioso"] * MINUTO:
            return self.desligar(f"Desliguei sozinho: {self.e['ocioso']} minutos sem uso.", esperar=True)
        # Máquina caiu por conta do Colab (crédito, limite de tempo)?
        if time.time() - self.batida > 5 * MINUTO:
            self.batida = time.time()
            if SESSAO not in colab("sessions"):
                self.desligar("O Colab encerrou a máquina (crédito ou limite de tempo).", esperar=True)

    def ver(self):
        if not (self.login and self.login.poll() is None):
            self.ver_conta()
        e = dict(self.e)
        e["resta"] = max(0, round(e["ocioso"] - (time.time() - e["uso"]) / MINUTO)) if e["fase"] == "ligado" else None
        return {"maquina": e, "conta": {k: v for k, v in self.conta.items() if k != "em"}, "login_url": self.login_url, "agora": time.time(),
                "placas": PLACAS, "modelos": [{"id": k, "nome": n, "contexto": c} for k, (n, c) in MODELOS.items()]}


class Servidor(ThreadingHTTPServer):
    address_family = socket.AF_UNIX

    def server_bind(self):
        SOQUETE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        SOQUETE.unlink(missing_ok=True)
        antes = os.umask(0o177)
        try:
            self.socket.bind(self.server_address)
        finally:
            os.umask(antes)


def criar(p):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def manda(self, cod, corpo):
            b = json.dumps(corpo, ensure_ascii=False).encode()
            self.send_response(cod)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.path == "/api":
                return self.manda(200, p.ver())
            self.manda(404, {"erro": "Não encontrado."})

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 10000:
                    raise Erro("Pedido grande demais.")
                b = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(b, dict):
                    raise Erro("Pedido inválido.")
                r = {"ok": True}
                if self.path == "/api/entrar":
                    r = p.entrar()
                elif self.path == "/api/codigo":
                    p.codigo(b.get("codigo", ""))
                elif self.path == "/api/sair":
                    p.sair()
                elif self.path == "/api/ligar":
                    p.ligar()
                elif self.path == "/api/desligar":
                    p.desligar()
                elif self.path == "/api/escolher":
                    p.escolher(b.get("placa"), b.get("modelo"))
                elif self.path == "/api/ocioso":
                    m = b.get("minutos")
                    if not isinstance(m, int) or not 5 <= m <= 240:
                        raise Erro("Escolha de 5 a 240 minutos.")
                    p.muda(ocioso=m)
                else:
                    return self.manda(404, {"erro": "Não encontrado."})
                self.manda(200, r)
            except (Erro, ValueError) as x:
                self.manda(400, {"erro": str(x)})
            except Exception as x:
                print("erro:", repr(x), flush=True)
                self.manda(500, {"erro": "Erro interno do painel."})

    return Servidor(str(SOQUETE), H)


if __name__ == "__main__":
    painel = Painel()
    threading.Thread(target=painel.vigia, daemon=True).start()
    srv = criar(painel)
    print(f"atendendo em {SOQUETE}", flush=True)
    srv.serve_forever()

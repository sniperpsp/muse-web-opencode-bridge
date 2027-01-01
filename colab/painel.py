#!/usr/bin/env python3
"""Controle do Colab: entra na conta, liga e desliga a máquina, e desliga sozinho sem uso.

Também liga e desliga a IA local do Windows (Strata), pelo cartão dela no painel do pool.

A tela é a página Colab do painel do pool. Sem porta: atende num soquete de arquivo que só este usuário abre.
Uma conta por vez, trocada à mão. Usa o Colab CLI oficial.
"""
import glob
import json
import os
import re
import secrets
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
# Modelos do catálogo do Strata. contexto: {placa: tamanho máximo da conversa em tokens}; placa ausente = não serve nela.
MODELOS = {
    # Medido na T4: 54 tokens/s, lê 800/s; cabe inteiro na placa.
    "gsq-rco-iq2_s-abliterated": {"nome": "Qwen4 35B sem censura · 54 tokens/s, usa ferramentas · baixa 36 GB, liga em ~12 min (testado)", "familia": "qwen4-35b-a3b", "extra": "--set ple-io=mmap",
                                  "contexto": {"T4": 102400, "L4": 102400, "A100": 102400}},
    # Os próximos cabem na T4 pelas contas do Strata. Medido nela só o sq-10 (01/01/2027): lê 500 tokens/s, ferramentas 4 de 4.
    "ad-uncensored-iq2_xxs": {"nome": "Qwen4 35B sem censura, mais compacto · baixa 24 GB", "familia": "qwen4-35b-a3b", "extra": "--set ple-io=mmap",
                              "contexto": {"T4": 102400, "L4": 102400, "A100": 102400}},
    "ukisai-gsq-rco-iq2_s": {"nome": "Qwen4 35B Swift, versão da UkisAI · baixa 36 GB", "familia": "qwen4-35b-a3b", "extra": "--set ple-io=mmap",
                             "contexto": {"T4": 102400, "L4": 102400, "A100": 102400}},
    "sq-10": {"nome": "Inkling 2 Mini · 24 a 39 tokens/s, usa ferramentas · baixa 12 GB, liga em ~6 min (testado)", "familia": "inkling-2-mini", "extra": "",
              "contexto": {"T4": 65536, "L4": 65536, "A100": 65536}},
    "gsq-rco-iq3_s": {"nome": "Inkling 2 Mini, mais qualidade · baixa 13 GB", "familia": "inkling-2-mini", "extra": "",
                      "contexto": {"T4": 65536, "L4": 65536, "A100": 65536}},
    "gsq-rco-chips-iq2_xs": {"nome": "Muse Glimmer 1.5 30B sem censura, compacto · lento na T4 · baixa 15 GB", "familia": "glimmer", "extra": "",
                             "contexto": {"T4": 32768, "L4": 65536, "A100": 65536}},
    # Na T4 funciona, mas a 11 tokens/s e lendo devagar demais para o jcode.
    "gsq-rco-chips-iq3_xxs": {"nome": "Muse Glimmer 1.5 30B sem censura · o mais inteligente, usa ferramentas", "familia": "glimmer", "extra": "",
                              "contexto": {"L4": 65536, "A100": 65536}},
}
MODELO = next(iter(MODELOS))  # padrão
ETAPAS = ["Pedir a máquina ao Google", "Instalar o Strata", "Baixar o modelo", "Conferir e carregar na placa", "Testar o modelo", "Ligar ao pool"]
SESSAO = "ia-pool"
# Caminho até a máquina: SSH do próprio Colab (sem endereço público). O pool, em contêiner, alcança este PC por 172.17.0.1.
PONTE = os.environ.get("PONTE", "172.17.0.1:8096")
CHAVE_SSH = Path(os.environ.get("CHAVE_SSH", str(Path.home() / ".config/colab-painel/ssh/id_ed25519")))
CICLO = float(os.environ.get("CICLO", "60"))  # segundos entre as checagens do vigia
MUDO = float(os.environ.get("MUDO", "75"))  # segundos que a máquina nova tem para dar o primeiro sinal
MINUTO = float(os.environ.get("MINUTO", "60"))  # só o teste encurta
# WSL sem cofre de senhas: o token fica em arquivo 0600 na pasta do usuário.
PRESET = os.environ.get("PRESET", "Abliterado")  # preset do Strata que serve o PC Local
LOCAL_URL = os.environ.get("LOCAL_URL", "172.17.0.1:8095")  # como o PC Local está cadastrado no pool (ver local/ponte.py)
LOCAL_PY = os.environ.get("LOCAL_PY", "")  # só o teste troca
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
        # Cadastro apagado: recria inteiro.
        pool("POST", "/admin/providers", {"name": PROVEDOR, "obliterado": True, **mudanca})


class Painel:
    def __init__(self):
        self.trava = threading.RLock()
        # fase: desligado | ligando | ligado | desligando | falha_desligar
        self.e = {"fase": "desligado", "desde": 0, "uso": 0, "url": "", "etapa": 0, "passo": "", "erro": "", "aviso": "", "ocioso": 30, "placa": "T4", "modelo": MODELO,
                  "auto": False, "pausa": 0}  # auto: liga quando chega pergunta no pool; pausa: até quando não religar sozinha
        try:
            self.e.update(json.loads(ESTADO.read_text()))
        except (OSError, ValueError):
            pass
        if self.e["placa"] not in MODELOS.get(self.e["modelo"], {"contexto": {}})["contexto"]:
            self.e.update(placa="T4", modelo=MODELO)
        # O painel caiu no meio de uma operação: pode haver máquina ligada gastando. O vigia desliga.
        if self.e["fase"] in ("ligando", "desligando"):
            self.e.update(fase="falha_desligar", erro="O painel reiniciou no meio da operação; desligando por segurança.")
        self.ssh = None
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
        if placa not in MODELOS[modelo]["contexto"]:
            raise Erro(f"Esse modelo não roda bem na {placa}. Escolha uma placa maior.")
        with self.trava:
            if self.e["fase"] != "desligado":
                raise Erro("Desligue a máquina para trocar a placa ou o modelo.")
            self.muda(placa=placa, modelo=modelo)

    def ligar(self):
        with self.trava:
            if self.e["fase"] != "desligado":
                raise Erro("A máquina já está ligada ou mudando de estado.")
            self.ver_conta(True)
            if not self.conta["logado"]:
                raise Erro("Entre na conta Google primeiro.")
            if self.conta.get("saldo", 0) <= 0:
                raise Erro("Esta conta está sem créditos, e o Colab só permite este uso (SSH) com créditos. Entre com uma conta que tenha.")
            self.muda(fase="ligando", desde=time.time(), uso=0, url="", erro="", aviso="", etapa=0, passo=f"Esperando o Google liberar uma {self.e['placa']}. Pode levar alguns minutos.")
            escolha = (self.e["placa"], self.e["modelo"])
        threading.Thread(target=self._ligar, args=escolha, daemon=True).start()

    def acordar(self):
        """Chegou pergunta no pool e ninguém pôde responder: liga a máquina, se a pessoa deixou isso ativado."""
        with self.trava:
            if not self.e["auto"]:
                return {"auto": False}
            if self.e["fase"] == "desligado":
                falta = self.e["pausa"] - time.time()
                if falta > 0:
                    return {"auto": True, "fase": "pausa", "msg": f"A máquina do Colab foi desligada há pouco ou falhou ao ligar. Volto a ligar sozinha em {int(falta // 60) + 1} min, ou clique em Ligar na página Colab. {self.e['erro']}".strip()}
                try:
                    self.ligar()
                except Erro as x:
                    return {"auto": True, "fase": "erro", "msg": f"Não consegui ligar a máquina do Colab: {x}"}
                return {"auto": True, "fase": "ligando", "msg": "Liguei a máquina do Colab agora. Leva de 5 a 15 minutos. Mande a pergunta de novo quando ela estiver pronta."}
            if self.e["fase"] == "ligando":
                return {"auto": True, "fase": "ligando", "msg": f"A máquina do Colab está ligando há {int((time.time() - self.e['desde']) // 60)} min ({ETAPAS[self.e['etapa']]}). Mande a pergunta de novo daqui a pouco."}
            return {"auto": True, "fase": self.e["fase"], "msg": ""}

    def _ligar(self, placa, modelo):
        m, chave, nome = MODELOS[modelo], secrets.token_urlsafe(24), ""
        ctx = m["contexto"][placa]
        try:
            # Sobrou uma máquina nossa com a mesma placa (o painel caiu, por exemplo): usa essa em vez de pagar outra.
            if not any(SESSAO in x and f"Hardware: {placa}" in x for x in colab("sessions").splitlines()):
                colab("new", "-s", SESSAO, "--gpu", placa, espera=600)  # o CLI insiste sozinho quando o Google demora
            env = {"IA_MODELO": modelo, "IA_FAMILIA": m["familia"], "IA_CTX": ctx, "IA_EXTRA": m["extra"], "IA_CHAVE": chave}
            cmd = [COLAB, "exec", "-s", SESSAO, "--timeout", "900", *(x for k, v in env.items() for x in ("--env", f"{k}={v}")), "-f", str(AQUI / "maquina.py")]
            fim = []
            for vez in range(3):
                with self.trava:
                    if self.e["fase"] != "ligando":
                        # Cancelaram enquanto o Colab criava a máquina: ela nasceu depois do desligar. O vigia repete se falhar.
                        self.muda(fase="falha_desligar", erro="Cancelado enquanto a máquina era criada.")
                        self.desligar("Cancelado.")
                        return
                    self.proc = subprocess.Popen(cmd, env=ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                # Máquina recém-criada às vezes perde o pedido e o CLI espera para sempre. O roteiro fala já no início: silêncio = reenviar.
                falou = threading.Event()
                mudo = threading.Timer(MUDO, lambda p=self.proc: falou.is_set() or p.kill())
                mudo.daemon = True
                mudo.start()
                for linha in self.proc.stdout:
                    linha = re.sub(r"\x1b\[[\d;]*m", "", linha).strip()
                    fim = (fim + [linha])[-8:] if linha else fim
                    if linha.startswith("AVISO "):
                        self.muda(aviso=(self.e["aviso"] + " " + linha[6:200]).strip())
                    elif re.match(r"ETAPA [1-5] ", linha):
                        falou.set()
                        self.muda(etapa=int(linha[6]), passo=linha[8:200])
                    elif linha.startswith("MODELO "):
                        nome = linha[7:].strip()
                self.proc.wait()
                mudo.cancel()
                if falou.is_set() or self.e["fase"] != "ligando":
                    break
                self.muda(passo=f"A máquina não respondeu; enviando de novo (tentativa {vez + 2} de 3)" if vez < 2 else "A máquina não respondeu")
            if self.e["fase"] != "ligando":
                return  # o usuário mandou desligar no meio
            if self.proc.returncode or not nome:
                raise Erro("A máquina não terminou de preparar: " + (fim[-1][:250] if fim else "sem saída"))
            url = f"http://{PONTE}"
            self.muda(etapa=5, passo="Abrindo o caminho até o pool")
            self.abre_ponte()
            self.espera_ponte(url, chave)
            pool_provedor(baseURL=url + "/v1", apiKey=chave, models=[nome], contexto=ctx, enabled=True, timeoutMs=300000)
            pool("POST", "/admin/reset", {})
            with self.trava:
                if self.e["fase"] == "ligando":
                    self.muda(fase="ligado", desde=time.time(), uso=time.time(), url=url, passo="")
                    self.batida = time.time()
        except Exception as x:  # qualquer falha: não deixar máquina ligada gastando
            if self.e["fase"] == "ligando":
                self.muda(pausa=time.time() + 10 * MINUTO)  # não fica gastando em tentativas seguidas
                self.desligar(f"Não consegui ligar: {x}", esperar=True)
        finally:
            self.conta["em"] = 0

    def abre_ponte(self):
        """Mantém o SSH de pé enquanto a máquina estiver em uso; caiu, reabre."""
        if not CHAVE_SSH.exists():
            CHAVE_SSH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "colab-painel", "-f", str(CHAVE_SSH)], check=True)
        cmd = ["ssh", "-N", "-L", f"{PONTE}:127.0.0.1:8095", "-i", str(CHAVE_SSH), "-o", f"ProxyCommand={COLAB} ssh --proxy-mode -s {SESSAO} -i {CHAVE_SSH}.pub",
               "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=20", "-o", "ServerAliveCountMax=3",
               # A máquina é nova a cada vez, e o caminho até ela já é autenticado pelo Google (HTTPS).
               "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "root@colab-runtime"]

        def manter():
            while True:
                with self.trava:
                    if self.e["fase"] not in ("ligando", "ligado"):
                        return
                    self.ssh = p = subprocess.Popen(cmd, env=ENV, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
                erro = p.stderr.read()[-300:].strip()
                p.wait()
                print("ssh caiu:", erro, flush=True)
                time.sleep(3)
        threading.Thread(target=manter, daemon=True).start()

    def espera_ponte(self, url, chave):
        for _ in range(30):
            try:
                req = urllib.request.Request(url + "/v1/models", headers={"User-Agent": "pool-bridge/0.1", "Authorization": "Bearer " + chave})
                with urllib.request.urlopen(req, timeout=10) as r:
                    if json.load(r).get("data"):
                        return
            except (OSError, ValueError):
                pass
            time.sleep(3)
        raise Erro("A máquina ficou pronta, mas o caminho até ela não abriu.")

    def desligar(self, motivo="", esperar=False):
        with self.trava:
            if self.e["fase"] in ("desligado", "desligando"):
                return
            self.muda(fase="desligando", erro=motivo, passo="Desligando a máquina")
            if self.proc and self.proc.poll() is None:
                self.proc.kill()
            if self.ssh and self.ssh.poll() is None:
                self.ssh.terminate()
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
                return self.desligar("O Colab encerrou a máquina (crédito ou limite de tempo).", esperar=True)
            self.ver_conta(True)
            if self.conta["logado"] and self.conta.get("saldo", 1) <= 0:
                self.desligar("Os créditos desta conta acabaram.", esperar=True)

    def ver(self):
        if not (self.login and self.login.poll() is None):
            self.ver_conta()
        e = dict(self.e)
        e["resta"] = max(0, round(e["ocioso"] - (time.time() - e["uso"]) / MINUTO)) if e["fase"] == "ligado" else None
        return {"maquina": e, "conta": {k: v for k, v in self.conta.items() if k != "em"}, "login_url": self.login_url, "agora": time.time(),
                "placas": PLACAS, "etapas": ETAPAS, "modelos": [{"id": k, "nome": m["nome"], "contexto": m["contexto"]} for k, m in MODELOS.items()]}


class Local:
    """Modelo do próprio PC (Strata no Windows). A verdade é o que o Strata responde; aqui só fica a operação em andamento."""
    def __init__(self):
        self.trava = threading.Lock()
        self.indo = ""  # "" | ligando | desligando
        self.erro = ""
        self.lido = (0, "desconhecido", "")

    def strata(self, *args, espera):
        py = LOCAL_PY or next(iter(glob.glob("/mnt/c/Users/*/AppData/Local/Strata/terminal/current/python/python.exe")), "")
        if not py:
            raise Erro("Não achei o Strata neste PC.")
        base = Path(py).parent.parent
        prog = subprocess.run(["wslpath", "-w", str(base / "strata.py")], capture_output=True, text=True).stdout.strip() if not LOCAL_PY else str(base / "strata.py")
        try:
            r = subprocess.run([py, prog, "launch", *args], cwd="/mnt/c" if not LOCAL_PY else None, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=espera)
        except subprocess.TimeoutExpired:
            raise Erro(f"O Strata não respondeu em {espera} s.")
        except OSError as x:
            raise Erro(f"Não consegui chamar o Strata: {x}")
        if r.returncode:
            linhas = [x for x in (r.stdout + r.stderr).splitlines() if x.strip()]
            raise Erro(linhas[-1][:300] if linhas else "O Strata falhou.")
        return r.stdout

    def estado(self):
        """ligado | carregando | desligado"""
        saida = self.strata("--status", "--output", "json", espera=20)
        try:
            j = next(json.loads(x) for x in saida.splitlines() if x.startswith("{"))
            nosso = next((x for x in j["running"] if x["name"].lower() == PRESET.lower()), None)
        except (StopIteration, ValueError, KeyError, TypeError, AttributeError):
            raise Erro("Não entendi a resposta do Strata.")
        return "desligado" if not nosso or nosso.get("state") in ("stopped", "stale") else "ligado" if nosso.get("state") == "ready" else "carregando"

    def ver(self):
        if not self.indo and time.time() - self.lido[0] > 8:
            try:
                self.lido = (time.time(), self.estado(), "")
            except Erro as x:
                self.lido = (time.time(), "desconhecido", str(x))
        return {"fase": self.indo or self.lido[1], "erro": self.erro or self.lido[2]}

    def mudar(self, ligar):
        with self.trava:
            if self.indo:
                raise Erro("O modelo já está mudando de estado. Espere terminar.")
            self.indo, self.erro = "ligando" if ligar else "desligando", ""
        threading.Thread(target=self._mudar, args=(ligar,), daemon=True).start()

    def no_pool(self, ativo):
        p = next((x for x in pool("GET", "/admin/providers")["providers"] if LOCAL_URL in x["baseURL"]), None)
        if not p:
            raise Erro("Não achei o PC Local cadastrado no pool.")
        pool("PUT", "/admin/providers/" + p["id"], {"enabled": ativo})

    def _mudar(self, ligar):
        try:
            if ligar:
                if self.estado() != "ligado":
                    self.strata("--preset", PRESET, "--no-tui", "--yes", espera=600)
                if self.estado() != "ligado":
                    raise Erro("O Strata terminou, mas o modelo não ficou pronto.")
                self.no_pool(True)
                pool("POST", "/admin/reset", {})
            else:
                self.no_pool(False)  # primeiro para de receber pedidos
                self.strata("--stop", "--preset", PRESET, espera=350)
                if self.estado() != "desligado":
                    raise Erro("O Strata não parou o modelo.")
        except Erro as x:
            self.erro = str(x)
        except Exception as x:
            print("local:", repr(x), flush=True)
            self.erro = f"Falhou ao falar com o pool: {x}"
        finally:
            self.lido, self.indo = (0, "desconhecido", ""), ""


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


def criar(p, local):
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
            if self.path == "/api/local":
                return self.manda(200, local.ver())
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
                    p.muda(pausa=time.time() + 5 * MINUTO)  # foi a pessoa: um pedido atrasado não pode religar na hora
                    p.desligar()
                elif self.path == "/api/acordar":
                    r = p.acordar()
                elif self.path == "/api/auto":
                    if not isinstance(b.get("ligado"), bool):
                        raise Erro("Pedido inválido.")
                    p.muda(auto=b["ligado"], pausa=0)
                elif self.path in ("/api/local/ligar", "/api/local/desligar"):
                    local.mudar(self.path.endswith("/ligar"))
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
    if painel.e["fase"] == "ligado":
        painel.abre_ponte()  # o serviço reiniciou com a máquina em uso
    threading.Thread(target=painel.vigia, daemon=True).start()
    srv = criar(painel, Local())
    print(f"atendendo em {SOQUETE}", flush=True)
    srv.serve_forever()

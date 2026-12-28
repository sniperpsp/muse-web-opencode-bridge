# Roda DENTRO da máquina do Colab (enviado por `colab exec`): Strata + modelo + túnel.
# Fala com o painel por linhas: "ETAPA n texto" (n = posição em ETAPAS do painel.py), "AVISO", "MODELO" e "TUNEL".
import json, os, re, subprocess, time, urllib.request

MODELO, FAMILIA, CTX, CHAVE = (os.environ[k] for k in ("IA_MODELO", "IA_FAMILIA", "IA_CTX", "IA_CHAVE"))
EXTRA = os.environ.get("IA_EXTRA", "").split()
API = "http://127.0.0.1:8095/v1"
os.environ["PATH"] = os.path.expanduser("~/.local/bin") + ":" + os.environ["PATH"]
LOG = "/tmp/strata.log"


def etapa(n, m):
    print(f"ETAPA {n} {m}", flush=True)


def sh(cmd):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"falhou: {cmd[:60]} :: {(r.stderr or r.stdout)[-300:]}")


def pede(rota, corpo=None, espera=30):
    req = urllib.request.Request(API + rota, json.dumps(corpo).encode() if corpo else None, {"Content-Type": "application/json", "Authorization": "Bearer " + CHAVE})
    return json.load(urllib.request.urlopen(req, timeout=espera))


def traduz(linha):
    """Linha do Strata -> (etapa, texto) para a tela; None = nada a mostrar."""
    m = re.search(r"Downloading the model files: ([\d.]+) of ([\d.]+) GB", linha)
    if m:
        feito, total = map(float, m.groups())
        return 2, f"{feito:.0f} de {total:.0f} GB ({100 * feito / total:.0f}%)"
    m = re.search(r"Loading the model… (\d+) s", linha)
    if m:
        return 3, f"Carregando na placa há {m.group(1)} s"
    if "hecking the files downloaded" in linha or "checking them" in linha:
        return 3, "Conferindo os arquivos baixados"
    return None


etapa(1, "Baixando o programa")
if not os.path.exists(os.path.expanduser("~/.local/bin/strata")):
    sh("curl -fsSL https://github.com/Niko1221/Strata/releases/latest/download/install.sh -o /tmp/install.sh && sh /tmp/install.sh")
sh("curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -o /tmp/cloudflared && chmod +x /tmp/cloudflared")
etapa(1, "Preparando o motor da placa")
# --restart: se já houver um modelo nesta máquina, troca por este em vez de falhar.
cmd = ["strata", "launch", "--family", FAMILIA, "--model", MODELO, "--context", CTX, "--vision", "off", "--parallel", "1", "--tune", "skip", "--access", "local",
       "--port", "8095", "--api-key-env", "IA_CHAVE", "--save-preset", "ia-" + FAMILIA, "--restart", "--yes", "--no-tui", *EXTRA]
with open(LOG, "w") as f:
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
dito, limite = None, time.time() + 2400
while True:
    fim = p.poll() is not None
    linhas = [x.strip() for x in re.split(r"[\r\n]+", open(LOG, errors="replace").read()) if x.strip()]
    novo = next((t for t in map(traduz, reversed(linhas)) if t), None)
    if novo and novo != dito:
        dito = novo
        etapa(*novo)
    if fim:
        break
    if time.time() > limite:
        p.kill()
        raise RuntimeError("o modelo não carregou em 40 minutos")
    time.sleep(3)
if p.returncode:
    raise RuntimeError("o Strata não ligou o modelo: " + " / ".join(linhas[-3:])[-300:])

etapa(4, "Pedindo a primeira resposta")
nome = pede("/models")["data"][0]["id"]
teste = {"model": nome, "max_tokens": 300, "messages": [{"role": "user", "content": "Leia o arquivo /tmp/a.txt"}],
         "tools": [{"type": "function", "function": {"name": "ler_arquivo", "description": "Lê um arquivo", "parameters": {"type": "object", "properties": {"caminho": {"type": "string"}}, "required": ["caminho"]}}}]}
if not pede("/chat/completions", teste, 300)["choices"][0]["message"].get("tool_calls"):
    print("AVISO No teste, o modelo respondeu sem usar a ferramenta: pode falhar no jcode.", flush=True)
print("MODELO " + nome, flush=True)

etapa(5, "Abrindo o caminho até o pool")
subprocess.Popen(["/tmp/cloudflared", "tunnel", "--url", "http://127.0.0.1:8095", "--http-host-header", "localhost:8095"],
                 stdout=open("/tmp/tunel.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
for _ in range(60):
    achou = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", open("/tmp/tunel.log").read())
    if achou:
        print("TUNEL " + achou.group(0), flush=True)
        break
    time.sleep(1)
else:
    raise RuntimeError("o túnel não abriu")

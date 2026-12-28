# Roda DENTRO da máquina do Colab (enviado por `colab exec`): Ollama + modelo quente + túnel.
import json, os, re, subprocess, time, urllib.request

MODELO = os.environ["IA_MODELO"]
CTX = os.environ.get("IA_CTX", "32768")
OLLAMA = "http://127.0.0.1:11434"


def diz(m):
    print("PASSO " + m, flush=True)


def sh(cmd):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"falhou: {cmd[:60]} :: {(r.stderr or r.stdout)[-300:]}")


def post(rota, corpo, espera):
    req = urllib.request.Request(OLLAMA + rota, json.dumps(corpo).encode(), {"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=espera)


diz("Instalando o Ollama")
sh("apt-get update -qq && apt-get install -y -qq zstd")
sh("curl -fsSL https://ollama.com/install.sh | sh")
sh("curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -o /usr/local/bin/cloudflared && chmod +x /usr/local/bin/cloudflared")

# Memória da conversa em 8 bits (q8_0, exige flash attention): é o que faz a conversa caber na placa.
env = {**os.environ, "OLLAMA_KEEP_ALIVE": "-1", "OLLAMA_CONTEXT_LENGTH": CTX, "OLLAMA_FLASH_ATTENTION": "1", "OLLAMA_KV_CACHE_TYPE": "q8_0"}
subprocess.Popen(["ollama", "serve"], env=env, stdout=open("/tmp/ollama.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
for _ in range(60):
    try:
        urllib.request.urlopen(OLLAMA, timeout=2)
        break
    except Exception:
        time.sleep(1)
else:
    raise RuntimeError("o Ollama não subiu")

diz("Baixando o modelo")
ultimo = -10
for linha in post("/api/pull", {"model": MODELO}, 600):
    d = json.loads(linha)
    if d.get("error"):
        raise RuntimeError(d["error"])
    if d.get("total", 0) > 1e8:
        pct = int(100 * d.get("completed", 0) / d["total"])
        if pct >= ultimo + 10:
            ultimo = pct
            diz(f"Baixando o modelo: {pct}%")

diz("Carregando o modelo na GPU")
json.load(post("/api/generate", {"model": MODELO, "prompt": "oi", "stream": False, "options": {"num_predict": 3}}, 900))
m = json.load(urllib.request.urlopen(OLLAMA + "/api/ps", timeout=10))["models"][0]
if m.get("size_vram", 0) < m["size"]:
    print("AVISO O modelo não coube inteiro na placa e vai responder devagar.", flush=True)
if "tools" not in json.load(post("/api/show", {"model": MODELO}, 30)).get("capabilities", []):
    print("AVISO Este modelo não aceita ferramentas: serve para conversar, mas não para o jcode mexer em arquivos.", flush=True)

diz("Abrindo o túnel")
subprocess.Popen(["cloudflared", "tunnel", "--url", OLLAMA, "--http-host-header", "localhost:11434"],
                 stdout=open("/tmp/tunel.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
for _ in range(60):
    achou = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", open("/tmp/tunel.log").read())
    if achou:
        print("TUNEL " + achou.group(0), flush=True)
        break
    time.sleep(1)
else:
    raise RuntimeError("o túnel não abriu")

import json, os, re, shutil, subprocess, time, urllib.request

MODELO, FAMILIA, CONTEXTO = "gsq-rco-iq2_s-abliterated", "qwen4-35b-a3b", "102400"
API, LOG = "http://127.0.0.1:8095/v1", "/tmp/ia.log"
STRATA = os.path.expanduser("~/.local/bin/strata")

if subprocess.run("nvidia-smi", shell=True, capture_output=True).returncode:
    raise RuntimeError("Esta máquina está sem placa. Menu Ambiente de execução > Alterar tipo > GPU T4.")

# libera a placa e a porta se o MiniCPM5 estiver ligado nesta máquina
subprocess.run(["pkill", "-x", "llama-server"])
time.sleep(3)

if not os.path.exists(STRATA):
    livre = shutil.disk_usage("/content").free / 1e9
    if livre < 42:
        raise RuntimeError(f"Só há {livre:.0f} GB livres no disco e o Qwen4 precisa de uns 40. Menu Ambiente de execução > Desconectar e excluir, e rode de novo.")
    print("Instalando o programa...", flush=True)
    subprocess.run("curl -fsSL --retry 3 https://github.com/Niko1221/Strata/releases/latest/download/install.sh -o /tmp/install.sh && sh /tmp/install.sh > /tmp/install.log 2>&1", shell=True, check=True)

print("Ligando o Qwen4 35B (na primeira vez baixa 36 GB, uns 12 minutos)...", flush=True)
cmd = [STRATA, "launch", "--family", FAMILIA, "--model", MODELO, "--context", CONTEXTO, "--vision", "off", "--parallel", "1", "--tune", "skip", "--access", "local",
       "--port", "8095", "--save-preset", "ia", "--restart", "--yes", "--no-tui", "--set", "ple-io=mmap"]
with open(LOG, "w") as f:
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
dito, limite = "", time.time() + 2400
while True:
    fim = p.poll() is not None
    texto = open(LOG, errors="replace").read()
    baixou = re.findall(r"Downloading the model files: ([\d.]+) of ([\d.]+) GB", texto)
    aviso = f"Baixando: {float(baixou[-1][0]) // 4 * 4:.0f} de {float(baixou[-1][1]):.0f} GB" if baixou else ""
    if "Loading the model" in texto:
        aviso = "Carregando na placa..."
    if aviso != dito:
        dito = aviso
        print(aviso, flush=True)
    if fim:
        break
    if time.time() > limite:
        p.kill()
        raise RuntimeError("O modelo não ligou em 40 minutos.")
    time.sleep(3)
if p.returncode:
    raise RuntimeError("O modelo não ligou. Me mande este texto:\n" + texto[-2500:])

def pede(rota, corpo=None):
    req = urllib.request.Request(API + rota, json.dumps(corpo).encode() if corpo else None, {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=600))

print("Carregado. Medindo...", flush=True)
nome = pede("/models")["data"][0]["id"]
rapido = {"model": nome, "chat_template_kwargs": {"enable_thinking": False}}
inicio = time.time()
r = pede("/chat/completions", {**rapido, "max_tokens": 600, "messages": [{"role": "user", "content": "Escreva em Python uma função que valida CPF e explique."}]})
print(f"Velocidade: {r['usage']['completion_tokens'] / (time.time() - inicio):.0f} tokens/s")
r = pede("/chat/completions", {**rapido, "max_tokens": 300, "messages": [{"role": "user", "content": "Leia o arquivo /tmp/a.txt"}],
    "tools": [{"type": "function", "function": {"name": "ler_arquivo", "description": "Lê um arquivo",
        "parameters": {"type": "object", "properties": {"caminho": {"type": "string"}}, "required": ["caminho"]}}}]})
print("Ferramentas:", "OK" if r["choices"][0]["message"].get("tool_calls") else "NÃO USOU")
print("Memória da placa:", subprocess.run("nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader", shell=True, capture_output=True, text=True).stdout.strip())
print(f"Modelo: {nome}\nPRONTO! Agora rode o bloco 2.")

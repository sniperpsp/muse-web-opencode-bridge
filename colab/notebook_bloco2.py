import hashlib, hmac, http.client, json, os, queue, re, socket, subprocess, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from google.colab import userdata

ENDERECO = "https://ia.thinkoutbox.com.br"
try:
    achou = re.search(r"eyJ[\w+/=-]+", userdata.get("TUNEL_TOKEN") or "")
except Exception as e:
    raise RuntimeError(f"Não li o segredo TUNEL_TOKEN ({type(e).__name__}). Clique no ícone de chave à esquerda, crie o segredo e ligue o acesso ao notebook.") from None
if not achou:
    raise RuntimeError("O TUNEL_TOKEN está errado: ele começa com eyJ. Copie de novo no painel da Cloudflare.")
TOKEN = achou.group(0)
CHAVE = hashlib.sha256(b"chave-do-pool:" + TOKEN.encode()).hexdigest()  # sempre a mesma, mesmo após reset
try:
    modelo = json.load(urllib.request.urlopen("http://127.0.0.1:8095/v1/models", timeout=10))["data"][0]["id"]
except OSError:
    raise RuntimeError("Nenhum modelo ligado. Rode o bloco 1 até aparecer PRONTO e depois este.") from None

PULSO = 15  # segundos entre os sinais de vida; a Cloudflare corta quem fica uns 100 s calado

class Porta(BaseHTTPRequestHandler):  # só passa quem tem a chave
    def log_message(self, *a): pass
    def cabecalho(self, status, tipo):
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.end_headers()
    def responde(self):
        corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or None
        if not hmac.compare_digest(self.headers.get("Authorization", "").encode(), f"Bearer {CHAVE}".encode()):
            return self.send_error(401)
        if not self.path.startswith("/v1/"):
            return self.send_error(404)
        try:
            fluxo = json.loads(corpo or b"{}").get("stream") is True
        except (ValueError, AttributeError):
            return self.send_error(400)
        con, fila, comecou = http.client.HTTPConnection("127.0.0.1", 8095, timeout=900), queue.Queue(), False
        def chama():
            try:
                con.request(self.command, self.path, corpo, {"Content-Type": "application/json"})
                fila.put(con.getresponse())
            except (OSError, http.client.HTTPException):
                fila.put(None)
        threading.Thread(target=chama, daemon=True).start()
        try:
            while True:
                try:
                    r = fila.get(timeout=PULSO)
                    break
                except queue.Empty:
                    if fluxo:
                        if not comecou:
                            comecou = True
                            self.cabecalho(200, "text/event-stream")
                        self.wfile.write(b": aguarde\n\n")
                        self.wfile.flush()
            if comecou and (r is None or r.status != 200):
                motivo = r.read(2000).decode(errors="replace") if r else "o modelo não respondeu"
                self.wfile.write(b"data: " + json.dumps({"error": {"message": motivo}}).encode() + b"\n\n")
                return
            if r is None:
                return self.send_error(502)
            if not comecou:
                self.cabecalho(r.status, r.headers.get("Content-Type", "application/json"))
            while parte := r.read1(65536):
                self.wfile.write(parte)
                self.wfile.flush()
        except OSError:
            pass  # quem pediu desistiu
        finally:  # solta o modelo na hora, mesmo no meio da leitura
            try:
                con.sock.shutdown(socket.SHUT_RDWR)
            except (OSError, AttributeError):
                pass
            con.close()
    do_GET = do_POST = responde

try:
    servidor.shutdown(); servidor.server_close(); tunel.kill()  # rodou o bloco de novo
except NameError:
    pass
servidor = ThreadingHTTPServer(("127.0.0.1", 8096), Porta)
threading.Thread(target=servidor.serve_forever, daemon=True).start()

PROG = "/content/cloudflared"
if not os.path.exists(PROG):
    subprocess.run(["curl", "-fsSL", "--retry", "3", "-o", PROG + ".parte", "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"], check=True)
    os.chmod(PROG + ".parte", 0o755)
    os.rename(PROG + ".parte", PROG)
print("Abrindo o endereço...", flush=True)
avisou = False
try:
    while True:  # caiu, reabre
        tunel = subprocess.Popen([PROG, "tunnel", "--no-autoupdate", "--protocol", "http2", "run"], env={**os.environ, "TUNNEL_TOKEN": TOKEN},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        ultimas = []
        for linha in tunel.stdout:
            ultimas = (ultimas + [linha.strip()])[-6:]
            if "Registered tunnel connection" in linha and not avisou:
                avisou = True
                print(f"\nLIGADO! No pool (só precisa colar na primeira vez):\nURL base: {ENDERECO}/v1\nChave:    {CHAVE}\nModelo:   {modelo}\n\nDeixe este bloco rodando.", flush=True)
        print(time.strftime("%H:%M"), "O túnel caiu; abrindo de novo. Motivo:\n" + "\n".join(ultimas), flush=True)
        time.sleep(5)
finally:
    tunel.kill(); servidor.shutdown(); servidor.server_close()

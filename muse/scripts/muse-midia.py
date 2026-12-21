#!/usr/bin/env python3
"""Pede imagem ou vídeo ao Muse pela ponte e salva o arquivo. Só biblioteca padrão.

  muse-midia.py imagem "<pedido>" [--ref arte.png ...] [--saida pasta] [--nome base] [--size 9:16]
  muse-midia.py video  "<pedido>" [--ref arte.png ...] [--saida pasta] [--nome base] [--size 9:16] [--seconds 5]

Imprime o caminho de cada arquivo salvo. Variáveis: MUSE_URL (padrão http://127.0.0.1:4317) e MUSE_API_KEY
(se faltar, tenta `docker exec muse-opencode-bridge cat /data/api-key`). Leia GET /docs da ponte para as regras.
"""
import argparse, base64, json, mimetypes, os, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

URL = os.environ.get("MUSE_URL", "http://127.0.0.1:4317").rstrip("/")
EXT = {"image/webp": ".webp", "image/png": ".png", "image/jpeg": ".jpg", "video/mp4": ".mp4", "video/webm": ".webm"}

def chave():
    k = os.environ.get("MUSE_API_KEY", "").strip()
    if k: return k
    try: return subprocess.run(["docker", "exec", "muse-opencode-bridge", "cat", "/data/api-key"], capture_output=True, text=True, timeout=15).stdout.strip()
    except Exception: return ""

def chamar(tipo, corpo, key):
    rota = "images" if tipo == "imagem" else "videos"
    req = urllib.request.Request(f"{URL}/v1/{rota}/generations", data=json.dumps(corpo).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=900) as r: return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try: msg = json.loads(e.read())["error"]["message"]
        except Exception: msg = ""
        raise RuntimeError(f"HTTP {e.code}: {msg[:300]}")
    except Exception as e:
        raise RuntimeError(f"sem conexão com {URL} ({e})")

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("tipo", choices=["imagem", "video"]); ap.add_argument("pedido")
    ap.add_argument("--ref", action="append", default=[]); ap.add_argument("--saida", default="muse-out"); ap.add_argument("--nome", default="muse")
    ap.add_argument("--size"); ap.add_argument("--seconds", type=int)
    a = ap.parse_args()
    key = chave()
    if not key: sys.exit("Sem chave da ponte: defina MUSE_API_KEY.")
    if len(a.ref) > 4: sys.exit("No máximo 4 referências.")
    corpo = {"prompt": a.pedido}
    if a.size: corpo["size"] = a.size
    if a.seconds and a.tipo == "video": corpo["seconds"] = a.seconds
    refs = []
    for r in a.ref:
        p = Path(r)
        if not p.is_file() or p.stat().st_size > 12 * 1024 * 1024: sys.exit(f"Referência inválida ou maior que 12 MB: {r}")
        refs.append(f"data:{mimetypes.guess_type(p.name)[0] or 'image/png'};base64,{base64.b64encode(p.read_bytes()).decode()}")
    if refs: corpo["image"] = refs
    Path(a.saida).mkdir(parents=True, exist_ok=True)
    erro = ""
    for tentativa in (1, 2):  # às vezes a 1ª resposta vem sem arquivo; a ponte usa sessão nova a cada chamada
        try: d = chamar(a.tipo, corpo, key)
        except RuntimeError as e:
            erro = str(e); print(f"tentativa {tentativa}: {erro}", file=sys.stderr)
            if "HTTP 401" in erro: break
            time.sleep(15); continue
        for i, x in enumerate(d["data"], 1):
            destino = Path(a.saida) / f"{a.nome}-{int(time.time())}-{i}{EXT.get(x['mime_type'].split(';')[0], '.bin')}"
            destino.write_bytes(base64.b64decode(x["b64_json"])); print(destino)
        return
    sys.exit(f"O Muse não entregou: {erro}")

if __name__ == "__main__":
    main()

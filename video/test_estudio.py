#!/usr/bin/env python3
"""Codex e Muse falsos, ffmpeg de verdade: python3 -B test_estudio.py (uns 15 s, não gasta cota)."""
import base64
import http.client
import json
import os
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

T = Path(tempfile.mkdtemp(prefix="estudio-"))
CODEX = r"""#!/usr/bin/env python3
import json, os, subprocess, sys
pedido = sys.stdin.read()
open(os.environ["PEDIDO"], "w").write(pedido)
if "FALHA" in pedido or "QUEBRA" in pedido: print("You have hit your usage limit"); sys.exit(1)
import re
nomes = re.findall(r"quadro-\d\.png", re.search(r"para esta pasta como (.*)", pedido)[1])
for n in nomes: subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=90x160", "-frames:v", "1", n], check=True)
if "Edite a imagem" in pedido: sys.exit()
telas = re.search(r"exatamente (\d) item", pedido)
assert sys.argv.count("-i") == (int(telas[1]) if telas else 0 if "crie do zero" in pedido else 1)
json.dump({"abertura": "Chega de correria, agora tudo fica num lugar só. Calce: 100% o 'seu' e vá", "telas": [{"fala": f"Aqui você vê a tela {i}.", "x": 0.2, "y": 9 if i else 0.8, "w": 0.3, "h": 0.3, "titulo": "Tela"} for i in range(int(telas[1]) if telas else 0)], "titulo": "T", "frase": "Calce: 100% o 'seu' \u2728 e vá", "quadros": [{"cena": f"c{i}", "movimento": "m"} for i in range(int((re.search(r"com (\d) ite", pedido) or [0, 3])[1]))]}, open("storyboard.json", "w"))
"""
MUSE = """import subprocess, sys
assert sys.argv.count("--ref") == (4 if "produto exato" in sys.argv[2] else 3) and len(sys.argv[2]) <= 4000
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=720x1280:r=24:d=2", "-f", "lavfi", "-i", "sine=d=2", "-pix_fmt", "yuv420p", "-shortest", "muse-1-1.mp4"], check=True)
"""
VOZ = r"""#!/bin/bash
[ "$FALSA" = x ] && exit 1
python3 - "$1" "$2" "$4" <<'P'
import subprocess, sys
t, f, v = sys.argv[1:]; open("conta.txt", "a").write(v + "\n")
ps = t.split(); h = lambda s: f"00:00:{int(s):02},{round(s % 1 * 1000):03}"
open(f[:-3] + "srt", "w").write("\n".join(f"{i+1}\n{h(i*.4)} --> {h(i*.4+.35)}\n{p}\n" for i, p in enumerate(ps)))
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f=300:d={len(ps)*.4}", f], check=True)
P
"""
(T / "voz.sh").write_text(VOZ)
(T / "codex").write_text(CODEX); (T / "codex").chmod(0o755); (T / "muse.py").write_text(MUSE)
os.environ.update(SOQUETE=str(T / "s/v.sock"), PASTA=str(T / "jobs"), CODEX_BIN=str(T / "codex"), MUSE_MIDIA=str(T / "muse.py"), PEDIDO=str(T / "pedido.txt"), VOZ_SH=str(T / "voz.sh"))
import estudio  # noqa: E402


def pede(metodo, rota, corpo=None):
    c = http.client.HTTPConnection("x"); c.sock = socket.socket(socket.AF_UNIX); c.sock.connect(os.environ["SOQUETE"])
    c.request(metodo, rota, json.dumps(corpo) if corpo is not None else None)
    r = c.getresponse(); b = r.read(); c.close()
    return r.status, json.loads(b) if "json" in r.headers["Content-Type"] else b


def espera(i):
    for _ in range(900):
        j = next(x for x in pede("GET", "/api")[1]["trabalhos"] if x["id"] == i)
        if j["fase"] not in ("storyboard", "video", "frase"):
            return j
        time.sleep(0.1)
    raise AssertionError("não terminou")


threading.Thread(target=estudio.criar(estudio.Estudio()).serve_forever, daemon=True).start()
subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=300x200", "-frames:v", "1", str(T / "f.png")], check=True)
foto = "data:image/png;base64," + base64.b64encode((T / "f.png").read_bytes()).decode()

# entradas ruins são recusadas e não deixam pasta para trás
for ruim in ({"estilo": "x", "foto": foto}, {"estilo": "ugc"}, {"estilo": "ugc", "foto": base64.b64encode(b"#EXTM3U\nfile:///etc/passwd").decode()}, {"estilo": "ugc", "foto": base64.b64encode(b"\x89PNG\r\n\x1a\nlixo").decode()}):
    assert pede("POST", "/api/criar", ruim)[0] == 400, ruim
assert not list((T / "jobs").iterdir())

cod, r = pede("POST", "/api/criar", {"estilo": "ugc", "foto": foto, "pedido": "clima de praia"}); assert cod == 200, r
i = r["id"]
assert pede("POST", "/api/refazer", {"id": i})[0] == 400  # um por vez
j = espera(i); assert j["fase"] == "storyboard_pronto" and len(j["quadros"]) == 3 and not j["tem_video"], j
assert "clima de praia" in (T / "pedido.txt").read_text()
assert pede("POST", "/api/frase", {"id": i, "frase": "x"})[0] == 400  # ainda não há vídeo
assert pede("POST", "/api/video", {"id": i})[0] == 200
j = espera(i); assert j["fase"] == "pronto" and j["tem_video"], j
cod, v1 = pede("GET", f"/arquivo/{i}/video.mp4"); assert cod == 200 and v1[4:8] == b"ftyp"
d = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height", "-of", "json", str(T / "jobs" / i / "video.mp4")], capture_output=True, text=True).stdout)
assert abs(float(d["format"]["duration"]) - 2 - estudio.FIM) < 0.2 and {s["codec_type"] for s in d["streams"]} == {"video", "audio"}, d
pede("POST", "/api/frase", {"id": i, "frase": "Outra; frase, com 'aspas' e \\ barra"}); assert espera(i)["fase"] == "pronto"
assert pede("GET", f"/arquivo/{i}/video.mp4")[1] != v1
for p in (f"/arquivo/{i}/estado.json", f"/arquivo/{i}/../{i}/video.mp4", "/arquivo/../../etc/passwd"):
    assert pede("GET", p)[0] == 404, p
# sistema: o Codex não faz o quadro final, ele sai do print de verdade
assert pede("POST", "/api/criar", {"estilo": "livre", "foto": foto})[0] == 400
_, r = pede("POST", "/api/criar", {"estilo": "sistema", "foto": foto}); j = espera(r["id"]); assert j["fase"] == "storyboard_pronto", j
assert (T / "jobs" / r["id"] / "quadro-4.png").is_file()
assert pede("POST", "/api/video", {"id": r["id"]})[0] == 200 and espera(r["id"])["fase"] == "pronto"
# vários prints com narração: cada print vira uma tela, a voz não é gerada de novo à toa e a falha dela não perde o vídeo
def dur(i): return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(T / "jobs" / i / "video.mp4")], capture_output=True, text=True).stdout)
for ruim in ({"fotos": []}, {"fotos": [foto] * 7}, {"fotos": [foto, "lixo"]}, {"fotos": [foto], "voz": "sukuna"}):
    assert pede("POST", "/api/criar", {"estilo": "sistema", **ruim})[0] == 400, ruim
_, r = pede("POST", "/api/criar", {"estilo": "apresentacao_sistema", "fotos": [foto] * 3, "voz": "simpatica"}); n = r["id"]; j = espera(n)
assert j["fase"] == "storyboard_pronto" and len(j["telas"]) == 3 and len(j["narracao"]) == 5 and j["telas"][1]["y"] == 1.0, j
assert j["narracao"][0].endswith("lugar só."), j["narracao"]  # a frase final não é falada duas vezes
assert pede("GET", f"/arquivo/{n}/produto-3.jpg")[0] == 200
assert pede("POST", "/api/video", {"id": n, "narracao": ["x"]})[0] == 400
assert pede("POST", "/api/video", {"id": n})[0] == 200; j = espera(n); assert j["fase"] == "pronto" and not j["aviso"], j
assert dur(n) > 2 + 3 * 3.5 + 3 + 1, dur(n)  # a abertura é mais longa que o clipe de mentira
conta = T / "jobs" / n / "conta.txt"
pede("POST", "/api/frase", {"id": n, "frase": "Outra"}); assert espera(n)["fase"] == "pronto" and conta.read_text() == "simpatica\n"
pede("POST", "/api/frase", {"id": n, "narracao": ["Oi {gente}.", "", "Só a dois.", "", "Fim."], "voz": "jovem", "musica": False}); j = espera(n); assert j["fase"] == "pronto" and conta.read_text() == "simpatica\njovem\n", j
os.environ["FALSA"] = estudio.ENV["FALSA"] = "x"; pede("POST", "/api/frase", {"id": n, "voz": "varejo"}); j = espera(n); assert j["fase"] == "pronto" and "sem voz" in j["aviso"], j
assert set(estudio.EXPLICA) == {*estudio.ESTILOS, *estudio.IMAGENS}
# só imagem: quantidade certa, mudança vira mais uma e a original fica, e não vira vídeo
# Aprendizado: entra no pedido seguinte e pode ser apagado
assert pede("POST", "/api/licao", {"texto": " "})[0] == 400
assert pede("POST", "/api/licao", {"texto": "câmera mais parada"})[1]["licoes"] == ["câmera mais parada"]
_, r = pede("POST", "/api/criar", {"estilo": "img_cuidado", "fotos": [], "formato": "1:1"}); espera(r["id"]); assert "câmera mais parada" in (T / "pedido.txt").read_text()
assert pede("POST", "/api/refazer", {"id": r["id"]})[0] == 200; espera(r["id"])  # sem foto também refaz
assert pede("POST", "/api/licao", {"texto": "câmera mais parada", "apagar": True})[1]["licoes"] == []
# Cuidado: a foto é opcional, e o Muse recebe só as cenas
for est, mais in (("cuidado", {}), ("cuidado", {"fotos": [foto]}), ("img_cuidado", {"fotos": [], "formato": "4:5"})):
    cod, r = pede("POST", "/api/criar", {"estilo": est, "fotos": [], **mais}); assert cod == 200, r
    j = espera(r["id"]); assert j["fase"] in ("storyboard_pronto", "imagens_prontas") and j["fotos"] == len(mais.get("fotos", [])), j
    if est == "cuidado" and not mais:
        assert pede("POST", "/api/video", {"id": r["id"]})[0] == 200; j = espera(r["id"]); assert j["fase"] == "pronto", j
assert pede("POST", "/api/criar", {"estilo": "img_angulos", "foto": foto})[0] == 400  # falta o formato
_, r = pede("POST", "/api/criar", {"estilo": "img_angulos", "foto": foto, "formato": "1:1"}); i2 = r["id"]; j = espera(i2)
assert j["fase"] == "imagens_prontas" and len(j["quadros"]) == 4, j
assert pede("POST", "/api/video", {"id": i2})[0] == 400
for ruim in ({"n": 9, "pedido": "x"}, {"n": 1, "pedido": " "}, {"n": "../x", "pedido": "x"}):
    assert pede("POST", "/api/mudar", {"id": i2, **ruim})[0] == 400, ruim
assert pede("POST", "/api/mudar", {"id": i2, "n": 2, "pedido": "fundo azul"})[0] == 200; j = espera(i2); assert len(j["quadros"]) == 5, j
assert pede("GET", f"/arquivo/{i2}/quadro-5.png")[0] == 200
pede("POST", "/api/mudar", {"id": i2, "n": 2, "pedido": "QUEBRA"}); j = espera(i2); assert j["fase"] == "erro" and len(j["quadros"]) == 5, j
assert pede("POST", "/api/mudar", {"id": i, "n": 1, "pedido": "x"})[0] == 400  # trabalho de vídeo
# limite do Codex vira aviso claro; reinício no meio não deixa trabalho preso
_, r = pede("POST", "/api/criar", {"estilo": "ugc", "foto": foto, "pedido": "FALHA"}); j = espera(r["id"]); assert j["fase"] == "erro" and "limite" in j["erro"], j
f = T / "jobs" / i / "estado.json"; f.write_text(json.dumps({**json.loads(f.read_text()), "fase": "video"}))
assert estudio.Estudio().jobs[i]["fase"] == "erro"
estudio.shutil.rmtree(T)
print("tudo certo")

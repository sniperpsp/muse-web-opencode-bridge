#!/usr/bin/env python3
"""Liga o pool (Docker/WSL) à IA local do Windows, que só escuta em 127.0.0.1:8095.

O WSL não alcança o 127.0.0.1 do Windows. Cada conexão abre um python.exe do Strata, que conecta lá e repassa os bytes.
Escuta só na rede do Docker (172.17.0.1): nem a rede da casa nem a internet alcançam.
"""
import asyncio
import glob
import os

ESCUTA = (os.environ.get("ESCUTA", "172.17.0.1"), int(os.environ.get("PORTA", "8095")))
ALVO = int(os.environ.get("ALVO", "8095"))
EXE = os.environ.get("PY_WINDOWS") or next(iter(glob.glob("/mnt/c/Users/*/AppData/Local/Strata/terminal/current/python/python.exe")), "")
REPASSE = f"""
import os,socket,threading
s=socket.create_connection(('127.0.0.1',{ALVO}),5); s.settimeout(None)
def sobe():
    while True:
        b=os.read(0,65536)
        if not b: break
        s.sendall(b)
    os._exit(0)
threading.Thread(target=sobe,daemon=True).start()
while True:
    b=s.recv(65536)
    if not b: break
    while b: b=b[os.write(1,b):]
os._exit(0)
"""


async def copia(de, para):
    try:
        while b := await de.read(65536):
            para.write(b)
            await para.drain()
    except (ConnectionError, BrokenPipeError):
        pass


async def atende(leitor, escritor):
    p = None
    try:
        p = await asyncio.create_subprocess_exec(EXE, "-I", "-u", "-c", REPASSE, cwd="/mnt/c", stdin=asyncio.subprocess.PIPE,
                                                 stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        lados = [asyncio.create_task(copia(leitor, p.stdin)), asyncio.create_task(copia(p.stdout, escritor))]
        # Um lado fechou (resposta acabou ou o cliente desistiu): encerra os dois, para a IA parar de gerar.
        await asyncio.wait(lados, return_when=asyncio.FIRST_COMPLETED)
        for t in lados:
            t.cancel()
    except OSError as x:
        print("ponte:", x, flush=True)
    finally:
        if p:
            if p.stdin:
                p.stdin.close()
            try:
                await asyncio.wait_for(p.wait(), 3)
            except asyncio.TimeoutError:
                p.kill()
        escritor.close()


async def main():
    if not EXE:
        raise SystemExit("Não achei o python.exe do Strata.")
    srv = await asyncio.start_server(atende, *ESCUTA)
    print("ponte em %s:%d" % ESCUTA, flush=True)
    await srv.serve_forever()


asyncio.run(main())

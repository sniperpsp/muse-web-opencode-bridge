#!/usr/bin/env python3
"""Foto do produto -> storyboard (Codex) -> vídeo vertical de 10 s (Muse) -> frase na tela (ffmpeg).

A tela é a página Vídeos do painel do pool. Sem porta: atende num soquete de arquivo que só este usuário abre.
Roda na máquina, e não no contêiner do pool, porque o Codex e o login dele estão aqui. Um trabalho por vez.
"""
import base64
import glob
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import textwrap
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).resolve().parent
SOQUETE = Path(os.environ.get("SOQUETE", str(Path.home() / ".config/colab-painel/sock/video.sock")))  # mesma pasta que o pool já enxerga
PASTA = Path(os.environ.get("PASTA", str(Path.home() / "videos-pool")))
# O systemd não carrega o nvm: acha o Codex mais novo e põe a pasta dele (com o node) no PATH.
CODEX = os.environ.get("CODEX_BIN") or shutil.which("codex") or max(glob.glob(str(Path.home() / ".nvm/versions/node/*/bin/codex")), key=os.path.getmtime, default="codex")
MUSE = os.environ.get("MUSE_MIDIA", str(AQUI.parent / "muse/scripts/muse-midia.py"))
FONTE = next((f for f in ("/mnt/c/Windows/Fonts/segoeuib.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf") if os.path.exists(f)), "")
ENV = {**os.environ, "PATH": f"{Path(CODEX).parent}:{os.environ.get('PATH', '/usr/bin:/bin')}", "NO_COLOR": "1"}
MAX_FOTO = 15 * 1024 * 1024
QUADROS = 3  # o Muse aceita 4 imagens: 3 cenas + o quadro final, que segura a textura e a forma
FIM = 3  # segundos do quadro final: vai direto do Codex para o vídeo, porque o Muse redesenha a textura no close

# Cada estilo é só um pedido: o "/ai storyboard for brand shoot" do Codex também chega ao modelo como texto comum.
ESTILOS = {
    "campanha": ("Campanha da marca", "AI storyboard for brand shoot: ensaio de marca elegante. Produto em destaque, detalhe do material e alguém usando com naturalidade."),
    "ugc": ("UGC: gravado por cliente", "AI storyboard for UGC ad: parece gravado no celular por uma pessoa comum, em casa ou na rua. Câmera na mão, luz do dia, gesto espontâneo, nada de estúdio."),
    "unboxing": ("Abrindo a caixa", "AI storyboard for unboxing video: mãos abrindo uma embalagem neutra, o produto aparecendo e o primeiro uso. Visto de cima e de perto."),
    "detalhe": ("Produto em close", "AI storyboard for product macro video: só o produto, sem pessoas. Closes do material, luz lateral que passeia pela textura e uma vista final completa."),
    "comida": ("Comida que dá fome", "AI storyboard for food commercial: closes apetitosos, vapor, corte, molho ou queijo em movimento e a primeira garfada ou mordida."),
    "look": ("Roupa e acessório no corpo", "AI storyboard for fashion lookbook: pessoa adulta usando a peça, caimento em movimento, detalhe do tecido e pose final confiante."),
    "passos": ("Passo a passo de uso", "AI storyboard for how-to video: três passos claros de como usar o produto, com as mãos em ação e o resultado no fim."),
    "lugar": ("Espaço ou loja", "AI storyboard for location tour: o lugar da foto apresentado em três pontos de vista, entrada, detalhe e clima geral, sem mudar a arquitetura."),
    "sistema": ("Sistema ou site (mande um print)", "AI storyboard for SaaS product ad: pessoa adulta resolvendo o trabalho com o sistema no notebook. Cena 1, a correria de antes; cena 2, usando o sistema com calma; cena 3, o alívio com tudo em ordem."),
    "app": ("Aplicativo de celular (mande um print)", "AI storyboard for mobile app ad: pessoa adulta usando o aplicativo no dia a dia, com o celular na mão, em três momentos: a necessidade, o toque na tela e a satisfação."),
    "servico": ("Prestação de serviço", "AI storyboard for local service ad: profissional adulto chegando, trabalhando com capricho e o resultado entregue ao cliente."),
    "curso": ("Curso ou aula", "AI storyboard for online course ad: aluno adulto estudando em casa, um momento de descoberta e a prática do que aprendeu."),
    "antes_depois": ("Antes e depois", "AI storyboard for before and after ad: o problema, o produto ou serviço em ação e o ambiente arrumado no fim. Só para objetos e lugares, nunca para corpo ou saúde."),
    "beleza": ("Beleza e cuidados", "AI storyboard for beauty ad: textura do produto em close, aplicação com gesto delicado em pessoa adulta e um momento de bem-estar. Sem mostrar antes e depois."),
    "fitness": ("Academia e esporte", "AI storyboard for fitness ad: pessoa adulta treinando com energia, detalhe do esforço e a comemoração no fim. Luz marcada e movimento forte."),
    "pet": ("Mundo pet", "AI storyboard for pet product ad: um bichinho curioso, usando o produto, e o carinho com o dono."),
    "carro": ("Carro ou moto", "AI storyboard for automotive ad: detalhe da lataria com luz passando, o veículo em movimento na estrada e a chegada. Direção segura."),
    "evento": ("Evento ou data comemorativa", "AI storyboard for celebration ad: preparação, o momento da festa com gente adulta reunida e o detalhe do produto no clima da data."),
    "explodida": ("Vista explodida: peças se juntam", "AI storyboard for exploded view product video: as partes visíveis do produto flutuando separadas no ar, depois se aproximando e por fim o produto montado. Fundo limpo de estúdio. Use só partes que dá para ver na foto; não invente mecanismo interno."),
    "splash": ("Splash: água e ingredientes no ar", "AI storyboard for splash product video: o produto no centro, água ou ingredientes que combinam com ele explodindo em volta em câmera lenta, e as gotas assentando."),
    "gigante": ("Produto gigante na cidade", "AI storyboard for giant product CGI ad: o produto do tamanho de um prédio no meio de uma cidade brasileira, gente olhando com espanto, e a vista aérea. Realista, como anúncio em 3D."),
    "miniatura": ("Mundo em miniatura", "AI storyboard for miniature world ad: trabalhadores minúsculos cuidando do produto como se fosse uma obra, em maquete com foco raso, e a equipe comemorando em cima dele."),
    "corte": ("Cortado ao meio", "AI storyboard for cross-section product video: o produto inteiro, o corte limpo ao meio e as camadas de dentro em close. Se o interior não for conhecido, mostre o próprio material maciço, sem inventar tecnologia."),
    "livre": ("Do meu jeito (descreva abaixo)", "AI storyboard for short vertical ad, seguindo o pedido da pessoa."),
}
# Só imagem: (nome, pedido, quantas imagens).
IMAGENS = {
    "img_explodida": ("Vista explodida", "Vista explodida isométrica em 3D: as partes visíveis do produto separadas, flutuando alinhadas sobre fundo limpo, com linhas-guia finas. Use só partes que dá para ver na foto; não invente mecanismo interno.", 1),
    "img_knolling": ("Peças organizadas, vistas de cima", "Flat lay estilo knolling: o produto e os itens que combinam com ele, alinhados em ângulos retos, vistos exatamente de cima, luz de estúdio.", 1),
    "img_camadas": ("Camadas em 3D", "A imagem dividida em 4 placas empilhadas em perspectiva 3D, com espaço entre elas: fundo, luz e sombras, produto, elementos gráficos.", 1),
    "img_blueprint": ("Desenho técnico (blueprint)", "Desenho técnico estilo blueprint, linhas brancas sobre azul, com vistas frontal, lateral e superior. Linhas de cota sem números: só escreva medidas que estejam no pedido da pessoa.", 1),
    "img_angulos": ("Vários ângulos", "O mesmo produto em 4 imagens, mesma luz e fundo neutro: 1 de frente, 2 de lado, 3 de trás, 4 de cima.", 4),
    "img_gigante": ("Produto gigante na cidade", "O produto do tamanho de um prédio no meio de uma cidade brasileira, com gente e carros em volta para dar escala. Foto realista.", 1),
    "img_splash": ("Splash", "O produto no centro com água ou ingredientes que combinam com ele explodindo em volta, congelados no ar. Foto de alta velocidade.", 1),
    "img_corte": ("Cortado ao meio", "O produto cortado ao meio com corte limpo, mostrando as camadas de dentro. Se o interior não for conhecido, mostre o próprio material maciço.", 1),
    "img_miniatura": ("Mundo em miniatura", "Pessoas em miniatura trabalhando em cima do produto como se fosse uma obra, estilo maquete, foco raso.", 1),
    "img_embalagem": ("Embalagem em 3 cores", "Uma embalagem premium para o produto, em 3 imagens: a mesma embalagem em três versões de cor, sem marca inventada e com área lisa para o logotipo.", 3),
    "img_anuncios": ("4 versões de anúncio", "4 anúncios do produto, um por imagem: 1 minimalista, 2 luxo, 3 divertido, 4 natural. Deixe espaço livre para texto.", 4),
    "img_livre": ("Do meu jeito (descreva abaixo)", "Uma imagem do produto seguindo o pedido da pessoa.", 1),
}
FORMATOS = ("4:5", "1:1", "9:16", "16:9")
MAX_IMAGENS = 9  # com as versões alteradas
# Nestes a foto é um print: a IA embaralha os textos da tela, então o quadro final usa o print de verdade.
TELA = {"sistema", "app"}


class Erro(Exception):
    pass


def roda(args, espera, entrada=None, cwd=None):
    try:
        return subprocess.run(args, input=entrada, cwd=cwd, env=ENV, capture_output=True, text=True, errors="replace", timeout=espera,
                              **({} if entrada is not None else {"stdin": subprocess.DEVNULL}))
    except subprocess.TimeoutExpired:
        raise Erro(f"Passou de {espera // 60} minutos e foi interrompido. Tente de novo.")
    except OSError as x:
        raise Erro(f"Não consegui abrir o programa: {x}")


def texto(v, maximo):
    return re.sub(r"\s+", " ", v if isinstance(v, str) else "").strip()[:maximo]


def pedido_codex(j):
    extra = f"\nPedido da pessoa (vale para cenário, público e clima): {j['pedido']}" if j["pedido"] else ""
    tela = j["estilo"] in TELA
    nomes = ", ".join(f"quadro-{i}.png" for i in range(1, QUADROS + (1 if tela else 2)))
    oque = ("é um print do sistema: use só para entender o que ele faz e as cores. Nas cenas, o aparelho aparece de lado, de costas ou com a tela desfocada, nunca com texto legível" if tela
            else "é o produto: preserve forma, cor, textura e marcas existentes, sem inventar logotipo")
    final = "" if tela else f"Gere também um último quadro, quadro-{QUADROS + 1}.png, no mesmo lugar e luz: só o produto inteiro e bem nítido, na metade de baixo, com a metade de cima limpa.\n"
    return f"""{ESTILOS[j['estilo']][1]}{extra}

A imagem anexada (produto.jpg) {oque}.
1. Crie um storyboard de {QUADROS} quadros para um vídeo vertical de 10 segundos de venda no Instagram.
2. Gere cada quadro SEPARADO com a ferramenta de imagem embutida (image_gen), foto realista VERTICAL 9:16, {"no clima e nas cores de" if tela else "usando como referência"} produto.jpg, sem texto na imagem. Mesma luz, mesmo lugar e, se houver gente, a mesma pessoa adulta fictícia com a mesma roupa em todos. Não recrie pessoa real que apareça na foto.
{final}3. Copie os arquivos para esta pasta como {nomes}.
4. Grave storyboard.json: {{"titulo": "...", "frase": "frase curta de venda", "quadros": [{{"cena": "o que aparece", "movimento": "o que se mexe e como a câmera anda"}}]}}, com {QUADROS} itens em "quadros" (sem o último), tudo em português do Brasil, sem marcar tempos nem falar do quadro final. Escreva "a câmera", nunca "o celular", para quem filma. Não invente preço, prazo, número, promessa de resultado nem depoimento.
Não leia skills nem outros arquivos, não faça perguntas e não use outra forma de gerar imagem."""


REGRAS_IMAGEM = "Preserve forma, cor, textura e marcas existentes do produto, sem inventar logotipo, preço, número nem promessa. Não recrie pessoa real que apareça na foto. Não leia skills nem outros arquivos, não faça perguntas e não use outra forma de gerar imagem."


def pedido_imagens(j):
    _, oque, n = IMAGENS[j["estilo"]]
    extra = f"\nPedido da pessoa: {j['pedido']}" if j["pedido"] else ""
    return f"""{oque}{extra}

A imagem anexada (produto.jpg) é o produto.
1. Gere {n} imagem(ns), cada uma em arquivo SEPARADO, com a ferramenta de imagem embutida (image_gen), no formato {j['formato']}, usando produto.jpg como referência. Sem texto na imagem, salvo o que o pedido da pessoa mandar escrever.
2. Copie para esta pasta como {", ".join(f"quadro-{i}.png" for i in range(1, n + 1))}.
3. Grave storyboard.json: {{"titulo": "título curto", "quadros": [{{"cena": "o que aparece", "movimento": ""}}]}}, com {n} item(ns) em "quadros", em português do Brasil.
{REGRAS_IMAGEM}"""


def pedido_mudanca(novo, mudanca):
    return f"""Edite a imagem anexada com a ferramenta de imagem embutida (image_gen). Mude SÓ isto: {mudanca}
Todo o resto fica igual: enquadramento, formato, luz, cores, fundo e produto, fora o que o pedido mandar mudar. Não gere uma imagem nova do zero.
Copie o resultado para esta pasta como {novo}. {REGRAS_IMAGEM}"""


def pedido_muse(j):
    cenas = " ".join(f"Cena {i}: {q['cena']} {q['movimento']}" for i, q in enumerate(j["quadros"], 1))
    return (f"Gere um vídeo vertical 9:16 de 10 segundos para venda no Instagram, a partir das imagens anexadas. As {QUADROS} primeiras são as cenas, nesta ordem. "
            + ("" if j["estilo"] in TELA else "A última mostra o produto exato: copie dela a forma, a cor e a textura, sem mudar o desenho. ") +
            f"{cenas} Cortes secos, uma cena por vez em tela cheia, nunca em grade. Mesma pessoa, mesma roupa e mesmo lugar em todas. "
            "Ninguém segura câmera nem celular que não esteja nas cenas. Movimento natural, som ambiente do lugar. Sem texto escrito, sem legenda e sem logotipo novo.")


def por_frase(pasta, frase):
    """bruto.mp4 + frase -> video.mp4. A IA erra letras, então o texto entra aqui e dá para trocar sem gerar o vídeo de novo."""
    frase = "".join(c for c in frase if ord(c) < 0x2190)  # a fonte não tem emoji: viraria um quadrado
    s = json.loads(roda(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", "bruto.mp4"], 30, cwd=pasta).stdout or "{}")
    if not s.get("streams"):
        raise Erro("O vídeo que o Muse entregou veio estragado. Gere de novo.")
    inicio = float(s["format"]["duration"])
    filtros = []
    for i, linha in enumerate(textwrap.wrap(frase, 20)[:4]):
        (pasta / f"linha-{i}.txt").write_text(linha, encoding="utf-8")
        # Só no quadro final, que tem a metade de cima livre: nas cenas tapava rosto. 20% da altura: abaixo da faixa que o Instagram cobre.
        filtros.append(f"drawtext=fontfile={FONTE}:textfile=linha-{i}.txt:expansion=none:enable='gte(t,{inicio})':fontsize=h/21:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=14:x=(w-text_w)/2:y=h*0.2+{i}*h/14")
    novo = pasta / "video.novo.mp4"
    total = inicio + FIM
    som = "0:a" if any(x["codec_type"] == "audio" for x in s["streams"]) else "2:a"
    grafo = (f"[0:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,fps=24,setsar=1[a];"
             f"[1:v]scale=1440:2560:force_original_aspect_ratio=increase,crop=1440:2560,zoompan=z='1+0.001*on':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={int(FIM * 24)}:s=720x1280:fps=24,setsar=1[b];"
             f"[a][b]concat=n=2:v=1,{','.join(filtros) or 'null'}[v];"
             # o som do lugar recomeça baixinho no quadro final, para não acabar no mudo
             f"[{som}]aloop=loop=1:size=2147483647,atrim=0:{total},loudnorm=I=-14:TP=-1.5,afade=t=out:st={total - 1}:d=1[s]")
    r = roda(["ffmpeg", "-v", "error", "-y", "-i", "bruto.mp4", "-i", f"quadro-{QUADROS + 1}.png", "-f", "lavfi", "-t", "1", "-i", "anullsrc=r=48000:cl=stereo",
              "-filter_complex", grafo, "-map", "[v]", "-map", "[s]", "-t", str(total), "-ar", "48000", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", novo.name], 180, cwd=pasta)
    for f in pasta.glob("linha-*.txt"):
        f.unlink()
    if r.returncode:
        print("ffmpeg:", r.stderr[-800:], flush=True)
        raise Erro("Não consegui colocar a frase no vídeo.")
    novo.replace(pasta / "video.mp4")


class Estudio:
    def __init__(self):
        PASTA.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.trava = threading.Lock()
        self.jobs = {}
        for f in PASTA.glob("*/estado.json"):
            try:
                j = json.loads(f.read_text(encoding="utf-8"))
                if j["fase"] in ("storyboard", "video", "frase"):
                    j.update(fase="erro", erro="O computador reiniciou no meio. Tente de novo.")
                self.jobs[j["id"]] = j
            except (ValueError, KeyError):
                print("estado ilegível:", f, flush=True)

    def muda(self, j, **k):
        j.update(k, mudou=time.time())
        f = PASTA / j["id"] / "estado.json"
        t = f.with_suffix(".tmp")
        t.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
        t.replace(f)

    def ver(self):
        return {"agora": time.time(), "estilos": {k: v[0] for k, v in ESTILOS.items()}, "imagens": {k: v[0] for k, v in IMAGENS.items()}, "formatos": FORMATOS, "max_imagens": MAX_IMAGENS, "trabalhos": [{**j, "tem_video": (PASTA / j["id"] / "video.mp4").is_file()} for j in sorted(self.jobs.values(), key=lambda j: -j["criado"])[:30]]}

    def acha(self, b, *precisa):
        j = self.jobs.get(b.get("id")) if isinstance(b.get("id"), str) else None
        if not j:
            raise Erro("Não achei esse vídeo.")
        if not all((PASTA / j["id"] / p).is_file() for p in precisa):
            raise Erro("Falta uma etapa antes dessa.")
        return j

    def comeca(self, j, fase, alvo):
        """Um por vez: o Codex e o Muse usam as contas pessoais do dono, sem lotes."""
        with self.trava:
            if any(x["fase"] in ("storyboard", "video", "frase") for x in self.jobs.values()):
                raise Erro("Já tem um vídeo sendo feito. Espere terminar.")
            self.jobs[j["id"]] = j
            self.muda(j, fase=fase, erro="", desde=time.time())

        def corre():
            try:
                alvo(j, PASTA / j["id"])
            except Erro as x:
                self.muda(j, fase="erro", erro=str(x))
            except Exception as x:
                print("erro:", repr(x), flush=True)
                self.muda(j, fase="erro", erro="Algo falhou aqui dentro. Veja: journalctl --user -u video-painel")
        threading.Thread(target=corre, daemon=True).start()
        return {"id": j["id"]}

    def criar(self, b):
        if not isinstance(b.get("estilo"), str) or b["estilo"] not in {**ESTILOS, **IMAGENS}:
            raise Erro("Escolha um estilo da lista.")
        so_imagem = b["estilo"] in IMAGENS
        if so_imagem and b.get("formato") not in FORMATOS:
            raise Erro("Escolha o formato da imagem.")
        if b["estilo"] in ("livre", "img_livre") and not texto(b.get("pedido"), 600):
            raise Erro("Nesse estilo, descreva o que você quer.")
        try:
            dados = base64.b64decode(re.sub(r"^data:[\w/+.-]+;base64,", "", b.get("foto") or ""), validate=True)
        except ValueError:
            raise Erro("A foto chegou estragada. Escolha de novo.")
        if len(dados) > MAX_FOTO:
            raise Erro("A foto pode ter até 15 MB.")
        # Só imagem de verdade chega ao ffmpeg: ele abriria listas e endereços de outros formatos.
        formato = "png_pipe" if dados[:8] == b"\x89PNG\r\n\x1a\n" else "jpeg_pipe" if dados[:3] == b"\xff\xd8\xff" else "webp_pipe" if dados[:4] == b"RIFF" and dados[8:12] == b"WEBP" else ""
        if not formato:
            raise Erro("Use uma foto JPG, PNG ou WebP.")
        i = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
        p = PASTA / i
        p.mkdir(mode=0o700)
        (p / "original").write_bytes(dados)
        r = roda(["ffmpeg", "-v", "error", "-y", "-f", formato, "-i", "original", "-vf", "scale='min(1600,iw)':'min(1600,ih)':force_original_aspect_ratio=decrease", "-frames:v", "1", "-q:v", "2", "produto.jpg"], 60, cwd=p)
        (p / "original").unlink()
        if r.returncode:
            shutil.rmtree(p)
            raise Erro("Não consegui abrir essa foto.")
        j = {"id": i, "criado": time.time(), "estilo": b["estilo"], "pedido": texto(b.get("pedido"), 600), "titulo": "", "frase": "", "quadros": [], "versao": 0,
             "so_imagem": so_imagem, "formato": b["formato"] if so_imagem else "9:16"}
        try:
            return self.refazer(j)
        except Erro:
            shutil.rmtree(p)
            raise

    def refazer(self, j):
        return self.comeca(j, "storyboard", self.imagens if j.get("so_imagem") else self.storyboard)

    def codex(self, p, pedido, nomes, itens, foto="produto.jpg"):
        """Roda o Codex e confere se saíram os arquivos `nomes` e, se itens > 0, o storyboard.json com essa quantidade."""
        r = roda([CODEX, "exec", "--skip-git-repo-check", "--ephemeral", "--ignore-rules", "-s", "workspace-write", "-C", str(p), "-i", foto, "--json", "-"], 900, pedido, p)
        # O modelo às vezes esquece de copiar: as imagens também ficam na pasta do próprio Codex.
        t = re.search(r'"thread_id":"([\w-]+)"', r.stdout)
        geradas = sorted((Path.home() / ".codex/generated_images" / t[1]).glob("*.png"), key=os.path.getmtime) if t else []
        quadros = [p / n for n in nomes]
        if not all(q.is_file() for q in quadros) and len(geradas) == len(quadros):
            for g, q in zip(geradas, quadros):
                shutil.copy(g, q)
        s, cenas = {}, []
        try:
            if itens:
                s = json.loads((p / "storyboard.json").read_text(encoding="utf-8"))
                cenas = [{"cena": texto(q.get("cena"), 400), "movimento": texto(q.get("movimento"), 400)} for q in s["quadros"]]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            s, cenas = {}, []
        if len(cenas) != itens or not all(q.is_file() for q in quadros):
            print("codex:", r.returncode, r.stdout[-1500:], r.stderr[-800:], flush=True)
            dica = "O limite do seu plano do Codex acabou por agora." if re.search(r"usage limit|rate limit|quota", r.stdout + r.stderr, re.I) else "O Codex não entregou todas as imagens."
            raise Erro(dica + " Tente de novo mais tarde ou mude o pedido.")
        return s, cenas

    def imagens(self, j, p):
        for f in [*p.glob("quadro-*.png"), p / "storyboard.json"]:
            f.unlink(missing_ok=True)
        self.muda(j, titulo="", quadros=[])
        n = IMAGENS[j["estilo"]][2]
        s, cenas = self.codex(p, pedido_imagens(j), [f"quadro-{i}.png" for i in range(1, n + 1)], n)
        self.muda(j, fase="imagens_prontas", titulo=texto(s.get("titulo"), 120), quadros=cenas, versao=int(time.time()))

    def mudar(self, b):
        """Muda uma parte de uma imagem. A original fica: o resultado entra como mais uma."""
        n = b.get("n")
        if type(n) is not int or not 1 <= n <= MAX_IMAGENS:
            raise Erro("Escolha a imagem.")
        j, mudanca = self.acha(b, f"quadro-{n}.png"), texto(b.get("pedido"), 600)
        if not j.get("so_imagem"):
            raise Erro("Isso só vale para imagens.")
        if not mudanca:
            raise Erro("Escreva o que mudar na imagem.")
        if len(j["quadros"]) >= MAX_IMAGENS:
            raise Erro(f"Já são {MAX_IMAGENS} imagens aqui. Crie um trabalho novo.")

        def alvo(j, p):
            novo = f"quadro-{len(j['quadros']) + 1}.png"
            (p / novo).unlink(missing_ok=True)
            self.codex(p, pedido_mudanca(novo, mudanca), [novo], 0, f"quadro-{n}.png")
            self.muda(j, fase="imagens_prontas", quadros=[*j["quadros"], {"cena": f"Imagem {n} com a mudança: {mudanca}", "movimento": ""}])
        return self.comeca(j, "storyboard", alvo)

    def storyboard(self, j, p):
        for f in [*p.glob("quadro-*.png"), *p.glob("*.mp4"), p / "storyboard.json"]:
            f.unlink(missing_ok=True)
        self.muda(j, titulo="", quadros=[])
        nomes = [f"quadro-{i}.png" for i in range(1, QUADROS + (1 if j["estilo"] in TELA else 2))]
        s, cenas = self.codex(p, pedido_codex(j), nomes, QUADROS)
        if j["estilo"] in TELA:
            r = roda(["ffmpeg", "-v", "error", "-y", "-i", "produto.jpg", "-filter_complex",
                      "[0]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=40:3,eq=brightness=-0.15[f];"
                      "[0]scale=980:1150:force_original_aspect_ratio=decrease[t];[f][t]overlay=(W-w)/2:620+(1150-h)/2", "-frames:v", "1", f"quadro-{QUADROS + 1}.png"], 60, cwd=p)
            if r.returncode:
                raise Erro("Não consegui montar o quadro final com o seu print.")
        self.muda(j, fase="storyboard_pronto", titulo=texto(s.get("titulo"), 120), frase=j["frase"] or texto(s.get("frase"), 88), quadros=cenas, versao=int(time.time()))

    def video(self, j, p):
        # A referência do produto é o quadro final, e não a foto original: o Muse já transformou a foto de fundo branco em cena.
        refs = [x for i in range(1, QUADROS + (1 if j["estilo"] in TELA else 2)) for x in ("--ref", f"quadro-{i}.png")]
        r = roda([sys.executable, "-B", MUSE, "video", pedido_muse(j), *refs, "--size", "9:16", "--seconds", "10", "--saida", ".", "--nome", "muse"], 1900, cwd=p)
        feito = sorted(p.glob("muse-*.mp4"), key=os.path.getmtime)
        if not feito:
            print("muse:", r.stderr[-800:], flush=True)
            raise Erro("O Muse não entregou o vídeo. " + texto((r.stderr.strip().splitlines() or [""])[-1], 300))
        feito[-1].replace(p / "bruto.mp4")
        for f in feito[:-1]:
            f.unlink()
        self.frase(j, p)

    def frase(self, j, p):
        por_frase(p, j["frase"])
        self.muda(j, fase="pronto")

    def arquivo(self, caminho):
        m = re.fullmatch(r"/arquivo/(\d{8}-\d{6}-[0-9a-f]{6})/(produto\.jpg|quadro-\d\.png|video\.mp4)", caminho)
        f = PASTA / m[1] / m[2] if m else None
        return (f, {"jpg": "image/jpeg", "png": "image/png", "mp4": "video/mp4"}[f.suffix[1:]]) if f and f.is_file() else (None, None)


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


def criar(e):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def manda(self, cod, corpo):
            b = json.dumps(corpo, ensure_ascii=False).encode()
            self.cabeca(cod, "application/json; charset=utf-8", len(b))
            self.wfile.write(b)

        def cabeca(self, cod, tipo, n):
            self.send_response(cod)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(n))
            self.end_headers()

        def do_GET(self):
            if self.path == "/api":
                return self.manda(200, e.ver())
            f, tipo = e.arquivo(self.path)
            if not f:
                return self.manda(404, {"erro": "Não encontrado."})
            with f.open("rb") as a:
                self.cabeca(200, tipo, os.fstat(a.fileno()).st_size)
                shutil.copyfileobj(a, self.wfile)

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > MAX_FOTO * 4 // 3 + 10000:
                    raise Erro("A foto pode ter até 15 MB.")
                b = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(b, dict):
                    raise Erro("Pedido inválido.")
                if self.path == "/api/criar":
                    r = e.criar(b)
                elif self.path == "/api/refazer":
                    r = e.refazer(e.acha(b, "produto.jpg"))
                elif self.path == "/api/mudar":
                    r = e.mudar(b)
                elif self.path == "/api/video":
                    j = e.acha(b, f"quadro-{QUADROS + 1}.png", "storyboard.json")
                    if j.get("so_imagem"):
                        raise Erro("Esse trabalho é só de imagem.")
                    r = e.comeca(j, "video", e.video)
                elif self.path == "/api/frase":
                    j = e.acha(b, "bruto.mp4")
                    r = e.comeca({**j, "frase": texto(b.get("frase"), 88)}, "frase", e.frase)
                else:
                    return self.manda(404, {"erro": "Não encontrado."})
                self.manda(200, r)
            except (Erro, ValueError) as x:
                self.manda(400, {"erro": str(x)})
            except Exception as x:
                print("erro:", repr(x), flush=True)
                self.manda(500, {"erro": "Erro interno."})

    return Servidor(str(SOQUETE), H)


if __name__ == "__main__":
    srv = criar(Estudio())
    print(f"atendendo em {SOQUETE}", flush=True)
    srv.serve_forever()

#!/usr/bin/env python3
"""Fotos ou prints -> storyboard e roteiro (Codex) -> clipe de 10 s (Muse) -> telas com zoom, narração, legenda e trilha (ffmpeg).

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

import tela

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
MAX_FOTOS = 6
VOZ = os.environ.get("VOZ_SH", "/mnt/e/skills/voz-thinkout/voz.sh")
VOZES = {"simpatica": "Simpática", "jovem": "Jovem", "varejo": "Varejo (animada)", "confiante": "Confiante", "rafa": "Rafa (só vídeos da ThinkOut)", "": "Sem narração"}
TRILHA = AQUI / "trilha.mp3"  # 64 s, a mesma base dos Reels; gerada por código, sem direito autoral de terceiros
FPS = 24
LADO = "1080:1920"
OCUPADO = ("storyboard", "video", "frase")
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
    "cuidado": ("Cuidado em casa (saúde e home care)", "AI storyboard for home healthcare brand film: um cuidado de saúde em casa, em três momentos: a profissional de enfermagem chega e é recebida com naturalidade; cuida e conversa, com atenção nas mãos e no olhar; a família retoma um gesto simples da rotina, mais tranquila."),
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
    "zoom": ("Zoom extremo", "AI storyboard for extreme zoom product ad: a câmera começa longe, com o ambiente inteiro, avança sem parar até o produto e termina num detalhe do material."),
    "raiox": ("Raio-x", "AI storyboard for x-ray product video: o produto normal, uma faixa de luz que passa e revela o contorno interno translúcido em azul, e o produto normal de novo. Só partes prováveis e simples; não invente tecnologia nem componente."),
    "apresentacao_sistema": ("Apresentação de site ou sistema (mande os prints)", "AI storyboard for SaaS presentation: pessoa adulta com o problema do dia a dia; a mesma pessoa usando o sistema com calma no notebook ou celular; o resultado na rotina dela."),
    "apresentacao_produto": ("Apresentação de produto", "AI storyboard for product presentation: o produto no ambiente em que é usado; detalhe do material e da função; alguém usando com naturalidade."),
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
    "img_raiox": ("Raio-x", "O produto em raio-x translúcido azul sobre fundo preto, com o contorno interno visível. Só partes prováveis e simples; não invente tecnologia nem componente.", 1),
    "img_cuidado": ("Cuidado em casa: 4 fotos", "4 fotos de cuidado de saúde em casa, com as mesmas pessoas e a mesma casa: 1 a chegada da profissional de enfermagem, 2 as mãos em um gesto de cuidado, 3 a conversa com a pessoa cuidada e a família, 4 um momento simples da rotina. Deixe uma área calma em cada foto para texto.", 4),
    "img_livre": ("Do meu jeito (descreva abaixo)", "Uma imagem do produto seguindo o pedido da pessoa.", 1),
}
FORMATOS = ("4:5", "1:1", "9:16", "16:9")
MAX_IMAGENS = 9  # com as versões alteradas
# Nestes a foto é um print: a IA embaralha os textos da tela, então o quadro final usa o print de verdade.
TELA = {"sistema", "app", "apresentacao_sistema"}
# Nestes o assunto é gente, não produto: a foto é opcional e serve só de referência de uniforme, ambiente e cores.
CUIDADO = {"cuidado", "img_cuidado"}
GENTE = "Fotografia documental realista, como a de um fotógrafo que passou o dia com a família: luz natural de janela, casa brasileira comum e vivida, com objetos do dia a dia, enquadramento simples, lente de 35 a 50 mm. Gente fictícia, adulta e brasileira, de idades, corpos e tons de pele variados: pele com poros, rugas e manchas, cabelo com fios soltos, mãos com marcas da idade, roupa com dobras. Emoção contida: olham uma para a outra ou para o que fazem, nunca para a câmera. Evite cara de banco de imagem: sorriso largo posado, pele lisa, todo mundo arrumado, casa de revista, luz de estúdio. A pessoa cuidada aparece com dignidade: vestida, confortável, participando. Sem ferida, sangue, agulha, nudez, choro nem sofrimento. A equipe é de enfermagem, com uniforme liso, sem logotipo nem texto, e procedimento só sugerido. Confira mãos, dedos e equipamentos antes de entregar."
# O que a pessoa lê ao escolher. A foto de exemplo de cada um fica em pool/public/exemplos/<id>.jpg.
EXPLICA = {
    "campanha": "Ensaio elegante: o produto em destaque, o detalhe do material e alguém usando. Para apresentar a marca.",
    "ugc": "Parece gravado no celular por um cliente de verdade, em casa ou na rua. Passa confiança.",
    "unboxing": "Mãos abrem a caixa, o produto aparece e vem o primeiro uso. Bom para loja virtual.",
    "detalhe": "Só o produto, bem de perto, com a luz passeando pela textura. Mostra qualidade.",
    "comida": "Vapor, corte, molho e a primeira mordida. Para restaurante, lanche e doce.",
    "look": "Uma pessoa usando a peça em movimento, com close do tecido. Para roupa e acessório.",
    "passos": "Três passos claros de como usar, com as mãos em ação e o resultado no fim.",
    "lugar": "Passeio pela loja, academia ou clínica da foto: entrada, detalhe e clima geral.",
    "sistema": "Curto e de venda: a correria de antes, a pessoa usando e o alívio. Depois entram os seus prints de verdade, com zoom.",
    "app": "Uma pessoa usando o aplicativo no dia a dia e, depois, as suas telas de verdade com zoom.",
    "servico": "O profissional chega, trabalha com capricho e entrega o resultado.",
    "cuidado": "A enfermagem chega, cuida e a família respira. Gente com cara de gente. Não precisa de foto: se mandar, serve de referência de uniforme e cores.",
    "curso": "Um aluno estudando, a hora em que ele entende e a prática do que aprendeu.",
    "antes_depois": "O problema, a solução em ação e tudo arrumado no fim. Só para objetos e lugares.",
    "beleza": "Textura do creme em close, aplicação delicada e bem-estar.",
    "fitness": "Treino com energia, detalhe do esforço e comemoração.",
    "pet": "Um bichinho curioso usando o produto e o carinho com o dono.",
    "carro": "Luz passando na lataria, o veículo na estrada e a chegada.",
    "evento": "A preparação, a festa com gente reunida e o produto no clima da data.",
    "explodida": "As peças flutuam separadas no ar e se juntam até montar o produto.",
    "splash": "Água ou ingredientes explodem em volta do produto em câmera lenta.",
    "gigante": "O produto do tamanho de um prédio no meio da cidade, com gente olhando espantada.",
    "miniatura": "Trabalhadores minúsculos cuidam do produto como se fosse uma obra.",
    "corte": "O produto é cortado ao meio e mostra as camadas de dentro.",
    "zoom": "A câmera começa longe e avança sem parar até um detalhe do produto.",
    "raiox": "Uma luz passa pelo produto e revela o interior em azul, como um raio-x.",
    "apresentacao_sistema": "Mais completa, para site ou reunião: o problema, cada tela explicada na narração com zoom, e o resultado. Mande de 2 a 6 prints.",
    "apresentacao_produto": "Mais completa: o produto no ambiente, os detalhes e alguém usando. Mande mais de um ângulo, se tiver.",
    "livre": "Você descreve a ideia e o Codex monta as cenas.",
    "img_explodida": "As peças separadas no ar, com linhas finas ligando cada uma.",
    "img_knolling": "O produto e os itens que combinam com ele, alinhados e vistos de cima.",
    "img_camadas": "A imagem separada em placas empilhadas: fundo, luz, produto e gráficos.",
    "img_blueprint": "Linhas brancas no fundo azul, com frente, lado e cima, como projeto de engenharia.",
    "img_angulos": "Quatro fotos separadas: frente, lado, trás e cima.",
    "img_gigante": "Uma foto do produto do tamanho de um prédio na cidade.",
    "img_splash": "O produto com água ou ingredientes congelados no ar.",
    "img_corte": "O produto cortado, com as camadas de dentro à mostra.",
    "img_miniatura": "Pessoas minúsculas trabalhando em cima do produto.",
    "img_embalagem": "A mesma embalagem em três cores, com espaço liso para o seu logo.",
    "img_anuncios": "Quatro anúncios: minimalista, luxo, divertido e natural, com espaço para texto.",
    "img_raiox": "O produto translúcido em azul, mostrando o contorno de dentro.",
    "img_cuidado": "Quatro fotos realistas da mesma família e da profissional, sem cara de banco de imagem. Não precisa de foto.",
    "img_livre": "Você descreve e o Codex cria a imagem.",
}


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


def fotos(j):
    return ["produto.jpg", *(f"produto-{i}.jpg" for i in range(2, j.get("fotos", 1) + 1))][:j.get("fotos", 1)]


def licoes():
    """O que o dono pediu para melhorar em vídeos anteriores. Vale para todos os próximos."""
    try:
        return json.loads((PASTA / "licoes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def aprendido():
    return "\nO dono já corrigiu vídeos anteriores. Siga sempre:\n" + "\n".join(f"- {x}" for x in licoes()) if licoes() else ""


def referencia(j):
    return ("As imagens anexadas (" + ", ".join(fotos(j)) + ") são só referência de uniforme, ambiente e cores. Não recrie as pessoas que aparecem nelas. " if j.get("fotos", 1) else "Não há imagem anexada: crie do zero. ") + GENTE


def pedido_codex(j):
    extra = f"\nPedido da pessoa (vale para cenário, público, clima e narração): {j['pedido']}" if j["pedido"] else ""
    extra += aprendido()
    print_, gente, n = j["estilo"] in TELA, j["estilo"] in CUIDADO, j.get("fotos", 1)
    nomes = ", ".join(f"quadro-{i}.png" for i in range(1, QUADROS + (1 if print_ else 2)))
    oque = ("As imagens anexadas são prints reais do sistema, nesta ordem: " + ", ".join(fotos(j)) + ". Use só para entender o que ele faz e as cores. Nas cenas, o aparelho aparece de lado, de costas ou com a tela desfocada, nunca com texto legível" if print_
            else referencia(j) if gente
            else "As imagens anexadas (" + ", ".join(fotos(j)) + ") mostram o produto: preserve forma, cor, textura e marcas existentes, sem inventar logotipo")
    final = "" if print_ else f"Gere também um último quadro, quadro-{QUADROS + 1}.png, com as mesmas pessoas e o mesmo lugar: um momento calmo, com elas na metade de baixo e a metade de cima limpa.\n" if gente else f"Gere também um último quadro, quadro-{QUADROS + 1}.png, no mesmo lugar e luz: só o produto inteiro e bem nítido, na metade de baixo, com a metade de cima limpa.\n"
    telas = (f"""
   "telas": exatamente {n} item(ns), um por print, na ordem: {{"fala": "uma frase de 8 a 16 palavras sobre o que essa tela faz para quem usa", "titulo": "2 a 4 palavras que dizem o que é essa tela", "x": 0.3, "y": 0.4, "w": 0.35, "h": 0.3}}, em que x, y, w e h (frações de 0 a 1 do print; x e y são o canto de cima à esquerda) marcam o bloco de que a fala trata: ele aparece recortado e grande no vídeo. Escolha um cartão ou bloco com conteúdo interessante, com w entre 0.25 e 0.45, e confira que as bordas não cortam nenhum texto. Nunca o menu lateral nem uma área vazia. Fale só do que aparece no print. Não leia em voz alta nome, telefone, e-mail nem outro dado de pessoa.""" if print_ else "")
    return f"""{ESTILOS[j['estilo']][1]}{extra}

{oque}.
1. Crie um storyboard de {QUADROS} quadros para um vídeo vertical de 10 segundos de venda no Instagram.
2. Gere cada quadro SEPARADO com a ferramenta de imagem embutida (image_gen), foto realista VERTICAL 9:16, {"no clima e nas cores dos prints" if print_ else "no clima descrito acima" if gente else "usando as imagens anexadas como referência"}, sem texto na imagem. Mesma luz, mesmo lugar e, se houver gente, a mesma pessoa adulta fictícia com a mesma roupa em todos. Não recrie pessoa real que apareça na foto.
{final}3. Copie os arquivos para esta pasta como {nomes}.
4. Grave storyboard.json: {{"titulo": "...", "frase": "{'frase curta e acolhedora, sem promessa' if gente else 'frase curta de venda'}", "abertura": "...", "quadros": [{{"cena": "o que aparece", "movimento": "o que se mexe e como a câmera anda"}}]{', "telas": [...]' if print_ else ''}}}, com {QUADROS} itens em "quadros" (sem o último), tudo em português do Brasil, sem marcar tempos nem falar do quadro final. Escreva "a câmera", nunca "o celular", para quem filma.
   "abertura": narração das {QUADROS} cenas, de {"28 a 33" if print_ else "22 a 27"} palavras, em frases de conversa ligadas entre si, sem descrever a imagem.{telas}
   A "frase" é falada depois, no fim do vídeo: não a repita na "abertura"{" nem nas falas das telas" if print_ else ""}. Escreva "inteligência artificial", não "IA". Não invente preço, prazo, número, promessa de resultado nem depoimento.
Não leia skills nem outros arquivos, não faça perguntas e não use outra forma de gerar imagem."""


REGRAS_IMAGEM = "Preserve forma, cor, textura e marcas existentes do produto, sem inventar logotipo, preço, número nem promessa. Não recrie pessoa real que apareça na foto. Não leia skills nem outros arquivos, não faça perguntas e não use outra forma de gerar imagem."


def pedido_imagens(j):
    _, oque, n = IMAGENS[j["estilo"]]
    extra = f"\nPedido da pessoa: {j['pedido']}" if j["pedido"] else ""
    extra += aprendido()
    return f"""{oque}{extra}

{referencia(j) if j["estilo"] in CUIDADO else "A imagem anexada (produto.jpg) é o produto" if j.get("fotos", 1) == 1 else "As imagens anexadas (" + ", ".join(fotos(j)) + ") mostram o mesmo produto"}.
1. Gere {n} imagem(ns), cada uma em arquivo SEPARADO, com a ferramenta de imagem embutida (image_gen), no formato {j['formato']}{"" if j["estilo"] in CUIDADO else ", usando o que foi anexado como referência"}. Sem texto na imagem, salvo o que o pedido da pessoa mandar escrever.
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
            + ("Expressões e gestos contidos e naturais, sem sorriso posado, ninguém olha para a câmera. " if j["estilo"] in CUIDADO else "" if j["estilo"] in TELA else "A última mostra o produto exato: copie dela a forma, a cor e a textura, sem mudar o desenho. ") +
            f"{cenas} Cortes secos, uma cena por vez em tela cheia, nunca em grade. Mesma pessoa, mesma roupa e mesmo lugar em todas. "
            "Ninguém segura câmera nem celular que não esteja nas cenas. Movimento natural, som ambiente do lugar, sem música e sem fala. Sem texto escrito, sem legenda e sem logotipo novo.")


def plano(x):
    return re.sub(r"\W", "", x).lower()


def legendas(blocos, caminho):
    """blocos: [(início, fim, palavra)] por segmento -> arquivo .ass com poucas palavras por vez, acima da faixa que o Instagram cobre."""
    hora = lambda t: f"{int(t // 3600)}:{int(t // 60 % 60):02}:{t % 60:05.2f}"
    linhas = []
    for palavras in blocos:
        grupo = []
        for n, p in enumerate(palavras):
            grupo.append(p)
            prox = palavras[n + 1] if n + 1 < len(palavras) else None
            if not prox or len(grupo) == 4 or sum(len(g[2]) + 1 for g in grupo) + len(prox[2]) > 22 or re.search(r"[.!?,:]$", p[2]):
                fim = min(grupo[-1][1] + 0.25, prox[0]) if prox else grupo[-1][1] + 0.25
                linhas.append(f"Dialogue: 0,{hora(grupo[0][0])},{hora(max(fim, grupo[0][0] + 0.1))},L,,0,0,0,," + re.sub(r"[{}\\\\]", "", " ".join(g[2] for g in grupo)))
                grupo = []
    caminho.write_text("[Script Info]\nPlayResX: 720\nPlayResY: 1280\nWrapStyle: 0\n\n[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,BackColour,Bold,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV\n"
                       f"Style: L,{'Segoe UI' if 'segoe' in FONTE else 'DejaVu Sans'},50,&H00FFFFFF,&H60000000,&H60000000,1,3,10,0,2,50,50,232\n\n[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n" + "\n".join(linhas) + "\n", encoding="utf-8")


def ler_srt(f, falas, total):
    """Tempos de cada palavra, separados por fala: [[(início, fim, palavra)]]. A voz reserva legenda por trecho: aí reparte o tempo pelas letras."""
    def reparte(ini, fim, palavras):
        letras, t = sum(len(p) + 1 for p in palavras), ini
        for p in palavras:
            d = (fim - ini) * (len(p) + 1) / letras
            yield t, t + d, p
            t += d
    seg = lambda x: sum(float(v) * m for v, m in zip(x.replace(",", ".").split(":"), (3600, 60, 1)))
    itens = [q for a, b, t in re.findall(r"([\d:,]+) --> ([\d:,]+)\s*\n(.+)", f.read_text(encoding="utf-8")) for q in reparte(seg(a), seg(b), t.split())]
    alvo = " ".join(falas).split()
    if len(itens) != len(alvo):
        itens = list(reparte(0, total, alvo))
    itens = iter([(a, b, p) for (a, b, _), p in zip(itens, alvo)])
    return [[next(itens) for _ in fala.split()] for fala in falas]


def montar(pasta, j):
    """bruto.mp4 + prints + narração + trilha -> video.mp4. Texto entra aqui: a IA erra letras, e assim dá para trocar sem gerar o clipe de novo."""
    s = json.loads(roda(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", "bruto.mp4"], 30, cwd=pasta).stdout or "{}")
    if not s.get("streams"):
        raise Erro("O vídeo que o Muse entregou veio estragado. Gere de novo.")
    clipe = float(s["format"]["duration"])
    telas = j.get("telas") or []
    # Segmentos: o clipe, um por print e o quadro final. Cada um dura o mínimo ou o tempo da própria fala.
    durs = [clipe, *[3.5] * len(telas), float(FIM)]
    falas, blocos, cortes = [f for f in j.get("narracao") or [] if f], [], []
    if falas and (pasta / "voz.mp3").is_file() and len(j["narracao"]) == len(durs):
        voz_fim = float(roda(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", "voz.mp3"], 30, cwd=pasta).stdout)
        tempos = ler_srt(pasta / "voz.srt", falas, voz_fim)
        todas, n = [p for b in tempos for p in b], 0
        for seg, fala in enumerate(j["narracao"]):
            if not fala:
                continue
            b = tempos.pop(0)
            # corta no meio da pausa entre uma fala e outra, para não comer sílaba
            ini = (todas[n - 1][1] + b[0][0]) / 2 if n else 0
            n += len(b)
            fim = (b[-1][1] + todas[n][0]) / 2 if n < len(todas) else voz_fim
            durs[seg] = max(durs[seg], fim - ini + 0.5)
            cortes.append((seg, ini, fim, b))
    durs = [round(d * FPS) / FPS for d in durs]
    inicio = [sum(durs[:i]) for i in range(len(durs))]
    total = sum(durs)
    frase = "".join(c for c in j.get("frase") or "" if ord(c) < 0x2190)  # a fonte não tem emoji: viraria um quadrado
    for seg, ini, fim, b in cortes:
        if seg < len(durs) - 1 or plano(j["narracao"][seg]) != plano(frase):  # no fim a frase já está escrita na tela
            blocos.append([(inicio[seg] + 0.2 + x - ini, inicio[seg] + 0.2 + y - ini, p) for x, y, p in b])
    legendas(blocos, pasta / "legenda.ass")
    (pasta / "fonte").mkdir(exist_ok=True)  # só a fonte usada: apontar para a pasta do Windows carrega centenas
    shutil.copy(FONTE, pasta / "fonte")
    textos = []
    for i, linha in enumerate(textwrap.wrap(frase, 20)[:4]):
        (pasta / f"linha-{i}.txt").write_text(linha, encoding="utf-8")
        # Só no quadro final, que tem a metade de cima livre: nas cenas tapava rosto. 20% da altura: abaixo da faixa que o Instagram cobre.
        textos.append(f"drawtext=fontfile={FONTE}:textfile=linha-{i}.txt:expansion=none:enable='gte(t,{inicio[-1]})':fontsize=h/21:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=20:x=(w-text_w)/2:y=h*0.2+{i}*h/14")
    ent = ["-i", "bruto.mp4"]
    g = [f"[0:v]scale={LADO}:force_original_aspect_ratio=increase:flags=lanczos,crop={LADO},fps={FPS},tpad=stop_mode=clone:stop_duration={durs[0]},trim=0:{durs[0]},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[v0]"]
    for i, t in enumerate(telas, 1):
        if not tela.segmento(pasta / fotos(j)[i - 1], t, durs[i], FPS, FONTE, pasta / f"tela-{i}.mp4", pasta / "produto.jpg"):
            raise Erro(f"Não consegui montar a imagem {i}.")
        ent += ["-i", f"tela-{i}.mp4"]
        g.append(f"[{i}:v]setsar=1,format=yuv420p[v{i}]")
    if telas:
        tela.final(pasta / "produto.jpg", pasta / f"quadro-{QUADROS + 1}.png")
    u = len(telas) + 1
    ent += ["-i", f"quadro-{QUADROS + 1}.png"]
    g.append(f"[{u}:v]scale=1440:2560:force_original_aspect_ratio=increase,crop=1440:2560,zoompan=z='1+0.001*on':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={round(durs[-1] * FPS)}:s={LADO.replace(':', 'x')}:fps={FPS},setsar=1,format=yuv420p[v{u}]")
    g.append("".join(f"[v{i}]" for i in range(u + 1)) + f"concat=n={u + 1}:v=1," + ",".join(["subtitles=legenda.ass:fontsdir=fonte", *textos]) + "[v]")
    # Som: o lugar bem baixo, a trilha, e a voz por cima abaixando a trilha.
    sons, n = [], u
    if any(x["codec_type"] == "audio" for x in s["streams"]):
        g.append(f"[0:a]aresample=48000,aformat=channel_layouts=stereo,loudnorm=I={-32 if cortes else -24}:TP=-3,aresample=48000,afade=t=out:st={max(0, clipe - 0.6)}:d=0.6,apad=whole_dur={total}[amb]")
        sons.append("[amb]")
    if j.get("musica", True):
        n += 1
        ent += ["-i", str(TRILHA)]
        g.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,loudnorm=I={-25 if cortes else -17}:TP=-3,aresample=48000,atrim=0:{total}[mus]")
        sons.append("[mus]")
    if cortes:
        n += 1
        ent += ["-i", "voz.mp3"]
        g.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-15:TP=-2,aresample=48000,asplit={len(cortes)}" + "".join(f"[c{i}]" for i in range(len(cortes))))
        for i, (seg, ini, fim, _) in enumerate(cortes):
            g.append(f"[c{i}]atrim={ini}:{fim},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,afade=t=out:st={max(0, fim - ini - 0.04)}:d=0.04,adelay={round((inicio[seg] + 0.2) * 1000)}:all=1[w{i}]")
        g.append("".join(f"[w{i}]" for i in range(len(cortes))) + f"amix=inputs={len(cortes)}:normalize=0,apad=whole_dur={total}[voz]")
        sons.append("[voz]")
    if sons:
        g.append("".join(sons) + f"amix=inputs={len(sons)}:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,afade=t=out:st={total - 0.8}:d=0.8[s]")
    else:
        g.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{total}[s]")
    r = roda(["ffmpeg", "-v", "error", "-y", *ent, "-filter_complex", ";".join(g), "-map", "[v]", "-map", "[s]", "-t", str(total), "-ar", "48000", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "video.novo.mp4"], 400, cwd=pasta)
    for f in [*pasta.glob("linha-*.txt"), pasta / "legenda.ass"]:
        f.unlink()
    shutil.rmtree(pasta / "fonte")
    for f in pasta.glob("tela-*.mp4"):
        f.unlink()
    if r.returncode:
        print("ffmpeg:", r.stderr[-1500:], flush=True)
        raise Erro("Não consegui montar o vídeo.")
    (pasta / "video.novo.mp4").replace(pasta / "video.mp4")


class Estudio:
    def __init__(self):
        PASTA.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.trava = threading.Lock()
        self.jobs = {}
        for f in PASTA.glob("*/estado.json"):
            try:
                j = json.loads(f.read_text(encoding="utf-8"))
                if j["fase"] in OCUPADO:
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
        return {"agora": time.time(), "estilos": {k: v[0] for k, v in ESTILOS.items()}, "imagens": {k: v[0] for k, v in IMAGENS.items()}, "explica": EXPLICA, "tela": sorted(TELA), "sem_foto": sorted(CUIDADO), "licoes": licoes(), "vozes": [[k, v] for k, v in VOZES.items()], "max_fotos": MAX_FOTOS, "formatos": FORMATOS, "max_imagens": MAX_IMAGENS, "trabalhos": [{**j, "tem_video": (PASTA / j["id"] / "video.mp4").is_file()} for j in sorted(self.jobs.values(), key=lambda j: -j["criado"])[:30]]}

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
            if any(x["fase"] in OCUPADO for x in self.jobs.values()):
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
        if b.get("voz", "") not in VOZES:
            raise Erro("Escolha a voz da lista.")
        envio = b.get("fotos") if isinstance(b.get("fotos"), list) else [b.get("foto")]
        if b["estilo"] in CUIDADO and envio == [None]:
            envio = []
        if not (b["estilo"] not in CUIDADO) <= len(envio) <= MAX_FOTOS:
            raise Erro(f"Mande de 1 a {MAX_FOTOS} imagens.")
        i = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
        p = PASTA / i
        p.mkdir(mode=0o700)
        try:
            for n, x in enumerate(envio, 1):
                self.recebe(p, n, x)
        except Erro:
            shutil.rmtree(p)
            raise
        j = {"id": i, "criado": time.time(), "estilo": b["estilo"], "pedido": texto(b.get("pedido"), 600), "titulo": "", "frase": "", "quadros": [], "versao": 0,
             "fotos": len(envio), "voz": b.get("voz", ""), "musica": b.get("musica") is not False, "narracao": [], "telas": [], "aviso": "",
             "so_imagem": so_imagem, "formato": b["formato"] if so_imagem else "9:16"}
        try:
            return self.refazer(j)
        except Erro:
            shutil.rmtree(p)
            raise

    def recebe(self, p, n, x):
        try:
            dados = base64.b64decode(re.sub(r"^data:[\w/+.-]+;base64,", "", x if isinstance(x, str) else ""), validate=True)
        except ValueError:
            raise Erro(f"A imagem {n} chegou estragada. Escolha de novo.")
        if len(dados) > MAX_FOTO:
            raise Erro("Cada imagem pode ter até 15 MB.")
        # Só imagem de verdade chega ao ffmpeg: ele abriria listas e endereços de outros formatos.
        formato = "png_pipe" if dados[:8] == b"\x89PNG\r\n\x1a\n" else "jpeg_pipe" if dados[:3] == b"\xff\xd8\xff" else "webp_pipe" if dados[:4] == b"RIFF" and dados[8:12] == b"WEBP" else ""
        if not formato:
            raise Erro("Use imagens JPG, PNG ou WebP.")
        (p / "original").write_bytes(dados)
        r = roda(["ffmpeg", "-v", "error", "-y", "-f", formato, "-i", "original", "-vf", "scale='min(1920,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease", "-frames:v", "1", "-q:v", "2", "produto.jpg" if n == 1 else f"produto-{n}.jpg"], 60, cwd=p)
        (p / "original").unlink()
        if r.returncode:
            raise Erro(f"Não consegui abrir a imagem {n}.")

    def refazer(self, j):
        return self.comeca(j, "storyboard", self.imagens if j.get("so_imagem") else self.storyboard)

    def codex(self, p, pedido, nomes, itens, anexos=("produto.jpg",)):
        """Roda o Codex e confere se saíram os arquivos `nomes` e, se itens > 0, o storyboard.json com essa quantidade."""
        r = roda([CODEX, "exec", "--skip-git-repo-check", "--ephemeral", "--ignore-rules", "-s", "workspace-write", "-C", str(p), *(x for a in anexos for x in ("-i", a)), "--json", "-"], 900, pedido, p)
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
        s, cenas = self.codex(p, pedido_imagens(j), [f"quadro-{i}.png" for i in range(1, n + 1)], n, fotos(j))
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
            self.codex(p, pedido_mudanca(novo, mudanca), [novo], 0, (f"quadro-{n}.png",))
            self.muda(j, fase="imagens_prontas", quadros=[*j["quadros"], {"cena": f"Imagem {n} com a mudança: {mudanca}", "movimento": ""}])
        return self.comeca(j, "storyboard", alvo)

    def storyboard(self, j, p):
        for f in [*p.glob("quadro-*.png"), *p.glob("*.mp4"), *p.glob("voz.*"), p / "storyboard.json"]:
            f.unlink(missing_ok=True)
        self.muda(j, titulo="", quadros=[])
        nomes = [f"quadro-{i}.png" for i in range(1, QUADROS + (1 if j["estilo"] in TELA else 2))]
        s, cenas = self.codex(p, pedido_codex(j), nomes, QUADROS, fotos(j))
        if j["estilo"] in TELA:
            tela.final(p / "produto.jpg", p / f"quadro-{QUADROS + 1}.png")
        frase, telas = j["frase"] or texto(s.get("frase"), 88), []
        if j["estilo"] in TELA:
            vindas = s.get("telas") if isinstance(s.get("telas"), list) else []
            for i in range(j.get("fotos", 1)):
                t = vindas[i] if i < len(vindas) and isinstance(vindas[i], dict) else {}
                tam = lambda c: min(1.0, max(0.0, float(t[c]))) if type(t.get(c)) in (int, float) else 0
                foco = lambda c: min(1.0, max(0.0, float(t[c]))) if type(t.get(c)) in (int, float) else 0.5
                telas.append({"x": foco("x"), "y": foco("y"), "w": tam("w"), "h": tam("h"), "titulo": texto(t.get("titulo"), 44), "fala": texto(t.get("fala"), 140)})
        abertura = texto(s.get("abertura"), 260)
        if telas and frase and plano(abertura).endswith(plano(frase)) and plano(abertura) != plano(frase):
            # o Codex às vezes já fecha a abertura com a frase final, e ela seria falada duas vezes
            partes = re.split(r"(?<=[.!?])\s+", abertura)
            while len(partes) > 1 and plano(partes[-1]) in plano(frase):
                partes.pop()
            abertura = " ".join(partes)
        falas = [abertura, *(t.pop("fala") for t in telas), frase]
        self.muda(j, fase="storyboard_pronto", titulo=texto(s.get("titulo"), 120), frase=frase, quadros=cenas, telas=telas, narracao=falas, aviso="", versao=int(time.time()))

    def video(self, j, p):
        # A referência do produto é o quadro final, e não a foto original: o Muse já transformou a foto de fundo branco em cena.
        refs = [x for i in range(1, QUADROS + (1 if j["estilo"] in TELA | CUIDADO else 2)) for x in ("--ref", f"quadro-{i}.png")]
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
        self.muda(j, fase="frase", aviso=self.narra(j, p))
        montar(p, j)
        self.muda(j, fase="pronto")

    def narra(self, j, p):
        """Grava voz.mp3 e voz.srt. Devolve um aviso para a tela. Sem voz, o vídeo sai do mesmo jeito. Só gasta a Modal se o texto ou a voz mudou."""
        falas = " ".join(f for f in j.get("narracao") or [] if f)
        pronta = [j.get("voz", ""), falas]
        if not j.get("voz") or not falas:
            for f in p.glob("voz.*"):
                f.unlink()
            return ""
        if j.get("voz_feita") == pronta and (p / "voz.mp3").is_file() and (p / "voz.srt").is_file():
            return j.get("aviso", "")
        for f in p.glob("voz.*"):
            f.unlink()
        r = roda(["bash", VOZ, falas, "voz.mp3", "--voz", j["voz"]], 900, cwd=p)
        if r.returncode or not (p / "voz.mp3").is_file() or not (p / "voz.srt").is_file():
            print("voz:", r.returncode, r.stdout[-400:], r.stderr[-800:], flush=True)
            for f in p.glob("voz.*"):
                f.unlink()
            return "A narração falhou e o vídeo saiu sem voz. Clique em Montar de novo para tentar outra vez."
        reserva = '"reserva"' in r.stdout
        j["voz_feita"] = None if reserva else pronta
        return "A voz escolhida não respondeu, então quem narrou foi a voz reserva (Thalita)." if reserva else ""

    def licao(self, b):
        """Guarda ou apaga (pelo texto) um aprendizado."""
        with self.trava:
            tem, t = licoes(), texto(b.get("texto"), 200)
            if b.get("apagar") is True:
                tem = [x for x in tem if x != t]
            elif not t:
                raise Erro("Escreva o que melhorar.")
            elif t not in tem:
                if len(tem) >= 20:
                    raise Erro("Já são 20 aprendizados. Apague um antigo.")
                tem.append(t)
            f = PASTA / "licoes.tmp"
            f.write_text(json.dumps(tem, ensure_ascii=False), encoding="utf-8")
            f.replace(PASTA / "licoes.json")
        return {"licoes": tem}

    def ajusta(self, j, b):
        """Textos e voz mudados na tela. Devolve uma cópia: se outro trabalho estiver rodando, nada muda."""
        novo = {**j}
        if "frase" in b:
            novo["frase"] = texto(b["frase"], 88)
        if "voz" in b:
            if b["voz"] not in VOZES:
                raise Erro("Escolha a voz da lista.")
            novo["voz"] = b["voz"]
        if "musica" in b:
            novo["musica"] = b["musica"] is True
        if "narracao" in b:
            certo = len(j.get("telas") or []) + 2
            if not isinstance(b["narracao"], list) or len(b["narracao"]) != certo:
                raise Erro(f"A narração precisa ter {certo} partes. Deixe em branco a que não quiser.")
            novo["narracao"] = [texto(x, 260) for x in b["narracao"]]
            if len(" ".join(novo["narracao"])) > 800:
                raise Erro("A narração pode ter até 800 letras no total. Encurte um pouco.")
        return novo

    def arquivo(self, caminho):
        m = re.fullmatch(r"/arquivo/(\d{8}-\d{6}-[0-9a-f]{6})/(produto(?:-\d)?\.jpg|quadro-\d\.png|video\.mp4)", caminho)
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
                    raise Erro("As imagens juntas podem ter até 15 MB.")
                b = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(b, dict):
                    raise Erro("Pedido inválido.")
                if self.path == "/api/criar":
                    r = e.criar(b)
                elif self.path == "/api/refazer":
                    r = e.refazer(e.acha(b))
                elif self.path == "/api/licao":
                    r = e.licao(b)
                elif self.path == "/api/mudar":
                    r = e.mudar(b)
                elif self.path == "/api/video":
                    j = e.acha(b, f"quadro-{QUADROS + 1}.png", "storyboard.json")
                    if j.get("so_imagem"):
                        raise Erro("Esse trabalho é só de imagem.")
                    r = e.comeca(e.ajusta(j, b), "video", e.video)
                elif self.path == "/api/frase":
                    j = e.acha(b, "bruto.mp4")
                    r = e.comeca(e.ajusta(j, b), "frase", e.frase)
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

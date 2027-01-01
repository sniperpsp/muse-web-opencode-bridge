"""Print de sistema em vídeo em pé: a tela inteira em cima, e o pedaço de que a narração fala recortado e grande embaixo.

Um print deitado vira uma faixa ilegível em 9:16, e dar zoom nele corta os textos ao meio. Aqui o recorte nunca passa da borda.
"""
import colorsys
import subprocess

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
LARGO = 984  # largura dos cartões
TOPO = 350  # o Instagram cobre os 250 px de cima e os 340 de baixo
BASE = 1450  # daqui para baixo é da legenda


def suave(t, ini, dur):
    x = min(1.0, max(0.0, (t - ini) / dur))
    return 1 - (1 - x) ** 3


def cor_da_tela(im):
    """A cor viva que mais aparece no print (botão, menu): o fundo usa a cor da marca sem ninguém escolher."""
    p = im.resize((96, 96)).quantize(24).convert("RGB")
    def nota(c):
        h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in c[1]))
        return c[0] ** 0.5 * s * v * (s > 0.3 and v > 0.3)
    melhor = max(p.getcolors(9216), key=nota)
    return colorsys.rgb_to_hsv(*(x / 255 for x in melhor[1])) if nota(melhor) else (0.58, 0.5, 0.6)


def fundo(im):
    h, s, _ = cor_da_tela(im)
    tom = lambda s2, v: tuple(round(x * 255) for x in colorsys.hsv_to_rgb(h, s2, v))
    g = Image.new("RGB", (2, 2))
    g.putdata([tom(min(s, 0.75), 0.62), tom(min(s, 0.7), 0.42), tom(min(s, 0.8), 0.24), tom(min(s, 0.8), 0.16)])
    return g.resize((W, H), Image.BICUBIC)


def cartao(im, raio=26):
    """RGBA com canto redondo e um fio claro, para tela escura não sumir no fundo."""
    m = Image.new("L", (im.width * 2, im.height * 2))
    ImageDraw.Draw(m).rounded_rectangle((0, 0, m.width - 1, m.height - 1), raio * 2, fill=255)
    im = im.convert("RGB")
    ImageDraw.Draw(im).rounded_rectangle((0, 0, im.width - 1, im.height - 1), raio, outline=(225, 235, 240), width=3)
    im.putalpha(m.resize(im.size, Image.LANCZOS))
    return im


def cola(q, c, x, y, alfa=1.0):
    if alfa < 1:
        c = c.copy()
        c.putalpha(c.getchannel("A").point(lambda v: int(v * alfa)))
    q.paste(c, (round(x), round(y)), c)


def sombra(q, x, y, w, h):
    s = Image.new("L", (W // 4, H // 4))
    ImageDraw.Draw(s).rounded_rectangle((x / 4, (y + 26) / 4, (x + w) / 4, (y + h + 26) / 4), 8, fill=130)
    s = s.filter(ImageFilter.GaussianBlur(9)).resize((W, H))
    return Image.composite(Image.new("RGB", (W, H)), q, s)


def linhas(texto, fonte, largura, maximo=2):
    r = [""]
    for p in texto.split():
        t = f"{r[-1]} {p}".strip()
        if fonte.getlength(t) <= largura or not r[-1]:
            r[-1] = t
        else:
            r.append(p)
    return r[:maximo]


def regiao(t, w, h):
    """Retângulo (px) do pedaço citado, sempre dentro do print. Trabalho antigo só tem o centro (x, y)."""
    if t.get("w") and t.get("h"):
        x, y, lw, lh = t["x"], t["y"], t["w"], t["h"]
        lw, lh, x, y = lw + 0.02, lh + 0.03, x - 0.01, y - 0.015  # folga: a marcação do modelo vem rente
    else:
        lw, lh = 0.36, 0.34
        x, y = t["x"] - lw / 2, t["y"] - lh / 2
    lw = min(1.0, max(0.2, lw))
    novo = min(1.0, max(0.14, lh, lw * w / h / 2))  # recorte muito baixo viraria uma tira: cresce até 2:1
    y, lh = y - (novo - lh) / 2, novo
    x, y = min(1 - lw, max(0.0, x)), min(1 - lh, max(0.0, y))
    return [round(v) for v in (x * w, y * h, (x + lw) * w, (y + lh) * h)]


def encaixa(im, r):
    """Leva cada borda para a linha mais vazia por perto: a marcação do modelo é aproximada e cortaria letras."""
    traco = im.convert("L").filter(ImageFilter.FIND_EDGES).point(lambda v: 255 if v > 40 else 0)
    r = list(r)
    for lado in (1, 3, 0, 2):  # cima, baixo, esquerda, direita
        eixo = lado % 2
        fim = im.size[eixo]
        if r[lado] in (0, fim):
            continue
        raio = round(fim * (0.07 if eixo else 0.06))
        a, b = max(1, r[lado] - raio), min(fim - 1, r[lado] + raio)
        faixa = traco.crop((r[0], a, r[2], b) if eixo else (a, r[1], b, r[3]))
        peso = list(faixa.resize((1, b - a) if eixo else (b - a, 1), Image.BOX).getdata())
        # média de 7 linhas: o vão entre dois blocos ganha do vão entre duas letras
        nota = lambda i: sum(peso[max(0, i - 3):i + 4]) / len(peso[max(0, i - 3):i + 4]) + 1.5 * abs(a + i - r[lado]) / raio
        r[lado] = a + min(range(b - a), key=nota)
    return r


def segmento(foto, t, dur, fps, fonte, saida, cor):
    """cor: print que dá a cor do fundo, o mesmo para o vídeo todo."""
    im = Image.open(foto).convert("RGB")
    deitado = im.width > im.height * 1.2
    e = min(LARGO / im.width, (560 if deitado else BASE - TOPO) / im.height)
    tela = im.resize((round(im.width * e), round(im.height * e)), Image.LANCZOS)
    tx, ty = (W - tela.width) // 2, TOPO
    base = sombra(fundo(Image.open(cor).convert("RGB")), tx, ty, *tela.size)
    f = ImageFont.truetype(fonte, 70)
    titulo = Image.new("RGBA", (W, 190))
    ls = linhas(t.get("titulo") or "", f, LARGO)
    for i, l in enumerate(ls):
        ImageDraw.Draw(titulo).text((W / 2, 162 - (len(ls) - i) * 82), l, font=f, fill="white", anchor="ma")
    r = encaixa(im, regiao(t, *im.size))
    m = [v * e for v in r]  # a mesma região, na tela reduzida
    clara = cartao(tela.copy())
    marca = tela.point(lambda v: int(v * 0.55))
    marca.paste(tela.crop([round(v) for v in m]), (round(m[0]), round(m[1])))
    ImageDraw.Draw(marca).rounded_rectangle([m[0] - 4, m[1] - 4, m[2] + 4, m[3] + 4], 10, outline="white", width=5)
    marca = cartao(marca)
    rec = im.crop(r)
    sobra = BASE - (ty + tela.height + 46)
    k = min(LARGO / rec.width, sobra / rec.height)
    cw, ch = rec.width * k, rec.height * k
    grande = rec.resize((round(cw), round(ch)), Image.LANCZOS)
    fim = (W / 2, ty + tela.height + 46 + sobra / 2)
    ini = (tx + (m[0] + m[2]) / 2, ty + (m[1] + m[3]) / 2)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-crf", "14", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(saida)], stdin=subprocess.PIPE)
    try:
        for n in range(round(dur * fps)):
            s = n / fps
            q = base.copy()
            a = suave(s, -0.15, 0.5)  # já entra visível: começar do zero piscava um fundo vazio
            cola(q, titulo, 0, 140 + 30 * (1 - a), a)
            cola(q, clara, tx, ty + 50 * (1 - a), a)
            if (b := suave(s, 0.7, 0.35)) > 0:
                cola(q, marca, tx, ty, b)
            if deitado and (c := suave(s, 0.95, 0.6)) > 0:
                z = (m[2] - m[0]) / cw * (1 - c) + c * (0.97 + 0.03 * min(1, s / dur))  # nunca para de todo
                g = cartao(grande.resize((max(8, round(cw * z)), max(8, round(ch * z))), Image.BILINEAR))
                cola(q, g, ini[0] + (fim[0] - ini[0]) * c - g.width / 2, ini[1] + (fim[1] - ini[1]) * c - g.height / 2)
            p.stdin.write(q.tobytes())
        p.stdin.close()
    except BrokenPipeError:
        pass
    return p.wait() == 0


def final(foto, saida):
    """Quadro final: a tela inteira na metade de baixo e espaço para a frase em cima."""
    im = Image.open(foto).convert("RGB")
    e = min(LARGO / im.width, 760 / im.height)
    t = im.resize((round(im.width * e), round(im.height * e)), Image.LANCZOS)
    x, y = (W - t.width) // 2, 800 + (680 - min(680, t.height)) // 2
    q = sombra(fundo(im), x, y, *t.size)
    cola(q, cartao(t), x, y)
    q.save(saida)

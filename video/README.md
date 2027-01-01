# Vídeos de produto

Fotos ou prints → cenas e roteiro (Codex) → clipe de 10 s (Muse) → telas com zoom, narração, legenda e música (ffmpeg). A tela é a página **Vídeos** do painel do pool (http://127.0.0.1:4380/#videos).

1. **Estilo:** cada cartão tem exemplo (`pool/public/exemplos/<id>.jpg`) e explicação (`EXPLICA`).
2. **Imagens:** de 1 a 6, na ordem. Ctrl+V, arrastar ou escolher arquivos. Nos estilos de tela (`TELA`), cada print vira uma tela de verdade no vídeo, com zoom na parte que a fala cita, e nunca vai ao Muse, porque a IA embaralha os textos. Nos outros, são ângulos do produto para o Codex.
3. **Criar cenas e roteiro** (3 a 5 min, limite do plano do ChatGPT): 3 cenas, quadro final e a narração, que dá para editar antes de gerar.
4. **Gerar vídeo** (2 a 8 min): o Muse anima as cenas, a voz sai da Modal (`/mnt/e/skills/voz-thinkout`) e o ffmpeg monta. **Montar de novo** troca textos, voz ou música sem gerar outro clipe; a voz só é refeita se o texto ou a voz mudou.

**Prints (`tela.py`):** a tela inteira em cima e, embaixo, o bloco de que a fala trata, recortado e grande. O Codex marca o bloco (`x, y, w, h`) e `encaixa` leva as bordas para o espaço vazio mais perto, para não cortar texto. Dar zoom no print deitado deixava tudo ilegível em 9:16.

**Aprendizados:** o que o dono escreve em "O que melhorar nos próximos" fica em `~/videos-pool/licoes.json` e entra em todo pedido ao Codex.

**Modal no lugar do Muse (testado em 01/01/2027):** Wan 2.2 no modo rápido (4 passos), com as mesmas cenas, duplicou rostos e mãos. O Muse ficou melhor.

A voz da Rafa é só para vídeo da ThinkOut. Se a voz falhar, o vídeo sai sem ela e a tela avisa. `trilha.mp3` é a base dos Reels, gerada por código.

O Gerencial tem a mesma lista em Marketing > Vídeos e imagens com IA. Estilo novo entra aqui e lá: `infra/video-agent/ferramentas/material.py`, `apps/web/src/lib/materiais.ts` e `apps/web/public/materiais/`.

**Só imagem:** vista explodida, knolling, camadas, blueprint, ângulos, embalagem, anúncios e outros (`IMAGENS`), no formato escolhido. **Mudar só isso** altera uma parte de uma imagem e guarda a original (até 9 por trabalho).

Os estilos ficam em `ESTILOS`, no `estudio.py`: cada um é só um pedido em texto. O `/ai storyboard for brand shoot` do Codex também chega ao modelo como texto comum.

- **Serviço:** `systemctl --user status video-painel` (roda na máquina, onde está o login do Codex). O pool fala com ele por `~/.config/colab-painel/sock/video.sock`.
- **Arquivos:** `~/videos-pool/<data>/` (foto, cenas, `bruto.mp4` sem frase e `video.mp4`).
- **Um por vez:** são contas pessoais; não é para lotes.
- **Gemini:** em 01/01/2027 o Antigravity (`agy` 1.6.4) só gerava imagem, sem vídeo.
- **Teste sem gastar cota:** `python3 -B test_estudio.py`.

Instalar o serviço (`~/.config/systemd/user/video-painel.service`):

```ini
[Unit]
Description=Videos de produto do pool (foto, storyboard no Codex, video no Muse)

[Service]
ExecStart=/usr/bin/python3 -B /mnt/e/muse-opencode-bridge/video/estudio.py
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
```

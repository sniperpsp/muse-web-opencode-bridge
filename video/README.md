# Vídeos de produto

Foto do produto → storyboard (Codex) → vídeo vertical (Muse) → frase na tela (ffmpeg). A tela é a página **Vídeos** do painel do pool (http://127.0.0.1:4380/#videos).

1. **Criar storyboard:** escolha a foto, o estilo e, se quiser, descreva o que espera. O Codex cria 3 cenas verticais e um quadro final do produto (3 a 5 min, usa o limite do plano do ChatGPT).
2. Confira as cenas. **Refazer as cenas** cria outras com a mesma foto.
3. **Gerar vídeo:** o Muse recebe as 3 cenas e o quadro final e devolve 10 s com som (1 a 6 min, na conta logada na ponte do Muse).
4. O quadro final entra por 3 s direto do Codex, com a frase, porque o Muse redesenha a textura nos closes. Nos estilos Sistema e Aplicativo, o quadro final é o print de verdade, porque a IA embaralha os textos da tela. **Trocar a frase** refaz só o texto, em segundos, sem gerar outro vídeo.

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

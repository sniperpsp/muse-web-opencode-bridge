# Ponte Muse — guia para agentes

Se você é um agente (OpenCode, Claude Code, Codex…) e recebeu o endereço desta ponte, este é o manual do que ela faz.
Leia até o fim antes de usar. Para reler a qualquer hora: `curl -s http://127.0.0.1:4317/docs` (sem chave).

A ponte controla o Muse.ai (site) com a conta logada do dono e expõe isso como API local. Endereço padrão na máquina do
dono: `http://127.0.0.1:4317`. Na VPS, outros contêineres usam `http://muse-bridge:4317` (rede `ai_net`).
Toda rota `/v1/*` pede `Authorization: Bearer <chave>`. A chave está em `/data/api-key` dentro do contêiner
(`docker exec muse-opencode-bridge cat /data/api-key`). Nunca imprima, grave em arquivo versionado nem cole a chave no chat.

## O que ela faz

| Preciso de… | Rota | Tempo |
|---|---|---|
| Gerar **imagem** | `POST /v1/images/generations` | ~20 s |
| Gerar **vídeo** (com áudio) | `POST /v1/videos/generations` | 40 s a 6 min |
| Conversar / raciocinar (texto) | `POST /v1/chat/completions` (formato OpenAI; exige `X-Muse-Session-Id`) | segundos |
| Listar modelos e limites | `GET /v1/models` | instantâneo |

## Imagem e vídeo — o jeito fácil

Script pronto (só Python padrão), na pasta `scripts/` desta ponte:

```bash
python3 muse/scripts/muse-midia.py imagem "Academia moderna vazia, luz laranja, estilo cinematográfico, vertical 9:16, sem texto" --saida out --nome cenario
python3 muse/scripts/muse-midia.py video  "Câmera avança pelo corredor da academia, pessoas treinando ao fundo, sem texto" --saida out --seconds 5
python3 muse/scripts/muse-midia.py imagem "Mesmo mascote, agora acenando" --ref mascote.png --saida out
```

Imprime o caminho de cada arquivo salvo. Variáveis: `MUSE_URL` (padrão `http://127.0.0.1:4317`) e `MUSE_API_KEY`
(se faltar, o script lê a chave do contêiner `muse-opencode-bridge`).

## Imagem e vídeo — direto na API

```bash
curl -s -X POST http://127.0.0.1:4317/v1/images/generations \
  -H "Authorization: Bearer $MUSE_API_KEY" -H "Content-Type: application/json" \
  -d '{"prompt":"descrição completa","size":"9:16","image":["data:image/png;base64,..."]}'
```

Corpo: `prompt` (1 a 4000 caracteres, obrigatório), `size` (proporção, ex. `9:16`), `seconds` (só vídeo),
`image` (lista de até 4 referências `data:image/png|jpeg|webp;base64,...`).
Resposta: `{"data":[{"b64_json":"...","mime_type":"image/webp","revised_prompt":"..."}]}` — decodifique o base64 e salve.
Vídeo: use tempo limite de **pelo menos 10 minutos** no cliente (o `fetch` do Node desiste em 5 min por padrão).

O que o Muse entrega hoje: imagem WebP vertical 1152×2048 (cheia, não miniatura); vídeo MP4 H.264 720×1280, ~5 s, com áudio AAC.

## Regras para pedir bem

- **O Muse não conhece a marca nem o projeto.** Escreva no pedido tudo que importa: cores (hex), estilo, formato (9:16),
  o que aparece e o que NÃO aparece. Anexe logo/mascote/arte de apoio em `--ref` (`image`).
- **Texto e logo exatos: não peça ao Muse.** Ele erra letras. Gere sem texto e componha depois (ffmpeg, HTML, motion).
- **Confira sempre o arquivo** (abra a imagem, veja o quadro do vídeo). Refaça no máximo 2 vezes com o pedido ajustado.
- Se o Muse recusar ou só responder em texto, a rota devolve em ~20 s HTTP 502 `code: no_media` com a resposta dele na mensagem. A 1ª chamada também às vezes volta sem arquivo (mesmo erro). Tente de novo; o script já faz 2 tentativas.
- Se o Muse pedir autorização ou responder com recusa, **não insista**: use outra rota ou avise o usuário.
- Uma chamada por vez: a ponte usa uma aba e enfileira (a fila espera até 8 pedidos; passou disso a ponte recusa).

## Erros comuns

| Sinal | Causa | O que fazer |
|---|---|---|
| 401 | chave errada | releia a chave do contêiner |
| 400 `prompt` | vazio ou >4000 caracteres | encurte |
| 502 `no_media` | Muse respondeu só texto | tente de novo; leia `message` |
| 503 `muse_page_not_ready` | navegador reiniciando ou fora do Muse | espere 1 min; painel `http://127.0.0.1:4318` |
| conexão recusada | ponte desligada | `docker ps`; avise o dono |

## Também existem (outras pontes, mesma ideia)

ChatGPT `:4327`, DeepSeek `:4337` (só texto, mesmo formato `/v1/chat/completions`) e o pool `:4380`
(reúne todas e escolhe por disponibilidade). Imagem e vídeo **só** o Muse faz.

## Limites e boas maneiras

É a conta pessoal do dono: não dispare lotes. Peça só o que precisa, junte o que der em um pedido, e conte ao usuário
o que veio do Muse.

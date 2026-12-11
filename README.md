# Pontes web → OpenCode e Claude Code

Pontes que expõem a interface web de um chat de IA como uma API local compatível com OpenAI, e um **pool** que junta várias APIs (as suas e as pontes) atrás de uma única saída, com fallback automático. Dá para usar no [OpenCode](https://opencode.ai) e no Claude Code. Cada ponte roda em um container Docker com um Chromium próprio: você faz login uma vez, pela tela remota (noVNC), e a sessão fica salva em um volume.

> Projeto comunitário e não oficial. Usa a conta pessoal de cada site, não a API oficial. Mudanças nos sites podem quebrar a automação, e os termos de cada serviço continuam valendo. Cada pessoa autentica a própria conta.

## Peças

| Peça | O que é |
|---|---|
| **Pontes** (`muse/`, `chatgpt/`, `deepseek/`, `gemini/`) | uma por site, cada uma com seu Dockerfile, compose, `src/` e testes |
| **`pool/`** | uma saída OpenAI só (`/v1/chat/completions`) para várias APIs (URL + chave cadastradas num painel) e pontes; se uma falha, a chamada vai para a próxima |

## As quatro pontes

| Pasta | Site | API (OpenCode) | Tela de login (noVNC) | Modelo | Maior prompt medido |
|---|---|---|---|---|---|
| [`muse/`](muse) | Muse AI | `http://127.0.0.1:4317/v1` | `http://127.0.0.1:4318` | `muse-web` | 480.000 caracteres |
| [`chatgpt/`](chatgpt) | ChatGPT | `http://127.0.0.1:4327/v1` | `http://127.0.0.1:4328` | `chatgpt-web` | 475.000 caracteres |
| [`deepseek/`](deepseek) | DeepSeek | `http://127.0.0.1:4337/v1` | `http://127.0.0.1:4338` | `deepseek-web` | 475.000 caracteres |
| [`gemini/`](gemini) | Gemini | `http://127.0.0.1:4347/v1` | `http://127.0.0.1:4348` | `gemini-web` | 100.000 caracteres |

O limite padrão no compose é 100.000 caracteres (`MUSE_MAX_PROMPT_CHARS`). Para subir, crie um `.env` na pasta da ponte, por exemplo `MUSE_MAX_PROMPT_CHARS=480000` e `MUSE_ROTATE_CHARS=900000` (no Muse, em `performance.env`). Os valores que funcionam de verdade, ponte por ponte, estão em [`gateway/LIMITES.md`](gateway/LIMITES.md).

Cada chamada espera no máximo 7 minutos (`MUSE_REQUEST_TIMEOUT_MS`). Todas as portas escutam só em `127.0.0.1`. O painel de cada ponte abre na porta da API (ex.: `http://127.0.0.1:4327`).

## Requisitos

- Docker com o plugin Compose (no Windows, dentro do WSL 2; não precisa de Docker Desktop);
- OpenCode e/ou Claude Code instalados.

## Subir uma ponte

### Muse (com instalador)

O Muse tem instalador que sobe o container e registra o provedor no OpenCode. Veja [`muse/README.md`](muse/README.md).

```bash
cd muse
bash instalar.sh
```

### ChatGPT, DeepSeek e Gemini

1. Suba a ponte (troque `chatgpt` por `deepseek` ou `gemini`):

   ```bash
   cd chatgpt
   docker compose up -d --build
   ```

   O volume com o login e a chave da API é criado na primeira subida (`chatgpt-opencode-bridge-data`) e sobrevive a rebuilds.

2. Faça login uma vez: abra o painel (`http://127.0.0.1:4327`), clique em **Abrir Chromium** e entre na conta pela tela remota (noVNC). Depois clique em **Confirmar login**.

3. Pegue a chave da ponte (não a divulgue):

   ```bash
   docker exec chatgpt-opencode-bridge cat /data/api-key
   ```

4. Registre no `~/.config/opencode/opencode.jsonc`, dentro de `"provider"`:

   ```jsonc
   "chatgpt": {
     "npm": "@ai-sdk/openai-compatible",
     "name": "ChatGPT (navegador local)",
     "options": {
       "baseURL": "http://127.0.0.1:4327/v1",
       "apiKey": "COLE_A_CHAVE_AQUI",
       "timeout": 600000,
       "headerTimeout": 600000
     },
     "models": {
       "chatgpt-web": {
         "name": "ChatGPT Web",
         "limit": { "context": 128000, "input": 100000, "output": 16000 }
       }
     }
   }
   ```

   Para DeepSeek e Gemini, troque nome, porta e modelo pela tabela acima.

5. Reinicie o OpenCode e escolha o modelo na lista. O OpenCode só lê a configuração ao abrir: janelas e o servidor `opencode serve` que já estavam rodando precisam ser reiniciados.

## Instalação

**Pelo seu agente de IA (o jeito mais simples).** Abra o Claude Code, o OpenCode ou outro agente no clone do repositório e peça:

> Instale este projeto seguindo o INSTALAR.md.

O agente pergunta quais sites você quer, sobe as pontes, abre uma janela de login por site (você entra na sua conta) e registra tudo no OpenCode. Ele não precisa da sua senha. O roteiro dele está em [`INSTALAR.md`](INSTALAR.md).

**Você mesmo, com um comando.** Precisa de Docker com Compose, Python 3:

```bash
git clone https://github.com/sniperpsp/muse-web-opencode-bridge.git && cd muse-web-opencode-bridge
python3 instalar.py                          # pergunta o que instalar
python3 instalar.py --pontes deepseek,muse   # ou escolha direto (--todas, --sem-abrir)
```

O instalador sobe as pontes, abre a janela de login de cada site, espera você entrar, lê as chaves, testa com um "pong", registra os provedores no `~/.config/opencode/opencode.jsonc` (com backup) e instala `gt-claude` e `gt-opencode`. Pode ser rodado de novo: o que já está pronto é pulado.

**À mão**, passo a passo: as seções "Subir uma ponte" acima e "Gateway" abaixo.

## NVIDIA direto (sem ponte)

Dez modelos da API oficial da NVIDIA entram no OpenCode como perfis **GT NVIDIA <modelo>**, ao lado do GT Auto, cada um com "para que é bom" na parte cinza do seletor. O instalador pergunta se você quer (`python3 instalar.py`), ou rode só eles com `gt-nvidia-key` + `python3 instalar.py --nvidia`. Lista, testes e como acrescentar modelos em [o código do instalador](instalar.py). A chave fica só em `~/.config/gateway/nvidia.key`, nunca no repositório.

## Pool (várias APIs, uma saída só, com fallback)

```bash
cd pool && docker compose up -d --build     # painel em http://127.0.0.1:4380 ; a chave de entrada fica em pool/data/key
```

No painel você cadastra cada provedor (nome, URL base `.../v1`, chave, modelos, limite por minuto) e define a ordem de prioridade. Os clientes (OpenCode etc.) usam sempre `http://127.0.0.1:4380/v1` com o modelo `pool-auto`: a chamada vai para o primeiro da lista e, se ele falhar (erro 5xx, 429, resposta vazia, tempo esgotado), passa para o próximo. Quem falhou "descansa" por um tempo. Detalhes em [`pool/README.md`](pool/README.md).

## Dia a dia

- **Atualizar uma ponte:** `cd <pasta> && docker compose up -d --build`. Espere não haver envio em andamento; o login continua no volume.
- **Ver logs:** `docker logs -f chatgpt-opencode-bridge`. Do pool: `docker logs -f pool-opencode-bridge` ou a seção "Últimas chamadas" do painel.
- **Reenvio de uma chamada:** o OpenCode reenvia o mesmo pedido quando a chamada falha. A ponte reconhece o pedido repetido e volta a ler a resposta que já está na conversa, sem digitar de novo no site.
- **Pedido preso:** o painel tem **Limpar pendentes** e **Reenviar pendentes**. Eles ignoram a sessão que está em andamento. Um pendente antigo (10 min) é liberado quando chega uma mensagem nova.
- **Uma conversa por sessão do OpenCode:** a ponte abre uma conversa nova no site para cada sessão. No ChatGPT, se a conversa ficar grande demais ou quebrar, ela abre uma nova automaticamente.
- **Sessão ocupada (`session_busy`):** só uma chamada por sessão por vez. Espere terminar ou use **Limpar pendentes**.
- **Captcha ou login expirado:** abra a tela remota (noVNC) da ponte e resolva na janela do Chromium.

## Segurança

- A chave da ponte fica no volume (`/data/api-key`) e no seu `opencode.jsonc`; a do pool, em `pool/data/key`. Nunca as coloque no repositório nem no chat.
- Os arquivos `.env`, `data/` e `opencode.json*` estão no `.gitignore`.
- Usar a interface web pela automação pode contrariar os termos do serviço. O risco é seu.

## Estrutura

```
instalar.py instalador (sobe as pontes, abre o login, registra no OpenCode)
INSTALAR.md roteiro para um agente de IA instalar o projeto
muse/       ponte do Muse AI (instalador Windows/WSL, docs, testes)
chatgpt/    ponte do ChatGPT (chatgpt.com)
deepseek/   ponte do DeepSeek (chat.deepseek.com)
gemini/     ponte do Gemini (gemini.google.com)
pool/       várias APIs atrás de uma saída só (painel, fallback, sem dependências)
scripts/    gt-nvidia-key (grava a chave da NVIDIA sem mostrar na tela)
```

As pontes são independentes: cada pasta tem `Dockerfile`, `docker-compose.yml`, `src/` e testes (`npm ci && npm test`). O pool tem o próprio `README.md` e testes (`cd pool && npm test`).

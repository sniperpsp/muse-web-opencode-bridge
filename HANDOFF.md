# Handoff — pontes web → OpenCode

Estado em 2026-12-06. Leia junto com [`AGENTS.md`](AGENTS.md), [`README.md`](README.md) e `muse/docs/ARQUITETURA-E-USO.md`.

## O que é
Quatro pontes (cada uma é um contêiner com Chromium logado no site) que expõem uma API compatível com OpenAI para o OpenCode, mais um `gateway/` que roteia entre elas.

| Ponte | Pasta | Contêiner | Painel / noVNC (host) |
|---|---|---|---|
| Muse | `muse/` | `muse-opencode-bridge` | 127.0.0.1:4317 / 4318 |
| ChatGPT | `chatgpt/` | `chatgpt-opencode-bridge` | 4327 / 4328 |
| DeepSeek | `deepseek/` | `deepseek-opencode-bridge` | 4337 / 4338 |
| Gemini | `gemini/` | `gemini-opencode-bridge` | 4347 / 4348 |

- **Fonte real:** esta pasta (remoto `sniperpsp/muse-web-opencode-bridge`). Os clones `/mnt/e/{chatgpt,deepseek,gemini}-opencode-bridge` são antigos: **nunca** rodar `docker compose` neles (em 2026-11-09 um rebuild por lá regrediu a ponte).
- Antes de rebuild, conferir a origem: `docker inspect <contêiner> --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}'`.
- Rebuild: `cd /mnt/e/muse-opencode-bridge/<ponte> && docker compose up -d --build`. **Derruba a conexão do OpenCode (ECONNRESET)**; só com nenhum envio em andamento.
- Limites ficam no `.env` de cada ponte (Muse: `MUSE_MAX_PROMPT_CHARS=500000`, `MUSE_REQUEST_TIMEOUT_MS=420000`, `MUSE_ROTATE_TURNS=40`, `MUSE_ROTATE_CHARS=250000`, `MUSE_MAX_TABS=2`). `.env` e `opencode.json*` não vão para o git.

## Incidente aberto (2026-12-06): Muse "não responde"
- **Causa:** a sessão do Muse no Chromium da ponte perdeu o login. A página caiu em `https://muse.ai/` com "Log in" e "Choose a Meta Account to log in" (lista de contas, sem campo de e-mail/senha).
- **Sintoma no OpenCode:** `503 muse_page_not_ready` em loop ("A página do Muse ainda não ficou pronta…") e, por consequência, `session_busy` quando o OpenCode repete a chamada.
- **Por que a ponte não avisou "login necessário":** `museReadinessError()` (`muse/src/server.js`, ~linha 558) só considera login quando há `input` de e-mail/senha/código visível. A tela de escolher conta não tem. Então devolve 503 genérico em vez de `401 muse_authentication_required`.
- **Correção para o usuário (feita por ele, é a conta Meta dele; nunca digitar senha):** painel `http://127.0.0.1:4317/` → abrir login → noVNC `http://127.0.0.1:4318` → escolher a conta e concluir → botão "concluir login" no painel. Não precisa reiniciar a ponte.
- **Status: aguardando o usuário refazer o login.** Não foi confirmado que voltou.

### Melhoria proposta (não feita; o usuário ainda não confirmou o rebuild)
1. Em `museReadinessError()`, tratar como login também: botão visível "Log in"/"Entrar" e/ou texto "Choose a Meta Account" / "Use another account" no `body.innerText`, mesmo sem `input`. Resultado: `401 muse_authentication_required` com a mensagem apontando o painel.
2. Teste em `muse/src/browser.test.js` (já tem caso de `muse_page_not_ready`, linha ~121): simular a página de contas e esperar 401.
3. Rodar `cd muse && npm ci && npm test`, commitar, e só então rebuild do contêiner Muse (combinar com o usuário, derruba o OpenCode).
4. Opcional: estado claro "login necessário" no painel e em `/control/status` (hoje mostra "carregando ou temporariamente indisponível").

## Como diagnosticar uma ponte (sem reiniciar)
O painel exige o token de controle, que está embutido no HTML da raiz:
```bash
P=4317   # 4327 chatgpt, 4337 deepseek, 4347 gemini
TOK=$(curl -s localhost:$P/ | grep -o "const token *= *['\"][^'\"]*" | sed "s/.*['\"]//")
curl -s -H "X-Control-Token: $TOK" localhost:$P/control/status        # ready, authenticated, state, url, pendings
curl -s -H "X-Control-Token: $TOK" localhost:$P/control/screenshot -o /tmp/ponte.jpg   # o que o Chromium está vendo
docker logs --tail 50 muse-opencode-bridge
```
Ler `authenticated` e `url` do status e **olhar o screenshot** antes de supor a causa.

## Estado e armadilhas conhecidas
- `pendings` antigos no status do Muse (7 sessões com 12–34 dias, fases `waiting`/`sending`) são lixo de sessões abandonadas, não causam o incidente. Limpar com o botão "Limpar pendentes" do painel (não mexe na sessão ativa) ou editando `/data/conversations.json` do volume `muse-opencode-bridge-data` com backup. Há TTL de 7 dias (`MUSE_CONVERSATION_TTL_DAYS`) para conversas novas.
- Resiliência já implementada (2026-10-20/21): reenvio automático 2x em "Delivery not confirmed", saída de `submission_pending`, catálogo de ferramentas só a cada 6 envios, troca de thread após 300 mil caracteres/40 turnos, retomada de envio entregue após reiniciar (<30 min), resposta aceita após 60 s de texto parado, "Try again" automático, instrução de copiar `oldString` do `read`.
- Protocolo de tool call: o parser aceita várias formas malformadas (commits recentes `fix(protocol)`); logs `tool_call_unparsed` indicam o modelo escrevendo `edit`/`write` fora do formato (corpo depois de `<<<MUSE_FILE_CONTENT_BEGIN>>>`). Não é falha de login.
- MonkeyCode foi avaliado e descartado (o termo de uso proíbe repassar a conta a outras ferramentas).

## Testes
`node gateway/test.mjs` · `python3 -m unittest gateway.test_installer` · `npm ci && npm test` dentro de cada ponte.

## Incidente 2026-12-06 (2): ChatGPT "página não pronta" estando logado
- **Causa:** o ChatGPT passou a ter dois `contenteditable` na página (`aria-label="Ask ChatGPT"`, visível, e `"Work with ChatGPT"`, invisível). O fallback genérico usava `.last()`, que pegava o invisível, então a ponte achava que não havia caixa de mensagem (`authenticated:false`, `muse_page_not_ready`) mesmo logada.
- **Correção:** `chatgpt/src/server.js` (`findComposer` e `isMuseAuthenticated`): `.filter({ visible: true }).last()` no seletor genérico. Contêiner reconstruído e `authenticated:true` confirmado.
- **A fazer:** o mesmo padrão `.last()` existe em `muse/src/server.js` (linhas ~527 e ~602); não falhou lá, mas vale aplicar o mesmo filtro na próxima manutenção da ponte Muse.
- Duas pontes Muse existem: a local (127.0.0.1:4317, usada pelo OpenCode desta máquina) e a do servidor thinkout-srv (`100.75.116.44:4318`, via Tailscale). O Muse local estava deslogado nesta data.

## Incidente 2026-12-06 (3): ChatGPT "Message is too long" no compactar do OpenCode
- **Sintoma:** o site mostrou "Message is too long" no composer com o prompt de compactação do OpenCode colado; antes disso a ponte dava `Escrever a mensagem no ChatGPT excedeu 15000 ms` (colar centenas de milhares de caracteres no `contenteditable` é lento) seguido de `muse_browser_reconnecting`.
- **Causa provável:** o limite do site é por tokens, não por caracteres. `gateway/LIMITES.md` mediu 475k caracteres como o máximo (500k recusado) com texto comum; conteúdo de código/JSON tem mais tokens por caractere e estoura antes.
- **Ajuste feito (só configuração, fora do git):** `chatgpt/.env` `MUSE_MAX_PROMPT_CHARS` 480000 → **300000**; contêiner recriado, `authenticated:true`. A ponte já corta o histórico para caber (`fitHistory`/`capMessages`) e responde `context_length_exceeded` acima do limite.
- **Não medido:** o limite real atual do site. Se ainda recusar, reduzir mais (200000) ou implementar envio em partes/anexo `.txt` (não existe hoje).
- **Cuidado:** não encher o composer da ponte com testes de tamanho grande (travou a página e exigiu `docker restart`).

## Incidente 2026-12-06 (4): compactação do OpenCode "did not match the required template" no ChatGPT
- **Causa:** o ChatGPT devolve os títulos como `<h2><strong>Objective</strong></h2>`; `toMarkdown` virava `## **Objective**`. O validador do OpenCode compara a linha inteira com `## Objective` (lista: Objective, Requirements, Decisions, Work State, Next Move, Relevant Files, Important Context; subtítulos `### Completed/Active/Blocked`), então recusava duas vezes. Achado pelo log novo (`head`, `h2Lines`) no evento `completed`.
- **Correção:** `toMarkdown` (`src/protocol.js`) remove `**`/`__` do texto dos títulos. Teste novo em `chatgpt/src/protocol.test.js`. Aplicado só no chatgpt (deepseek e gemini têm o mesmo trecho e podem ter o mesmo problema; não foram tocados a pedido do usuário).
- **Log novo** no evento `completed` do ChatGPT: `tools`, `markdown`, `returnedChars`, `h2Lines`, `head` (80 caracteres).
- A "conversa muito longa" no ChatGPT (`thread_abandoned: message_too_long`) acontece na 1ª tentativa e é tratada: a ponte abre conversa nova e reenvia (~117 mil caracteres, aceito).

## 2026-12-07: ponte Gemini removida do uso
- Motivo: pesada (≈1 GB de RAM, histórico de CPU alta) e a menos confiável (~100k de contexto).
- Feito nesta máquina: contêiner `gemini-opencode-bridge` parado e removido (`docker compose down` em `gemini/`); provedor `gemini` retirado do `~/.config/opencode/opencode.jsonc` (backup `opencode.jsonc.bak-sem-gemini-20261207`). O volume `gemini-opencode-bridge-data` (login do Gemini) foi mantido; apague com `docker volume rm gemini-opencode-bridge-data` se não for voltar.
- Código `gemini/` continua no repositório (não apagado). `gateway/scripts/gt-gateway` ainda cita `gemini` na cadeia padrão; o gateway não está em execução aqui (a porta 8787 é do caveman-proxy). Se for usar o gateway, tirar `gemini` da cadeia.
- Para voltar: `cd gemini && docker compose up -d --build` e recolocar o provedor `gemini` (baseURL `http://127.0.0.1:4347/v1`) no `opencode.jsonc`.

## Incidente 2026-12-07 (5): "Message is too long" no ChatGPT em modo Instant
- **Causa:** o limite do site depende do modo. No **Instant** o botão de enviar fica desabilitado com ~215 mil caracteres ("Message is too long"); no **High** a mesma mensagem passa. A ponte devolvia 502 "não encontrei o botão de envio" em loop.
- **Correção (`chatgpt/src/server.js`):** `ensureHighEffort()` roda antes de cada envio novo: se o botão "Select ChatGPT model" não mostra "High", abre o menu, foca o slider de esforço (`[role=slider][aria-valuemax]`), aperta `End` e fecha. Nunca derruba o envio (log `muse_effort`). Testado: Instant → High sozinho.
- **Rede de segurança:** botão desabilitado após colar → limpa o campo, `effectiveMaxChars` cai para 70% do tamanho recusado (mín. 60 mil) e responde 503 `muse_prompt_too_large_retry` (o OpenCode repete menor). `MUSE_MAX_PROMPT_CHARS` no `.env`: 200000.
- **Log novo:** `muse_request_shape` (papel:tamanho de cada mensagem). O prompt de sistema do OpenCode sozinho tem ~114 mil caracteres.
- Se o site mudar o menu, `ensureHighEffort` só loga erro; ajustar o seletor do botão/slider.

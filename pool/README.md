# Pool de APIs

Uma saída só (`/v1/chat/completions`, formato OpenAI) para várias APIs. Você cadastra cada provedor num painel (URL + chave) e o pool tenta em ordem; se um falha, vai para o próximo. Sem dependências (Node 20+, só a biblioteca padrão).

```bash
docker compose up -d --build        # painel e API em http://127.0.0.1:4380
cat data/key                        # chave de entrada (painel e clientes)
```

## Usar

- **Painel:** abra `http://127.0.0.1:4380`, entre com a chave de `data/key` e clique em **+ Adicionar**. Dá para **Buscar modelos do provedor**, **Testar**, mudar a ordem (↑ ↓), ligar/desligar e ver as últimas chamadas.
- **Cliente (OpenCode, curl...):** base URL `http://127.0.0.1:4380/v1`, chave = a de `data/key`, modelo `pool-auto`. `GET /v1/models` lista `pool-auto` e cada `provedor/modelo`.
- **Imagens:** em cada provedor, o campo "Modelos que leem imagem" marca quais modelos enxergam. Um pedido com imagem no `pool-auto`, ou o modelo `pool-visao`, usa só esses (se nenhum estiver marcado, usa todos).
- **APIs obliteradas:** marque "API obliterada" no cadastro. Ela sai do `pool-auto` e passa a valer só no modelo `pool-obliterado`. Os grupos não se misturam: o fallback de um nunca cai no outro, nem ao pedir um modelo pelo nome. Se o provedor tem modelos dos dois tipos, cadastre-o duas vezes. Em imagem/vídeo, envie `"model":"pool-obliterado"`.
- **Modelo específico:** `provedor/modelo` (ou só o id do modelo) vai primeiro; se ele falhar, segue pelos outros (desmarque no painel para não seguir).
- A resposta traz `X-Pool-Provider` e `X-Pool-Model` com quem respondeu.

## Formato Anthropic (Claude Code)

Além de `/v1/chat/completions`, o pool aceita `POST /v1/messages` e `/v1/messages/count_tokens` no formato da Anthropic. Ele traduz para OpenAI, usa o mesmo fallback e traduz a resposta de volta (texto, imagem, ferramentas e streaming). A chave vale em `x-api-key` ou `Authorization: Bearer`.

```bash
export ANTHROPIC_BASE_URL=http://127.0.0.1:4380
export ANTHROPIC_AUTH_TOKEN=$(cat /mnt/e/muse-opencode-bridge/pool/data/key)
claude --continue          # retoma a última conversa usando o pool
unset ANTHROPIC_BASE_URL ANTHROPIC_AUTH_TOKEN   # volta para a assinatura
```

- Modelos `claude-*` pedidos pelo Claude Code viram `pool-auto`. Para fixar um modelo: `ANTHROPIC_MODEL=provedor/modelo`.
- Blocos `thinking` e `cache_control` são ignorados. O `<think>` dos provedores é removido.
- A qualidade depende do modelo que responder: escolha no painel os que lidam bem com ferramentas.

## Franquia de tokens

- **Consumido:** o pool soma os tokens de cada chamada (campo `usage` da resposta; se o provedor não informar, estima 4 caracteres por token e conta como "estimado"). Fica em `data/usage.json` e sobrevive a reinício.
- **Restante:** vem de uma de duas fontes, mostrada no painel: (1) o saldo que o próprio provedor informa (serviços estilo New-API, como o bansos.gratis, em `/dashboard/billing/subscription`; marque "Consultar o saldo no provedor" e ajuste os tokens por US$); (2) o saldo que você digita, menos o que o pool medir depois disso.
- O topo do painel soma o restante e o consumido de todos os provedores.

## Usar em outras plataformas

No fim do painel, "Usar em outras plataformas" mostra o JSON pronto (OpenCode e genérico), as variáveis de ambiente e um `curl`, sempre com a lista de modelos atual. Há "Copiar com a chave", "Copiar sem a chave" e "Baixar".

## Como o fallback decide

| O que aconteceu | O que o pool faz |
|---|---|
| 5xx, rede, tempo esgotado, resposta sem `choices`, stream vazio | próximo; o modelo "descansa" 20 s, 40 s, 80 s... (máx. 5 min) |
| 429 | próximo; descansa o `Retry-After` (ou 30 s) |
| 402 / 403 | próximo; esse modelo descansa 10 min (sem saldo/acesso) |
| 401 | próximo; o provedor inteiro fica bloqueado 10 min (chave recusada) |
| 404 | próximo; o modelo descansa 5 min |
| 400 / 422 | próximo, sem descanso (o erro é do pedido) |
| tudo descansando | tenta mesmo assim até 3 (menos chave recusada) |
| 503 "ocupado / fila cheia" (busy, queue, overload) | o **provedor inteiro** descansa 15 s, 30 s, 60 s... (máx. 2 min) e vai direto para o próximo provedor, sem tentar os outros modelos dele |
| 3 falhas seguidas no mesmo provedor (qualquer modelo) | mesmo descanso do provedor inteiro; o primeiro sucesso zera |

## Estratégia e afinidade

- **Estratégia do `pool-auto`/`pool-visao`** (topo do painel): *ordem* (de cima para baixo, padrão), *rodízio* (cada pedido começa por um provedor diferente, divide a carga entre cotas grátis) ou *o mais rápido primeiro* (tempo médio medido por modelo; modelos ainda sem medida são tentados para entrar na conta).
- **Afinidade de sessão:** pedidos com o mesmo `X-OpenCode-Session-Id` (ou `X-Session-Id`) voltam para o provedor/modelo que respondeu por último, por até 30 min, enquanto ele estiver bem. Importante para as pontes de navegador, que guardam a conversa na aba. Vale só para `pool-auto`/`pool-visao`.
- Disjuntor, estratégia e afinidade vieram de ideias do [OmniRoute](https://github.com/cheaper-inference/OmniRoute) (MIT), reescritas aqui sem dependências.

- **Limite por minuto** (campo do provedor): o pool conta as próprias chamadas e pula o provedor sem chamá-lo quando chega no limite. Use para planos tipo "20 RPM".
- **Streaming:** o fallback só vale até o primeiro pedaço da resposta. Se o provedor cair no meio do stream, a conexão termina.
- Descansos e contadores ficam em memória (reiniciar zera). Os provedores ficam em `data/providers.json`.

## Segurança

- Só escuta em `127.0.0.1` (o compose publica assim). Para expor fora, ponha atrás de HTTPS e troque a chave (`POOL_KEY` ou apague `data/key`).
- A chave do pool é exigida em tudo, exceto `/health` e nos arquivos do painel (que não têm segredo). 10 tentativas erradas por minuto bloqueiam o IP.
- As chaves dos provedores ficam em `data/providers.json` e **nunca** voltam pela API do painel (só `sk-…abcd`). Em disco do Windows (`/mnt/e`) o chmod 600 não vale; prefira uma pasta do WSL se isso importar. Não grava prompts nem respostas, só o resultado de cada chamada.
- `data/` está no `.gitignore`.

## Testes

```bash
npm test      # provedores falsos: 503, 429, 401, vazio, stream, limite por minuto, ordem
```

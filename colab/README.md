# Painel do Colab

Liga e desliga a máquina do Colab que serve o modelo do provedor "Colab Abliterado" do pool. A tela é a página **Colab** do painel do pool (http://127.0.0.1:4380/#colab). Não usa porta: o pool fala com `painel.py` pelo soquete `~/.config/colab-painel/sock/painel.sock`.

- **Entrar / Sair:** uma conta Google por vez, trocada à mão. Não guarda várias contas nem faz rodízio: o Colab proíbe usar várias contas para contornar limites.
- **Ligar:** cria a máquina com a placa escolhida (Colab CLI), instala o Strata, baixa e carrega o modelo, testa, abre o caminho por SSH (`colab ssh`, em 172.17.0.1:8096, sem endereço público; o modelo exige uma chave nova a cada vez) e atualiza o pool. A página mostra as etapas. Se a máquina nova perder o pedido, reenvia até 3 vezes.
- **Modelo e placa:** escolhidos na página, com a máquina desligada. A lista (e o tamanho da conversa em cada placa) está em `MODELOS`, no `painel.py`.
- **Medido na T4:** Qwen4 35B abliterado cabe inteiro na placa, 54 tokens/s e lê 800/s. Muse Glimmer 1.5 30B usa ferramentas, mas a 11 tokens/s e lendo devagar demais para o jcode: só L4/A100 (ainda não testado nelas).
- **Desligar:** desativa no pool, encerra a máquina e confere com o Colab. Se não confirmar, tenta de novo a cada minuto.
- **Sem uso:** desliga sozinho (padrão 30 min), contando a última resposta do provedor no log do pool.
- **Ligar sozinha (opcional, vem desativado):** com a máquina desligada, um pedido ao `pool-obliterado` ou a um modelo do Colab que ninguém conseguiu responder chama `/api/acordar`. O pool devolve 409 com o aviso de que está ligando (o jcode mostra na hora); a pessoa manda de novo depois. Não religa por 5 min após desligar à mão nem por 10 min após falhar.
- **Contexto:** a conversa fica no cliente (jcode/OpenCode), que reenvia o histórico a cada pedido. O limite depende do modelo e da placa (100 mil tokens no Qwen4 35B) e vai para o campo `contexto` do pool.
- **`jcode-colab`:** jcode sem as regras globais nem skills e com 6 ferramentas, para sobrar espaço (o normal gasta ~9 mil tokens só de instruções). Regras dele em `~/.jcode-colab/external/AGENTS.md`.

**Pelo notebook (sem o painel):** cole `notebook_bloco1_qwen4.py` numa célula e `notebook_bloco2.py` em outra. O bloco 1 liga o Qwen4 na porta 8095; o 2 abre https://ia.thinkoutbox.com.br. Sem saldo, o Colab pode encerrar a máquina: a regra dele proíbe usar principalmente por fora da tela do notebook.

Instalar: `uv tool install google-colab-cli --with keyrings.alt`. O token fica em `~/.local/share/python_keyring/` (0600), fora do repositório.
Serviço: `systemctl --user status colab-painel`. Teste (simulado): `python3 test_painel.py`.
Limite: o vigia roda neste PC. Com o PC desligado, quem encerra a máquina é a inatividade do próprio Colab.
Regra do Colab (FAQ): SSH/controle remoto só com saldo de créditos. Com 0, o painel recusa ligar, e desliga se acabarem no meio. O túnel grátis da Cloudflare foi abandonado em 28/12/2026: conectava, mas o endereço não aparecia no DNS.

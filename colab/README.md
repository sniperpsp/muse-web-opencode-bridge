# Painel do Colab

Liga e desliga a máquina do Colab que serve o modelo do provedor "Colab Abliterado" do pool. A tela é a página **Colab** do painel do pool (http://127.0.0.1:4380/#colab). Não usa porta: o pool fala com `painel.py` pelo soquete `~/.config/colab-painel/sock/painel.sock`.

- **Entrar / Sair:** uma conta Google por vez, trocada à mão. Não guarda várias contas nem faz rodízio: o Colab proíbe usar várias contas para contornar limites.
- **Ligar:** cria a máquina com a placa escolhida (Colab CLI), instala o Ollama, carrega o modelo, abre o túnel e atualiza a URL no pool.
- **Modelo e placa:** escolhidos na página, com a máquina desligada. A lista (e o tamanho da conversa em cada placa) está em `MODELOS`, no `painel.py`.
- **Desligar:** desativa no pool, encerra a máquina e confere com o Colab. Se não confirmar, tenta de novo a cada minuto.
- **Sem uso:** desliga sozinho (padrão 30 min), contando a última resposta do provedor no log do pool.
- **Contexto:** a conversa fica no cliente (jcode/OpenCode), que reenvia o histórico a cada pedido. O limite depende do modelo e da placa (32 mil tokens na T4) e vai para o campo `contexto` do pool.
- **`jcode-colab`:** jcode sem as regras globais nem skills e com 6 ferramentas, para sobrar espaço (o normal gasta ~9 mil tokens só de instruções). Regras dele em `~/.jcode-colab/external/AGENTS.md`.

Instalar: `uv tool install google-colab-cli --with keyrings.alt`. O token fica em `~/.local/share/python_keyring/` (0600), fora do repositório.
Serviço: `systemctl --user status colab-painel`. Teste (simulado): `python3 test_painel.py`.
Limite: o vigia roda neste PC. Com o PC desligado, quem encerra a máquina é a inatividade do próprio Colab.

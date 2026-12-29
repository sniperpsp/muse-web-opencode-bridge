# IA local (Strata) no pool

Qwen4-35B-A3B abliterated rodando no Windows (RX 7600 8 GB + RAM), provedor "PC Local", primeiro do `pool-obliterado`.

- Pelo painel do pool: no cartão "PC Local", **Desligar do PC** / **Ligar no PC**. Mexe no modelo e no cadastro juntos (serviço `colab-painel`, classe `Local` em `colab/painel.py`).
- Ligar (PowerShell): `strata launch --preset "Abliterado"`. Desligar: `strata launch --stop --preset "Abliterado"`.
- Conversa de 100 mil tokens (`--context 102400`; campo `contexto` do provedor no pool = 102400, mudar os dois juntos). Medido: lê ~990 tokens/s (83 mil em 84 s) e responde a ~44 tokens/s com a conversa cheia.
- Deixe 14 a 15 GB de RAM livres antes de ligar: com menos, ele lê do SSD e cai de ~48 para menos de 10 tokens/s.
- `ponte.py` (serviço `systemctl --user status ia-local-ponte`) leva o pool até o 127.0.0.1:8095 do Windows. Escuta só em 172.17.0.1.
- Desligado, o pool passa para o próximo do grupo (Colab).

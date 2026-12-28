# IA local (Strata) no pool

Qwen4-35B-A3B abliterated rodando no Windows (RX 7600 8 GB + RAM), provedor "PC Local", primeiro do `pool-obliterado`.

- Ligar (PowerShell): `strata launch --preset "Abliterado"`. Desligar: `strata launch --stop --preset "Abliterado"`.
- Conversa de 64 mil tokens (`--context 64k`; campo `contexto` do provedor no pool = 65536, mudar os dois juntos).
- Deixe 13 a 14 GB de RAM livres antes de ligar: com menos, ele lê do SSD e cai de ~48 para menos de 10 tokens/s.
- `ponte.py` (serviço `systemctl --user status ia-local-ponte`) leva o pool até o 127.0.0.1:8095 do Windows. Escuta só em 172.17.0.1.
- Desligado, o pool passa para o próximo do grupo (Colab).

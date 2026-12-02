"""Roda o pipeline completo em modo demo numa pasta temporária e confere o
contrato dos arquivos gerados (critério de aceite: --demo gera os JSON)."""
import json

import utils
from rodar_api import main

ESPERADOS = ["meta.json", "times.json", "escudos.json", "partidas.json", "artilheiros.json", "assistencias.json",
             "cartoes.json", "forma_externa.json", "desfalques.json", "historico_anos.json", "historico_probabilidades.json",
             "historico_previsoes.json", "competicoes_externas.json", "historico_temporadas.json", "modelo_saida.json"]


def test_demo_gera_contrato(tmp_path):
    antes = utils.DATA_DIR
    try:
        assert main(["--demo", "--simulacoes", "150", "--saida", str(tmp_path)]) == 0
        for nome in ESPERADOS:
            assert (tmp_path / nome).exists(), nome
        meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
        assert meta["modo"] == "demo" and meta["total_rodadas"] == 38 and meta["rodada_atual"] > 0
        escudos = json.loads((tmp_path / "escudos.json").read_text(encoding="utf-8"))
        assert len(escudos) == 20 and all(v.startswith("data:image/") for v in escudos.values())
        partidas = json.loads((tmp_path / "partidas.json").read_text(encoding="utf-8"))
        assert {p["status"] for p in partidas} >= {"encerrado", "agendado", "adiado", "ao_vivo"}
        probs = json.loads((tmp_path / "historico_probabilidades.json").read_text(encoding="utf-8"))
        rodadas = sorted({s["rodada"] for s in probs["snapshots"]})
        assert rodadas == list(range(1, meta["rodada_atual"] + 1))  # uma linha por rodada, sem buracos
        # segunda execução sem mudanças não duplica snapshot (idempotente)
        n_antes = len(probs["snapshots"])
        assert main(["--demo", "--simulacoes", "150", "--saida", str(tmp_path)]) == 0
        probs2 = json.loads((tmp_path / "historico_probabilidades.json").read_text(encoding="utf-8"))
        assert len(probs2["snapshots"]) == n_antes
    finally:
        utils.set_data_dir(antes)

"""Roda o pipeline completo em modo demo numa pasta temporária e confere o
contrato dos arquivos gerados (critério de aceite: --demo gera os JSON)."""
import json

import utils
from rodar_api import main

ESPERADOS = ["meta.json", "times.json", "partidas.json", "artilheiros.json", "assistencias.json",
             "cartoes.json", "forma_externa.json", "desfalques.json", "historico_anos.json", "historico_probabilidades.json",
             "historico_previsoes.json", "competicoes_externas.json", "historico_temporadas.json", "modelo_saida.json"]


def ler(caminho):
    return json.loads(caminho.read_text(encoding="utf-8"))


def test_demo_gera_contrato(tmp_path):
    antes = utils.DATA_ROOT
    pasta = tmp_path / "2026"
    try:
        cmd = ["--demo", "--temporada", "2026", "--demo-rodada", "25", "--simulacoes", "150", "--saida", str(tmp_path)]
        assert main(cmd) == 0
        for nome in ESPERADOS:
            assert (pasta / nome).exists(), nome
        meta = ler(pasta / "meta.json")
        assert meta["modo"] == "demo" and meta["total_rodadas"] == 38 and meta["rodada_atual"] > 0
        assert meta["status_temporada"] == "em_andamento"
        escudos = {k: v for k, v in ler(tmp_path / "escudos.json").items() if not k.startswith("_")}
        assert len(escudos) >= 20 and all(v.startswith("data:image/") for v in escudos.values())
        partidas = ler(pasta / "partidas.json")
        assert {p["status"] for p in partidas} >= {"encerrado", "agendado", "adiado"}
        probs = ler(pasta / "historico_probabilidades.json")
        rodadas = sorted({s["rodada"] for s in probs["snapshots"]})
        assert rodadas == list(range(1, meta["rodada_atual"] + 1))  # uma linha por rodada, sem buracos
        # o modelo de cada rodada: jogos que faltavam + os já encerrados até ela = 380
        mr = ler(pasta / "modelo_rodadas.json")
        assert set(map(str, range(1, meta["rodada_atual"]))) <= set(mr["rodadas"])
        for r in ("1", "10"):
            foto = mr["rodadas"][r]
            assert len(foto["partidas"]) == sum(1 for p in partidas if p["rodada"] > int(r) or p["status"] != "encerrado")
            assert all(len(v[0]) == 2 * len(mr["fatores"]) for v in foto["partidas"].values())
            assert abs(sum(c[0][0] for c in foto["clubes"].values()) - 1) < 0.01  # um campeão por simulação
        indice = ler(tmp_path / "temporadas.json")
        assert [a["ano"] for a in indice["anos"]] == [2026]
        # segunda execução sem mudanças não duplica snapshot (idempotente)
        n_antes = len(probs["snapshots"])
        assert main(cmd) == 0
        assert len(ler(pasta / "historico_probabilidades.json")["snapshots"]) == n_antes
    finally:
        utils.set_data_root(antes)


def test_demo_varios_anos(tmp_path):
    """2026 completo + 2027 em pré-temporada: quem caiu em 2026 não está em 2027."""
    antes = utils.DATA_ROOT
    try:
        assert main(["--demo", "--temporada", "2026", "2027", "--simulacoes", "150", "--saida", str(tmp_path)]) == 0
        m26, m27 = ler(tmp_path / "2026" / "meta.json"), ler(tmp_path / "2027" / "meta.json")
        assert m26["status_temporada"] == "encerrada" and m27["status_temporada"] == "pre_temporada"
        indice = ler(tmp_path / "temporadas.json")
        assert sorted(a["ano"] for a in indice["anos"]) == [2026, 2027]
        assert (tmp_path / "historico" / "2026.json").exists()  # a temporada encerrada vira histórico
        hist27 = ler(tmp_path / "2027" / "historico_temporadas.json")
        assert "2026" in hist27["temporadas"]
        times26 = {t["id"] for t in ler(tmp_path / "2026" / "times.json")}
        times27 = {t["id"] for t in ler(tmp_path / "2027" / "times.json")}
        assert len(times27) == 20 and len(times26 - times27) == 4
        final = hist27["temporadas"]["2026"]["desfecho"]["rebaixados"]
        assert set(final) == times26 - times27
    finally:
        utils.set_data_root(antes)

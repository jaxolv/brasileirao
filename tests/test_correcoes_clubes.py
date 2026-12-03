"""Correções manuais de clubes (config/overrides.json → "clubes"): nome, sigla e brasão."""
import io
import json

from PIL import Image

import rodar_api
import utils
from rodar_api import aplicar_correcoes_clubes, main, renomear_historico

TIMES = [{"id": 1766, "nome": "Mineiro", "sigla": "CAM"}, {"id": 1767, "nome": "Grêmio", "sigla": "FBP"},
         {"id": 1769, "nome": "Palmeiras", "sigla": "PAL"}]


def test_corrige_por_id_e_por_nome():
    ov = {"clubes": {"_leia_me": "x", "1766": {"nome": "Atlético-MG"},
                     "gremio": {"sigla": "GRE", "escudo": "config/escudos/gremio.png"}}}
    out = {t["id"]: t for t in aplicar_correcoes_clubes(TIMES, ov)}
    assert out[1766]["nome"] == "Atlético-MG" and out[1766]["sigla"] == "CAM"
    assert out[1767]["nome"] == "Grêmio" and out[1767]["sigla"] == "GRE"
    assert out[1767]["escudo_arquivo"] == "config/escudos/gremio.png"
    assert out[1769] == TIMES[2]
    assert TIMES[0]["nome"] == "Mineiro"  # não altera a lista original


def test_sem_correcoes_nao_muda_nada():
    assert aplicar_correcoes_clubes(TIMES, {}) is TIMES
    assert aplicar_correcoes_clubes(TIMES, {"clubes": {"_1766": {"nome": "Exemplo desligado"}}})[0]["nome"] == "Mineiro"


def test_renomeia_historico_sem_alterar_original():
    hist = {"2025": {"times": {"1766": "Mineiro", "1769": "Palmeiras"}, "partidas": [[1, "", 1766, 1769, 1, 0]]}}
    out = renomear_historico(hist, {"clubes": {"Mineiro": {"nome": "Atlético-MG"}}})
    assert out["2025"]["times"] == {"1766": "Atlético-MG", "1769": "Palmeiras"}
    assert out["2025"]["partidas"] == hist["2025"]["partidas"]
    assert hist["2025"]["times"]["1766"] == "Mineiro"


def test_pipeline_aplica_nome_e_brasao(tmp_path, monkeypatch):
    """Roda o demo com uma correção ativa: nome em times.json e brasão próprio em escudos.json."""
    imagem = tmp_path / "meu_escudo.png"
    buf = io.BytesIO()
    Image.new("RGBA", (40, 40), (200, 0, 0, 255)).save(buf, "PNG")
    imagem.write_bytes(buf.getvalue())

    real = utils.config_path
    ov_arquivo = tmp_path / "overrides.json"
    base_ov = json.loads(real("overrides.json").read_text(encoding="utf-8"))  # só para manter o formato
    antes = utils.DATA_ROOT
    try:
        # 1ª execução sem correção, para descobrir o id de um clube demo
        assert main(["--demo", "--temporada", "2026", "--demo-rodada", "5", "--simulacoes", "50",
                     "--saida", str(tmp_path / "d")]) == 0
        times = json.loads((tmp_path / "d" / "2026" / "times.json").read_text(encoding="utf-8"))
        alvo = times[0]
        base_ov["clubes"] = {str(alvo["id"]): {"nome": "Nome Corrigido", "sigla": "NCO", "escudo": str(imagem)}}
        ov_arquivo.write_text(json.dumps(base_ov), encoding="utf-8")
        monkeypatch.setattr(rodar_api.utils, "config_path",
                            lambda n: ov_arquivo if n == "overrides.json" else real(n))
        escudo_antes = json.loads((tmp_path / "d" / "escudos.json").read_text(encoding="utf-8"))[str(alvo["id"])]
        assert main(["--demo", "--temporada", "2026", "--demo-rodada", "5", "--simulacoes", "50",
                     "--saida", str(tmp_path / "d")]) == 0
        times = {t["id"]: t for t in json.loads((tmp_path / "d" / "2026" / "times.json").read_text(encoding="utf-8"))}
        assert times[alvo["id"]]["nome"] == "Nome Corrigido" and times[alvo["id"]]["sigla"] == "NCO"
        assert "escudo_arquivo" not in times[alvo["id"]]
        escudo_depois = json.loads((tmp_path / "d" / "escudos.json").read_text(encoding="utf-8"))[str(alvo["id"])]
        assert escudo_depois.startswith("data:image/") and escudo_depois != escudo_antes
    finally:
        utils.set_data_root(antes)

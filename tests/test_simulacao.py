"""A simulação em Python (snapshot do servidor) e a do site (Web Worker) usam
a mesma lógica: com a mesma entrada, as probabilidades batem dentro do erro
de Monte Carlo."""
import json
import random
import shutil
import subprocess

import pytest

from conftest import times_ficticios
from simulacao import simular
from test_paridade_js import core_js_source
from utils import load_config


def entrada_exemplo():
    rnd = random.Random(1)
    times = times_ficticios(20)
    ids = [t["id"] for t in times]
    base = {str(t): {"P": rnd.randint(20, 50), "J": 30, "V": 10, "E": 5, "D": 15, "GP": 40, "GC": 35, "CA": 50, "CV": 3} for t in ids}
    jogos, pid = [], 1
    for _ in range(80):
        m, v = rnd.sample(ids, 2)
        jogos.append({"id": pid, "m": m, "v": v, "lm": rnd.uniform(0.8, 2.0), "lv": rnd.uniform(0.6, 1.6)})
        pid += 1
    comp = {"participantes": [{"id": ids[0], "nome": "A", "tipo": "serie_a", "elo": 1700}, {"id": 900, "nome": "Ext", "tipo": "ext", "elo": 1650}],
            "chaveamento": [[ids[0], 900]], "ida_e_volta": True, "final_jogo_unico": False}
    return {"times": ids, "nomes": {str(t["id"]): t["nome"] for t in times}, "base": base, "h2h_base": {},
            "cartoes": {str(t): [2.2, 0.12] for t in ids}, "rho": -0.05, "max_gols": 10,
            "donos_fixos": {}, "externas": {"copa_do_brasil": comp}, "par_copas": {"mu": 0.2231, "casa": 0.3, "beta": 0.0018}}, jogos


def test_probabilidades_somam_e_respeitam_vagas():
    entrada, jogos = entrada_exemplo()
    cfg = load_config("vagas.json")
    r = simular(entrada, jogos, cfg, n=500, semente=3)
    soma_titulo = sum(c["titulo"] for c in r["clubes"].values())
    soma_reb = sum(c["rebaixamento"] for c in r["clubes"].values())
    assert abs(soma_titulo - 1) < 1e-9 and abs(soma_reb - 4) < 1e-9


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js não instalado")
def test_python_e_js_concordam():
    entrada, jogos = entrada_exemplo()
    cfg = load_config("vagas.json")
    n = 4000
    py = simular(entrada, jogos, cfg, n=n, semente=11)
    ent_js = dict(entrada, jogos=jogos, fixos={}, vagas_cfg=cfg, n=n, semente=11)
    script = core_js_source() + "\nconst e=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(Core.simular(e)));"
    res = subprocess.run([shutil.which("node"), "-e", script], input=json.dumps(ent_js), capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr
    js = json.loads(res.stdout)
    for tid, c in py["clubes"].items():
        for k in ("titulo", "lib_qualquer", "sula", "rebaixamento"):
            assert abs(c[k] - js["clubes"][tid][k]) < 0.035, (tid, k, c[k], js["clubes"][tid][k])
        assert abs(c["pontos_esperados"] - js["clubes"][tid]["pontos_esperados"]) < 0.6

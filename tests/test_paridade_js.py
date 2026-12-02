"""Garante que a classificação e o motor de vagas do site (JavaScript) dão
exatamente o mesmo resultado que a versão Python. Requer Node.js; sem ele, o
teste é pulado."""
import json
import os
import random
import re
import shutil
import subprocess

import pytest

from classificacao import classificar
from conftest import ROOT, jogo, times_ficticios
from vagas import calcular_vagas

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js não instalado")


def core_js_source() -> str:
    override = os.environ.get("CORE_JS_PATH")
    if override:
        return open(override, encoding="utf-8").read()
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    m = re.search(r'<script id="core-lib">(.*?)</script>', html, re.S)
    assert m, "bloco <script id=\"core-lib\"> não encontrado no index.html"
    return m.group(1)


def rodar_js(payload: dict) -> dict:
    script = core_js_source() + """
const entrada = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const saida = {tabelas: entrada.tabelas.map(t => Core.classificar(entrada.partidas[t.p], t.filtro, entrada.times)),
               vagas: entrada.vagas.map(v => Core.calcularVagas(v.ordem, v.cfg, v.donos))};
process.stdout.write(JSON.stringify(saida));
"""
    res = subprocess.run([NODE, "-e", script], input=json.dumps(payload), capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def temporada_aleatoria(rnd, times, n):
    partidas = []
    for pid in range(1, n + 1):
        m, v = rnd.sample([t["id"] for t in times], 2)
        partidas.append(jogo(pid, rnd.randint(1, 38), m, v, rnd.choice([0, 0, 1, 1, 2, 3]), rnd.choice([0, 0, 1, 1, 2]),
                             cartoes=(rnd.randint(0, 3), rnd.choice([0, 0, 0, 1]), rnd.randint(0, 3), rnd.choice([0, 0, 0, 1]))))
    return partidas


def test_classificacao_igual_em_python_e_js():
    rnd = random.Random(7)
    times = times_ficticios(8)
    partidas = [temporada_aleatoria(rnd, times, rnd.randint(4, 30)) for _ in range(60)]
    filtros = [None, {"rodada_max": 19}, {"rodada_min": 20}, {"mando": "mandante"}, {"mando": "visitante"}]
    tabelas = [{"p": i, "filtro": f} for i in range(len(partidas)) for f in filtros]
    js = rodar_js({"partidas": partidas, "times": times, "tabelas": tabelas, "vagas": []})
    campos = ["time_id", "pos", "P", "J", "V", "E", "D", "GP", "GC", "SG", "CA", "CV", "ultimos", "criterio", "sorteio", "desempate"]
    for t, tab_js in zip(tabelas, js["tabelas"]):
        tab_py = classificar(partidas[t["p"]], t["filtro"], times)
        assert [{c: l[c] for c in campos} for l in tab_py] == [{c: l[c] for c in campos} for l in tab_js]


def test_vagas_iguais_em_python_e_js(cfg_vagas):
    rnd = random.Random(3)
    casos = []
    for _ in range(300):
        cfg = json.loads(json.dumps(cfg_vagas))
        for r in cfg["rotas"]:
            r["ativa"] = rnd.random() < 0.6
            if r["id"] == "cdb_vice":
                r["herda_ativo"] = rnd.random() < 0.3
        ordem = rnd.sample(range(1, 21), 20)
        donos = {r["id"]: rnd.choice([None, "EXT", "BR:Clube B"] + list(range(1, 21)) * 3)
                 for r in cfg["rotas"] if r["ativa"]}
        casos.append({"ordem": ordem, "cfg": cfg, "donos": donos})
    js = rodar_js({"partidas": [], "times": [], "tabelas": [], "vagas": casos})
    for caso, res_js in zip(casos, js["vagas"]):
        res_py = calcular_vagas(caso["ordem"], caso["cfg"], caso["donos"])
        zonas_py = {str(k): v for k, v in res_py["zonas"].items()}
        assert zonas_py == res_js["zonas"], caso
        for chave in ("lib_total", "g_tabela", "via_copas", "cortes", "rotas_indefinidas", "fora_da_tabela"):
            assert res_py[chave] == res_js[chave], (chave, caso)

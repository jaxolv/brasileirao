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
from vagas import calcular_vagas, donos_das_competicoes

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
               vagas: entrada.vagas.map(v => Core.calcularVagas(v.ordem, v.cfg, v.donos)),
               donos: (entrada.donos || []).map(d => Core.donosDasCompeticoes(d.cfg, d.comps))};
process.stdout.write(JSON.stringify(saida));
"""
    res = subprocess.run([NODE, "-e", script], input=json.dumps(payload), capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def test_percentuais_exibidos_somam_100():
    rnd = random.Random(11)
    trios = [[0.5363, 0.2469, 0.2168], [1 / 3, 1 / 3, 1 / 3], [1, 0, 0]]
    for _ in range(2000):
        x = [rnd.random() for _ in range(3)]
        trios.append([v / sum(x) for v in x])
    script = core_js_source() + """
const trios = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(trios.map(t => Core.percentuais100(t, 1))));
"""
    res = subprocess.run([NODE, "-e", script], input=json.dumps(trios), capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    saida = json.loads(res.stdout)
    assert saida[0] == [53.6, 24.7, 21.7]
    for t, s in zip(trios, saida):
        assert sum(round(10 * v) for v in s) == 1000
        assert all(abs(v - 100 * p) < 0.1 + 1e-6 for v, p in zip(s, t))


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


def test_donos_das_competicoes_iguais_em_python_e_js(cfg_vagas):
    """Inclui finalistas conhecidos de copa ainda não decidida."""
    rnd = random.Random(11)
    casos = []
    for _ in range(200):
        cfg = json.loads(json.dumps(cfg_vagas))
        for r in cfg["rotas"]:
            r["ativa"] = rnd.random() < 0.7
            if r["id"] == "cdb_vice" and rnd.random() < 0.3:
                r["fase"] = "preliminar"
        comps = {}
        for chave in ("libertadores", "copa_do_brasil", "sulamericana"):
            st = rnd.choice(["definido", "indefinido", "final", None])
            if st is None:
                continue
            c = {"status": st}
            if st == "definido":
                c.update(campeao=rnd.choice([1, 2, "EXT", "BR:Clube B"]), vice=rnd.choice([3, 4, "EXT"]))
            if rnd.random() < 0.6:
                c["finalistas"] = rnd.sample([1, 2, 3, "BR:Clube B", "EXT"], rnd.choice([1, 2, 2, 2]))
            comps[chave] = c
        casos.append({"cfg": cfg, "comps": comps})
    js = rodar_js({"partidas": [], "times": [], "tabelas": [], "vagas": [], "donos": casos})
    for caso, res_js in zip(casos, js["donos"]):
        assert donos_das_competicoes(caso["cfg"], caso["comps"]) == res_js


def test_regras_da_temporada_iguais_em_python_e_js():
    from vagas import regras_da_temporada
    cfg = json.loads((ROOT / "config" / "vagas.json").read_text(encoding="utf-8"))
    cfg["por_temporada"]["2030"] = {"libertadores": {"max_clubes": 9, "_x": 1}, "rotas": {"sula_campeao": {"ativa": True}}}
    anos = [2022, 2025, 2026, 2027, 2030, None]
    script = core_js_source() + """
const e = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(e.anos.map(a => Core.regrasDaTemporada(e.cfg, a))));
"""
    res = subprocess.run([NODE, "-e", script], input=json.dumps({"cfg": cfg, "anos": anos}), capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert res.returncode == 0, res.stderr
    for ano, js in zip(anos, json.loads(res.stdout)):
        assert regras_da_temporada(cfg, ano) == js, ano


def test_vagas_com_rotas_acumuladas_iguais_em_python_e_js():
    cfg = json.loads((ROOT / "config" / "vagas.json").read_text(encoding="utf-8"))
    cfg["libertadores"]["acumula_rotas"] = True
    ordem = list(range(1, 21))
    rnd = random.Random(3)
    casos = []
    for _ in range(80):
        donos = {r["id"]: rnd.choice([None, "EXT", "BR:Clube", *rnd.sample(ordem, 3)]) for r in cfg["rotas"] if r["ativa"]}
        rnd.shuffle(ordem)
        casos.append({"ordem": list(ordem), "cfg": cfg, "donos": donos})
    js = rodar_js({"partidas": [], "times": [], "tabelas": [], "vagas": casos})
    for caso, res_js in zip(casos, js["vagas"]):
        py = json.loads(json.dumps(calcular_vagas(caso["ordem"], caso["cfg"], caso["donos"])))
        assert py == res_js

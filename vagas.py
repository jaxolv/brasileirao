"""Motor de vagas: transforma a ordem da tabela em zonas (Libertadores fase de
grupos, Libertadores preliminar, Sul-Americana e rebaixamento).

As regras ficam em `config/vagas.json`; quem é dono de cada rota externa
(campeão da Copa do Brasil etc.) vem de `data/competicoes_externas.json`.
O site tem uma versão equivalente em JavaScript (bloco `core-lib`), testada
contra esta por `tests/test_paridade_js.py`.

Representação do dono de uma rota (`donos[rota_id]`):
- id do clube (int)       → clube da Série A
- None                    → rota ainda indefinida (final não disputada)
- "BR:<nome>"             → clube brasileiro fora da Série A (ocupa a vaga)
- "EXT"                   → clube estrangeiro (a rota não gera vaga ao Brasil)
"""
from __future__ import annotations

ZONA_LIB_GRUPOS = "lib_grupos"
ZONA_LIB_PRELIMINAR = "lib_preliminar"
ZONA_SULA = "sula"
ZONA_REBAIXAMENTO = "rebaixamento"


def donos_das_competicoes(cfg: dict, competicoes: dict | None) -> dict:
    """Lê o dono de cada rota ativa a partir do estado das copas."""
    donos = {}
    competicoes = competicoes or {}
    for rota in cfg["rotas"]:
        if not rota.get("ativa"):
            continue
        comp = competicoes.get(rota["competicao"]) or {}
        if comp.get("status") != "definido":
            donos[rota["id"]] = None
            continue
        donos[rota["id"]] = comp.get("vice" if rota["posicao"] == "vice" else "campeao")
    return donos


def _dono_valido(dono, posicao: dict, rebaixados: set, cfg: dict) -> bool:
    if isinstance(dono, str):
        return dono.startswith("BR:")
    if dono not in posicao:
        return False
    return not (cfg.get("rebaixado_perde_vaga", True) and dono in rebaixados)


def _fase_da_rota(rota: dict, donos: dict, posicao: dict, cfg: dict) -> str:
    """O vice pode herdar a fase de grupos se o campeão já estiver no G4
    pela tabela (pendência do regulamento; desligado por padrão)."""
    herda = rota.get("herda_grupos_de")
    if herda and rota.get("herda_ativo"):
        dono_campeao = donos.get(herda)
        pos = posicao.get(dono_campeao) if not isinstance(dono_campeao, str) else None
        if pos is not None and pos <= cfg["libertadores"]["grupos_tabela"]:
            return "grupos"
    return rota["fase"]


def _calcular(ordem: list, cfg: dict, donos: dict, indefinidas_na_tabela: bool) -> dict:
    lib = cfg["libertadores"]
    reb_ini, reb_fim = cfg["rebaixamento"]["inicio"], cfg["rebaixamento"]["fim"]
    posicao = {tid: i + 1 for i, tid in enumerate(ordem)}
    rebaixados = {tid for tid, p in posicao.items() if reb_ini <= p <= reb_fim}
    base_lib = lib["grupos_tabela"] + lib["preliminar_tabela"]

    rotas_ativas = [r for r in cfg["rotas"] if r.get("ativa")]
    # rotas cujo dono é estrangeiro não geram vaga para o Brasil
    rotas_br = [r for r in rotas_ativas if donos.get(r["id"]) != "EXT"]
    total = base_lib + len(rotas_br)
    grupos_total = lib["grupos_tabela"]

    donos_validos: dict = {}       # dono -> lista de rotas
    indef_grupos = indef_total = 0
    for rota in rotas_br:
        fase = _fase_da_rota(rota, donos, posicao, cfg)
        if fase == "grupos":
            grupos_total += 1
        dono = donos.get(rota["id"])
        if dono is None:
            if not indefinidas_na_tabela:
                indef_total += 1
                indef_grupos += fase == "grupos"
            continue
        if _dono_valido(dono, posicao, rebaixados, cfg):
            donos_validos.setdefault(dono, []).append((rota, fase))

    vagas_tabela = total - len(donos_validos) - indef_total
    pela_tabela = [t for t in ordem if t not in donos_validos and t not in rebaixados][:max(vagas_tabela, 0)]
    classificados = set(pela_tabela) | set(donos_validos)

    # Fase de grupos: primeiro donos de rota de grupos, depois ordem da tabela
    com_grupos = [d for d, rs in donos_validos.items() if any(f == "grupos" for _, f in rs)]
    restantes = sorted(
        (t for t in classificados if t not in com_grupos),
        key=lambda t: posicao.get(t, 999),
    )
    prioridade = com_grupos + restantes
    vagas_grupos = grupos_total - indef_grupos
    zonas: dict = {}
    fora_da_tabela = []
    for i, tid in enumerate(prioridade):
        zona = ZONA_LIB_GRUPOS if i < vagas_grupos else ZONA_LIB_PRELIMINAR
        if isinstance(tid, str):
            # clube brasileiro de fora da Série A: ocupa a vaga, mas não aparece na tabela
            fora_da_tabela.append({"clube": tid[3:], "zona": zona})
            continue
        rotas = donos_validos.get(tid, [])
        pos = posicao.get(tid)
        tem_grupos = any(f == "grupos" for _, f in rotas)
        if not rotas:
            origem = "tabela" if pos is not None and pos <= base_lib else "herdada"
        elif pos is not None and (pos <= lib["grupos_tabela"] or (pos <= base_lib and not tem_grupos)):
            origem = "tabela"
        else:
            rotas_ord = sorted(rotas, key=lambda rf: rf[1] != "grupos")
            origem = rotas_ord[0][0]["id"]
        zonas[tid] = {"zona": zona, "origem": origem, "rotas": [r["id"] for r, _ in rotas]}

    n_sula = cfg["sulamericana"]["vagas_tabela"]
    sula = [t for t in ordem if t not in classificados and t not in rebaixados][:n_sula]
    for tid in sula:
        zonas[tid] = {"zona": ZONA_SULA, "origem": "tabela", "rotas": []}
    for tid in rebaixados:
        rotas = [r["id"] for r in rotas_br if donos.get(r["id"]) == tid]
        zonas[tid] = {"zona": ZONA_REBAIXAMENTO, "origem": "tabela", "rotas": rotas}

    ultima = lambda lst: max((posicao[t] for t in lst if t in posicao), default=None)
    return {
        "zonas": zonas,
        "lib_total": total,
        "g_tabela": sum(1 for z in zonas.values()
                        if z["zona"] in (ZONA_LIB_GRUPOS, ZONA_LIB_PRELIMINAR)
                        and z["origem"] in ("tabela", "herdada")),
        "via_copas": sum(1 for z in zonas.values()
                         if z["zona"] in (ZONA_LIB_GRUPOS, ZONA_LIB_PRELIMINAR)
                         and z["origem"] not in ("tabela", "herdada")),
        "fora_da_tabela": fora_da_tabela,
        "rotas_ativas": [r["id"] for r in rotas_br],
        "rotas_indefinidas": [r["id"] for r in rotas_br if donos.get(r["id"]) is None],
        "cortes": {
            "lib": ultima(classificados),
            "lib_tabela": ultima(pela_tabela),
            "sula": ultima(sula),
            "rebaixamento": reb_ini,
        },
    }


def calcular_vagas(ordem: list, cfg: dict, donos: dict) -> dict:
    """Calcula as zonas. Rotas indefinidas são tratadas como vaga reservada
    para um clube de fora da tabela (cenário conservador); clubes cuja zona
    mudaria se o dono já fosse classificado ganham `pode_mudar`."""
    resultado = _calcular(ordem, cfg, donos, indefinidas_na_tabela=False)
    if resultado["rotas_indefinidas"]:
        alternativo = _calcular(ordem, cfg, donos, indefinidas_na_tabela=True)
        todos = set(resultado["zonas"]) | set(alternativo["zonas"])
        for tid in todos:
            a = resultado["zonas"].get(tid, {}).get("zona")
            b = alternativo["zonas"].get(tid, {}).get("zona")
            if a != b:
                resultado["zonas"].setdefault(tid, {"zona": None, "origem": None, "rotas": []})
                resultado["zonas"][tid]["pode_mudar"] = True
    for z in resultado["zonas"].values():
        z.setdefault("pode_mudar", False)
    return resultado

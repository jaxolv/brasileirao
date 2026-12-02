"""Fábricas de dados fictícios para os testes."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from utils import load_config  # noqa: E402


def jogo(pid, rodada, mandante, visitante, gm, gv, cartoes=(0, 0, 0, 0), dia=None):
    """Partida encerrada; `cartoes` = (amarelos_m, vermelhos_m, amarelos_v, vermelhos_v)."""
    am_m, vm_m, am_v, vm_v = cartoes
    dia = dia or f"2027-01-{rodada:02d}" if rodada < 29 else "2027-02-01"
    return {
        "id": pid, "rodada": rodada, "status": "encerrado",
        "data_utc": f"{dia}T20:00:00Z", "dia": dia,
        "mandante_id": mandante, "visitante_id": visitante,
        "gols_mandante": gm, "gols_visitante": gv,
        "estatisticas": {
            "mandante": {"amarelos": am_m, "vermelhos": vm_m},
            "visitante": {"amarelos": am_v, "vermelhos": vm_v},
        },
        "eventos": [],
    }


def times_ficticios(n):
    return [{"id": i, "nome": f"Clube {chr(64 + i)}"} for i in range(1, n + 1)]


@pytest.fixture
def cfg_vagas():
    return load_config("vagas.json")

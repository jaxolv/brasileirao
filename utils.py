"""Utilitários compartilhados: caminhos, leitura/escrita de JSON, datas e log.

Centralizar aqui evita que cada módulo reinvente a conversão de fuso ou o
formato de gravação dos arquivos (e garante que todos usem UTF-8).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
# data/                     ← DATA_ROOT: arquivos compartilhados entre os anos
#   temporadas.json         índice dos anos disponíveis (o seletor de ano do site lê daqui)
#   escudos.json            brasões em base64 de todos os clubes de todos os anos
#   historico/<ano>.json    temporadas anteriores, um arquivo leve por ano
#   <ano>/                  ← DATA_DIR: tudo o que é de uma temporada (tabela, previsões…)
DATA_ROOT = ROOT / "data"
DATA_DIR = DATA_ROOT
CONFIG_DIR = ROOT / "config"
CACHE_DIR = ROOT / "cache"

TZ_BR = ZoneInfo("America/Sao_Paulo")

# Status normalizados usados em todo o projeto (contrato do partidas.json)
STATUS_AGENDADO = "agendado"
STATUS_AO_VIVO = "ao_vivo"
STATUS_ENCERRADO = "encerrado"
STATUS_ADIADO = "adiado"

TOTAL_RODADAS = 38

log = logging.getLogger("brasileirao")


def setup_logging(verbose: bool = False) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )


def set_data_dir(path: Path) -> None:
    """Aponta os arquivos de UMA temporada para outra pasta (usado pelos testes)."""
    global DATA_DIR
    DATA_DIR = Path(path)


def set_data_root(path: Path) -> None:
    """Muda a raiz de dados (data/). Os testes usam uma pasta temporária."""
    global DATA_ROOT, DATA_DIR
    DATA_ROOT = Path(path)
    DATA_DIR = DATA_ROOT


def usar_temporada(ano: int) -> Path:
    """Os arquivos da temporada passam a ser lidos e gravados em data/<ano>/."""
    global DATA_DIR
    DATA_DIR = DATA_ROOT / str(ano)
    return DATA_DIR


def root_path(name: str) -> Path:
    """Arquivo compartilhado entre as temporadas (data/<name>)."""
    return DATA_ROOT / name


def read_json(path: Path, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: Path, data: Any, compact: bool = False) -> None:
    """Grava de forma atômica (arquivo temporário + rename).

    Se o processo cair no meio da gravação, o arquivo anterior continua
    íntegro — importante porque o site lê esses arquivos a qualquer momento.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    kwargs = {"ensure_ascii": False}
    if compact:
        kwargs["separators"] = (",", ":")
    else:
        kwargs["indent"] = 1
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, **kwargs)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def data_path(name: str) -> Path:
    return DATA_DIR / name


def config_path(name: str) -> Path:
    return CONFIG_DIR / name


def load_config(name: str) -> dict:
    cfg = read_json(config_path(name))
    if cfg is None:
        raise FileNotFoundError(f"Arquivo de configuração ausente: config/{name}")
    return cfg


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def to_utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fmt_br(dt: datetime | str | None) -> str | None:
    """dd/mm/aaaa HH:mm no horário de Brasília."""
    if isinstance(dt, str):
        dt = parse_iso(dt)
    if dt is None:
        return None
    return dt.astimezone(TZ_BR).strftime("%d/%m/%Y %H:%M")


def local_day(dt: datetime | str | None) -> str | None:
    """aaaa-mm-dd no horário de Brasília (usado no histórico 'por data')."""
    if isinstance(dt, str):
        dt = parse_iso(dt)
    if dt is None:
        return None
    return dt.astimezone(TZ_BR).strftime("%Y-%m-%d")


def normalizar_nome(texto: str) -> str:
    """'Grêmio FBPA' → 'gremiofbpa' (para casar nomes de clubes entre fontes)."""
    import unicodedata
    sem_acento = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii")
    return "".join(c for c in sem_acento.lower() if c.isalnum())


def stable_hash(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]

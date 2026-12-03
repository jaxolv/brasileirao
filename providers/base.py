"""Interface comum dos provedores de dados e o esquema normalizado.

Cada provedor (API-Football, football-data.org, demo) devolve os dados neste
formato, em português, e o resto do projeto nunca sabe de onde vieram. Para
trocar de provedor basta implementar a classe `Provider`.

Esquema normalizado de uma partida (contrato de data/partidas.json):
{
  "id", "rodada", "data_utc" (ISO), "data" (dd/mm/aaaa HH:mm, Brasília), "dia" (aaaa-mm-dd),
  "status" (agendado|ao_vivo|encerrado|adiado), "mandante_id", "visitante_id",
  "gols_mandante", "gols_visitante", "estadio", "arbitro",
  "estatisticas": {"mandante": {posse, chutes, chutes_no_gol, escanteios, faltas, amarelos, vermelhos},
                   "visitante": {...}} | null,
  "eventos": [{"tipo": "gol"|"amarelo"|"vermelho", "time_id", "jogador", "jogador_id",
               "minuto", "detalhe", "assistencia", "assistencia_id"}],
  "detalhado": bool   # se estatísticas/eventos já foram buscados
}
"""
from __future__ import annotations

import json
import re
import time
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import requests

from utils import CACHE_DIR, fmt_br, local_day, log, now_utc, parse_iso, to_utc_iso

CAMPOS_ESTATISTICA = ("posse", "chutes", "chutes_no_gol", "escanteios", "faltas", "amarelos", "vermelhos")


class ErroProvedor(Exception):
    """Falha de comunicação com a API (já depois das tentativas)."""


class LimiteDiarioAtingido(ErroProvedor):
    """A cota diária acabou: o script para de buscar e mantém os dados atuais."""


# ---------------------------------------------------------------- cache

class Cache:
    """Cache em disco por chave, com validade (TTL) em segundos.

    Guardar a resposta bruta permite rodar o script várias vezes por dia sem
    gastar requisições à toa (idempotência)."""

    def __init__(self, provedor: str, desligado: bool = False, base: Path | None = None):
        self.dir = (base or CACHE_DIR) / provedor
        self.desligado = desligado

    def _arquivo(self, chave: str) -> Path:
        nome = re.sub(r"[^A-Za-z0-9_.=-]+", "_", chave)[:180]
        return self.dir / f"{nome}.json"

    def ler(self, chave: str, ttl: float | None) -> Any | None:
        """ttl=None → vale para sempre (ex.: temporadas encerradas)."""
        if self.desligado:
            return None
        arq = self._arquivo(chave)
        if not arq.exists():
            return None
        try:
            with arq.open(encoding="utf-8") as fh:
                bloco = json.load(fh)
        except (OSError, json.JSONDecodeError):
            return None
        if ttl is not None and time.time() - bloco.get("salvo_em", 0) > ttl:
            return None
        return bloco.get("dados")

    def gravar(self, chave: str, dados: Any) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        with self._arquivo(chave).open("w", encoding="utf-8") as fh:
            json.dump({"salvo_em": time.time(), "dados": dados}, fh, ensure_ascii=False)


# ---------------------------------------------------------------- HTTP

class HttpClient:
    """GET com contador, intervalo mínimo entre chamadas, retry com backoff
    exponencial e tratamento de HTTP 429 (limite de requisições)."""

    def __init__(self, base_url: str, headers: dict, intervalo_min: float = 0.0,
                 tentativas: int = 5, limite_execucao: int | None = None):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update(headers)
        self.intervalo_min = intervalo_min
        self.tentativas = tentativas
        self.limite_execucao = limite_execucao
        self.contador = 0
        self.por_endpoint: dict[str, int] = {}
        self._ultima = 0.0

    def get(self, caminho: str, params: dict | None = None) -> Any:
        if self.limite_execucao is not None and self.contador >= self.limite_execucao:
            raise LimiteDiarioAtingido(
                f"Orçamento desta execução esgotado ({self.limite_execucao} chamadas). "
                "Ajuste em config/provedor.json se tiver cota sobrando.")
        url = f"{self.base_url}/{caminho.lstrip('/')}"
        espera = 1.0
        for tentativa in range(1, self.tentativas + 1):
            atraso = self.intervalo_min - (time.time() - self._ultima)
            if atraso > 0:
                time.sleep(atraso)
            self._ultima = time.time()
            self.contador += 1
            self.por_endpoint[caminho] = self.por_endpoint.get(caminho, 0) + 1
            try:
                resp = self.session.get(url, params=params, timeout=30)
            except requests.RequestException as exc:
                log.warning("Falha de rede em %s (%s), tentativa %d", caminho, exc, tentativa)
                self._dormir(espera)
                espera *= 2
                continue
            if resp.status_code == 429:
                retry_after = float(resp.headers.get("Retry-After") or espera)
                log.warning("HTTP 429 em %s: aguardando %.0fs", caminho, retry_after)
                self._dormir(retry_after)
                espera *= 2
                continue
            if resp.status_code >= 500:
                log.warning("HTTP %d em %s, tentativa %d", resp.status_code, caminho, tentativa)
                self._dormir(espera)
                espera *= 2
                continue
            if resp.status_code in (401, 403):
                raise ErroProvedor(f"Acesso negado ({resp.status_code}) em {caminho}: confira a chave da API e o plano.")
            if resp.status_code >= 400:
                raise ErroProvedor(f"HTTP {resp.status_code} em {caminho}: {resp.text[:200]}")
            return resp.json()
        raise ErroProvedor(f"Sem resposta de {caminho} depois de {self.tentativas} tentativas")

    @staticmethod
    def _dormir(segundos: float) -> None:
        time.sleep(min(segundos, 120))


# ---------------------------------------------------------------- normalização

def nova_partida(pid, rodada, data_utc: str | None, status: str, mandante_id, visitante_id,
                 gols_m=None, gols_v=None, estadio=None, arbitro=None) -> dict:
    return {
        "id": pid,
        "rodada": rodada,
        "data_utc": data_utc,
        "data": fmt_br(data_utc),
        "dia": local_day(data_utc),
        "status": status,
        "mandante_id": mandante_id,
        "visitante_id": visitante_id,
        "gols_mandante": gols_m,
        "gols_visitante": gols_v,
        "estadio": estadio,
        "arbitro": arbitro,
        "estatisticas": None,
        "eventos": [],
        "detalhado": False,
    }


def estatistica_vazia() -> dict:
    return {campo: None for campo in CAMPOS_ESTATISTICA}


def resultado_letra(gp: int, gc: int) -> str:
    return "V" if gp > gc else "E" if gp == gc else "D"


def rodada_do_texto(texto: str | None) -> int | None:
    """'Regular Season - 12' → 12."""
    if not texto:
        return None
    m = re.search(r"(\d+)\s*$", texto)
    return int(m.group(1)) if m else None


def iso_utc(valor: str | None) -> str | None:
    dt = parse_iso(valor)
    return to_utc_iso(dt) if dt else None


# ---------------------------------------------------------------- interface

class Provider(ABC):
    """Contrato que todo provedor implementa.

    Métodos opcionais devolvem None quando a fonte não tem o dado; o
    pipeline então calcula a partir das partidas ou mostra aviso na tela."""

    nome = "base"
    # o que esta fonte consegue entregar (o site degrada com aviso quando falso)
    capacidades = {
        "estatisticas": False, "eventos": False, "escalacoes": False, "cartoes": False,
        "forma_externa": False, "desfalques": False, "transferencias": False,
        "competicoes_externas": False, "historico": False, "confronto_direto": False,
    }

    def __init__(self, temporada: int, cache: Cache, config: dict | None = None):
        self.temporada = temporada
        self.cache = cache
        self.config = config or {}
        self.avisos: list[str] = []
        self.agora = now_utc()

    # ---- contagem de requisições (para o log e o meta.json)
    @property
    def requisicoes(self) -> int:
        http = getattr(self, "http", None)
        return http.contador if http else 0

    @property
    def requisicoes_por_endpoint(self) -> dict:
        http = getattr(self, "http", None)
        return dict(http.por_endpoint) if http else {}

    def avisar(self, texto: str) -> None:
        log.warning(texto)
        if texto not in self.avisos:
            self.avisos.append(texto)

    # ---- obrigatórios
    @abstractmethod
    def validar_temporada(self) -> dict:
        """Confere se a temporada está liberada no plano; devolve informações."""

    @abstractmethod
    def times(self) -> list[dict]:
        """[{id, nome, sigla, cidade, estadio, cores, escudo_url}]"""

    @abstractmethod
    def partidas(self, anteriores: list[dict], forcar: bool = False) -> tuple[list[dict], dict]:
        """Partidas normalizadas (com detalhes das encerradas) e dados por jogador
        {partida_id: [{jogador_id, nome, time_id, minutos, posicao, titular, gols, assistencias}]}.
        `anteriores` (data/partidas.json) evita rebuscar detalhes que já temos."""

    # ---- opcionais
    def times_liga(self, liga: str, ano: int) -> list[dict]:
        """Clubes de uma liga ("serie_a" ou "serie_b") numa temporada qualquer.
        Usado na pré-temporada para achar o id dos promovidos."""
        raise ErroProvedor(f"O provedor {self.nome} não lista clubes da {liga}: informe os ids em config/temporadas.json.")

    def artilheiros(self) -> list[dict] | None:
        return None

    def assistencias(self) -> list[dict] | None:
        return None

    def cartoes(self) -> dict | None:
        return None

    def lesionados(self) -> list[dict] | None:
        """[{time_id, jogador_id, nome, motivo, tipo, ate}]"""
        return None

    def vendidos(self, times: list[dict]) -> list[dict] | None:
        """[{time_id, jogador_id, nome, destino, data}]"""
        return None

    def forma_externa(self, times: list[dict]) -> dict | None:
        return None

    def competicoes_externas(self, ids_serie_a: set) -> dict | None:
        return None

    def historico(self, inicio: int, fim: int) -> dict:
        """{ano: {"times": {id: nome}, "partidas": [[rodada, data_utc, m, v, gm, gv], ...]}}"""
        return {}

    def classificacao_oficial(self) -> list[dict] | None:
        return None

    def confronto_direto(self, a, b) -> list[dict] | None:
        return None

    def baixar_escudo(self, time: dict) -> bytes | None:
        url = time.get("escudo_url")
        if not url:
            return None
        try:
            resp = requests.get(url, timeout=30)
            resp.raise_for_status()
            return resp.content
        except requests.RequestException as exc:
            self.avisar(f"Não foi possível baixar o brasão de {time.get('nome')}: {exc}")
            return None


def precisa_detalhes(p: dict, anterior: dict | None) -> bool:
    """Busca detalhes de partidas encerradas que ainda não temos completos,
    das que mudaram de placar/status e das que estão ao vivo."""
    if p["status"] == "ao_vivo":
        return True
    if p["status"] != "encerrado":
        return False
    if not anterior or not anterior.get("detalhado"):
        return True
    return (anterior.get("status") != "encerrado"
            or anterior.get("gols_mandante") != p["gols_mandante"]
            or anterior.get("gols_visitante") != p["gols_visitante"])


def ha_jogo_proximo(partidas: list[dict], agora: datetime, horas: float = 4) -> bool:
    """True se há jogo ao vivo ou começando/terminando por perto (ajusta o TTL)."""
    for p in partidas:
        if p.get("status") == "ao_vivo":
            return True
        dt = parse_iso(p.get("data_utc"))
        if dt and abs((dt - agora).total_seconds()) < horas * 3600:
            return True
    return False


def herdar_detalhes(p: dict, anterior: dict | None) -> None:
    if anterior and anterior.get("detalhado"):
        p["estatisticas"] = anterior.get("estatisticas")
        p["eventos"] = anterior.get("eventos") or []
        p["detalhado"] = True


def daqui(dias: float, agora: datetime | None = None) -> datetime:
    return (agora or now_utc()) + timedelta(days=dias)

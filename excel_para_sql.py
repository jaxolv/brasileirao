"""Converte a planilha do Flashscore (.xlsx) em arquivos .sql para o Supabase (PostgreSQL).

Uso:
    python excel_para_sql.py data/2026/flashscore/brasileirao_serie_a_2026.xlsx
    python excel_para_sql.py planilha.xlsx --temporada 2026 --saida supabase/sql/2026

Gera, na pasta de saída, arquivos numerados para rodar NA ORDEM no SQL Editor do Supabase:
    00_esquema.sql        tabelas, índices, views e permissões (pode rodar quantas vezes quiser)
    01_cadastro.sql       temporada, times e jogadores
    02_... em diante      partidas, escalações, eventos, estatísticas e qualidade, em partes

Rodar de novo para a mesma temporada substitui os dados dela: o 01 apaga as partidas da
temporada (e, em cascata, escalações, eventos e estatísticas) antes de inserir de novo.

Abas esperadas: Jogos, Estatísticas, Eventos, Escalações, Jogadores e Qualidade (opcional).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

try:
    import openpyxl
except ImportError:  # pragma: no cover
    sys.exit("Falta a biblioteca openpyxl. Instale com: pip install openpyxl")

RAIZ = Path(__file__).resolve().parent
FUSO = "-03:00"  # horários do Flashscore BR estão em Brasília (sem horário de verão desde 2019)
TAMANHO_MAX_ARQUIVO = 1_500_000  # bytes; o SQL Editor do Supabase fica lento com arquivos muito grandes
LINHAS_POR_INSERT = 500

# Nomes do Flashscore que diferem do cadastro antigo (data/<ano>/times.json, do football-data)
APELIDOS_TIMES = {
    "Athletico-PR": "Athletico",
    "Red Bull Bragantino": "Bragantino",
    "Vasco": "Vasco da Gama",
}


# --------------------------------------------------------------------------- utilidades
def sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def nome_coluna(rotulo: str) -> str:
    """'Duelos aéreos ganhos - %' -> 'duelos_aereos_ganhos_pct' (identificador SQL seguro)."""
    s = sem_acento(rotulo).lower().replace("%", "pct")
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    if s[:1].isdigit():
        s = "m_" + s
    return s[:63]


def sql(valor) -> str:
    """Literal SQL de um valor Python."""
    if valor is None:
        return "null"
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float):
        return repr(round(valor, 6))
    if isinstance(valor, tuple):  # tupla = array de texto do Postgres
        return "array[" + ", ".join(sql(v) for v in valor) + "]::text[]"
    if isinstance(valor, (dict, list)):
        return sql(json.dumps(valor, ensure_ascii=False)) + "::jsonb"
    return "'" + str(valor).replace("'", "''") + "'"


def texto(v):
    if v is None:
        return None
    v = str(v).strip()
    return v or None


def inteiro(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return int(v)
    m = re.match(r"\s*(-?\d+)", str(v))
    return int(m.group(1)) if m else None


def numero(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    try:
        return float(str(v).replace("%", "").replace(",", ".").strip())
    except ValueError:
        return None


def booleano(v):
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("true", "verdadeiro", "1", "sim")


def minuto(v):
    """"45+2'" -> (45, 2); "57'" -> (57, 0); vazio -> (None, None)."""
    if v is None or str(v).strip() == "":
        return None, None
    m = re.match(r"\s*(\d+)(?:\s*\+\s*(\d+))?", str(v))
    if not m:
        return None, None
    return int(m.group(1)), int(m.group(2) or 0)


def data_hora(data: str, hora: str | None) -> str:
    d = datetime.strptime(str(data).strip(), "%d/%m/%Y")
    h = (hora or "00:00").strip() or "00:00"
    return f"{d:%Y-%m-%d} {h}:00{FUSO}"


# --------------------------------------------------------------------------- leitura
def ler_planilha(caminho: Path) -> dict[str, list[dict]]:
    wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
    abas = {}
    for ws in wb.worksheets:
        linhas = ws.iter_rows(values_only=True)
        cab = next(linhas, None)
        if not cab:
            continue
        cab = [str(c).strip() if c is not None else "" for c in cab]
        registros = [dict(zip(cab, r)) for r in linhas if any(v not in (None, "") for v in r)]
        abas[sem_acento(ws.title).lower().strip()] = {"cabecalho": cab, "linhas": registros}
    wb.close()
    faltando = [a for a in ("jogos", "estatisticas", "eventos", "escalacoes", "jogadores") if a not in abas]
    if faltando:
        sys.exit(f"Abas não encontradas na planilha: {', '.join(faltando)}")
    return abas


# --------------------------------------------------------------------------- times
RE_LINK = re.compile(r"/futebol/([a-z0-9-]+)-([A-Za-z0-9]{8})/([a-z0-9-]+)-([A-Za-z0-9]{8})/")


def montar_times(jogos: list[dict]) -> dict[str, dict]:
    """Descobre o ID do Flashscore de cada time pelo link dos jogos.

    O link traz os dois times (em ordem alfabética, não de mando). O ID de um time é o único
    que aparece em todos os jogos dele.
    """
    candidatos: dict[str, set] = {}
    for j in jogos:
        m = RE_LINK.search(j.get("link") or "")
        if not m:
            continue
        par = {(m.group(1), m.group(2)), (m.group(3), m.group(4))}
        for lado in ("mandante", "visitante"):
            nome = j[lado]
            candidatos[nome] = candidatos.get(nome, par) & par

    cadastro_antigo = {}
    for arq in sorted(RAIZ.glob("data/*/times.json")):
        try:
            for t in json.loads(arq.read_text(encoding="utf-8")):
                cadastro_antigo[t["nome"]] = t
        except (OSError, ValueError, KeyError, TypeError):
            pass

    times = {}
    nomes = sorted({j["mandante"] for j in jogos} | {j["visitante"] for j in jogos})
    for nome in nomes:
        cand = candidatos.get(nome, set())
        if len(cand) != 1:
            alvo = nome_coluna(nome).replace("_", "-")
            cand = {c for c in cand if c[0] == alvo} or cand
        if len(cand) != 1:
            sys.exit(f"Não consegui identificar o ID do time '{nome}' pelos links (candidatos: {cand}).")
        slug, tid = next(iter(cand))
        antigo = cadastro_antigo.get(APELIDOS_TIMES.get(nome, nome), {})
        alternativos = sorted({n for n in (APELIDOS_TIMES.get(nome), antigo.get("nome")) if n and n != nome})
        times[nome] = {
            "id": tid,
            "nome": nome,
            "slug": slug,
            "sigla": antigo.get("sigla"),
            "nomes_alternativos": alternativos,
            "football_data_id": antigo.get("id") if isinstance(antigo.get("id"), int) else None,
        }
    return times


# --------------------------------------------------------------------------- escrita SQL
class Saida:
    """Junta os comandos e divide em arquivos de até TAMANHO_MAX_ARQUIVO bytes."""

    def __init__(self, pasta: Path):
        self.pasta = pasta
        self.arquivos: list[Path] = []
        self.num = 1
        self.buf: list[str] = []
        self.tam = 0
        self.rotulo = ""

    def secao(self, rotulo: str):
        self.fechar()
        self.rotulo = rotulo

    def add(self, comando: str):
        tam = len(comando.encode("utf-8"))
        if self.buf and self.tam + tam > TAMANHO_MAX_ARQUIVO:
            self.fechar()
        self.buf.append(comando)
        self.tam += tam

    def fechar(self):
        if not self.buf:
            return
        caminho = self.pasta / f"{self.num:02d}_{self.rotulo}.sql"
        corpo = "-- Gerado por excel_para_sql.py. Rode os arquivos na ordem numérica.\nbegin;\n\n" + "\n".join(self.buf) + "\ncommit;\n"
        caminho.write_text(corpo, encoding="utf-8")
        self.arquivos.append(caminho)
        self.num += 1
        self.buf, self.tam = [], 0


def inserts(saida: Saida, tabela: str, colunas: list[str], linhas: list[list], conflito: str | None = None):
    if not linhas:
        return
    cols = ", ".join(colunas)
    sufixo = ""
    if conflito:
        chave = {c.strip() for c in conflito.split(",")}
        atualizar = [c for c in colunas if c not in chave]
        sufixo = f"\non conflict ({conflito}) do " + (
            "update set " + ", ".join(f"{c} = excluded.{c}" for c in atualizar) if atualizar else "nothing")
    for i in range(0, len(linhas), LINHAS_POR_INSERT):
        bloco = linhas[i:i + LINHAS_POR_INSERT]
        valores = ",\n".join("(" + ", ".join(sql(v) for v in l) + ")" for l in bloco)
        saida.add(f"insert into {tabela} ({cols}) values\n{valores}{sufixo};\n")


# --------------------------------------------------------------------------- esquema
def esquema(metricas: list[tuple[str, str]]) -> str:
    colunas_metricas = "\n".join(f"    add column if not exists {c} numeric," for c, _ in metricas).rstrip(",")
    comentarios = "\n".join(
        f"comment on column estatisticas_jogador.{c} is {sql(r)};" for c, r in metricas)
    tabelas = [
        "temporadas", "times", "jogadores", "partidas", "escalacoes", "eventos",
        "estatisticas_partida", "estatisticas_jogador", "qualidade_importacao",
    ]
    rls = "\n".join(
        f"alter table {t} enable row level security;\n"
        f"drop policy if exists leitura_publica on {t};\n"
        f"create policy leitura_publica on {t} for select to anon, authenticated using (true);\n"
        f"grant select on {t} to anon, authenticated;"
        for t in tabelas)
    return f"""-- Esquema do Painel do Brasileirão (dados do Flashscore). Gerado por excel_para_sql.py.
-- Pode ser rodado mais de uma vez: só cria o que ainda não existe.

create table if not exists temporadas (
    ano            smallint primary key,
    fonte          text not null default 'flashscore',
    importado_em   timestamptz not null default now()
);

create table if not exists times (
    id                  text primary key,          -- ID do Flashscore (ex.: 8bSbHipn)
    nome                text not null unique,
    slug                text,
    sigla               text,
    nomes_alternativos  text[] not null default '{{}}',
    football_data_id    integer                    -- ID antigo do painel (football-data.org)
);

create table if not exists jogadores (
    id              text primary key,              -- ID do Flashscore
    nome            text not null,
    nacionalidade   text,
    posicao         text,                          -- posição mais frequente
    time_atual_id   text references times(id)      -- time do jogo mais recente
);

create table if not exists partidas (
    id                  text primary key,          -- ID do Flashscore (ex.: 42fbSmRj)
    temporada           smallint not null references temporadas(ano),
    ordem               integer,
    rodada              smallint not null,
    data_hora           timestamptz not null,
    status              text,
    mandante_id         text not null references times(id),
    visitante_id        text not null references times(id),
    gols_mandante       smallint,
    gols_visitante      smallint,
    placar_lista        text,                      -- placar mostrado na lista do site
    placar_divergente   boolean generated always as
                        (placar_lista is distinct from (gols_mandante || '-' || gols_visitante)) stored,
    formacao_mandante   text,
    formacao_visitante  text,
    tecnico_mandante    text,
    tecnico_visitante   text,
    link                text,
    extraido_em         timestamptz
);
create index if not exists partidas_temporada_rodada on partidas (temporada, rodada);
create index if not exists partidas_mandante on partidas (mandante_id);
create index if not exists partidas_visitante on partidas (visitante_id);

create table if not exists escalacoes (
    partida_id          text not null references partidas(id) on delete cascade,
    ordem               integer not null,
    lado                text not null check (lado in ('mandante', 'visitante')),
    time_id             text not null references times(id),
    jogador_id          text references jogadores(id),   -- vazio para técnicos e alguns desfalques
    jogador_nome        text not null,
    numero              smallint,
    situacao            text,                      -- titular, reserva, indisponível, técnico
    goleiro             boolean,
    capitao             boolean,
    entrou_min          smallint,
    entrou_acrescimo    smallint,
    saiu_min            smallint,
    saiu_acrescimo      smallint,
    jogou               boolean,
    motivo_ausencia     text,
    gols                smallint,
    gols_contra         smallint,
    cartao_amarelo      smallint,
    cartao_vermelho     smallint,
    primary key (partida_id, ordem)
);
create index if not exists escalacoes_jogador on escalacoes (jogador_id);

create table if not exists eventos (
    partida_id              text not null references partidas(id) on delete cascade,
    ordem                   integer not null,
    periodo                 text,
    minuto                  smallint,
    acrescimo               smallint,
    minuto_texto            text,
    tipo                    text not null,         -- gol, gol contra, cartão amarelo, substituição...
    lado                    text check (lado in ('mandante', 'visitante')),
    time_id                 text references times(id),
    jogador_id              text references jogadores(id),
    jogador_nome            text,
    jogador_secundario_id   text references jogadores(id),  -- assistência / quem saiu
    jogador_secundario_nome text,
    placar_parcial          text,
    observacoes             text,
    descricao               text,
    icone                   text,
    primary key (partida_id, ordem)
);
create index if not exists eventos_tipo on eventos (tipo);
create index if not exists eventos_jogador on eventos (jogador_id);

create table if not exists estatisticas_partida (
    partida_id          text not null references partidas(id) on delete cascade,
    periodo             text not null,             -- Jogo, 1º Tempo, 2º Tempo
    setor               text not null,
    estatistica         text not null,
    valor_mandante      numeric,
    valor_visitante     numeric,
    certos_mandante     integer,
    total_mandante      integer,
    certos_visitante    integer,
    total_visitante     integer,
    texto_mandante      text,
    texto_visitante     text,
    primary key (partida_id, periodo, setor, estatistica)
);

create table if not exists estatisticas_jogador (
    partida_id  text not null references partidas(id) on delete cascade,
    jogador_id  text not null references jogadores(id),
    lado        text not null check (lado in ('mandante', 'visitante')),
    time_id     text not null references times(id),
    posicao     text,
    primary key (partida_id, jogador_id)
);
create index if not exists estatisticas_jogador_jogador on estatisticas_jogador (jogador_id);
alter table estatisticas_jogador
{colunas_metricas};
{comentarios}

create table if not exists qualidade_importacao (
    temporada   smallint not null references temporadas(ano) on delete cascade,
    checagem    text not null,
    resultado   numeric,
    detalhe     text,
    primary key (temporada, checagem)
);

-- ------------------------------------------------------------------ views de apoio
-- Classificação simplificada: pontos, vitórias, saldo e gols pró
-- (sem confronto direto, cartões e sorteio do regulamento oficial).
create or replace view vw_classificacao with (security_invoker = true) as
with linhas as (
    select temporada, mandante_id as time_id, gols_mandante as gp, gols_visitante as gc
    from partidas where gols_mandante is not null
    union all
    select temporada, visitante_id, gols_visitante, gols_mandante
    from partidas where gols_mandante is not null
)
select l.temporada, t.id as time_id, t.nome,
       count(*)::int                                    as jogos,
       sum(case when gp > gc then 3 when gp = gc then 1 else 0 end)::int as pontos,
       sum((gp > gc)::int)::int as vitorias,
       sum((gp = gc)::int)::int as empates,
       sum((gp < gc)::int)::int as derrotas,
       sum(gp)::int as gols_pro, sum(gc)::int as gols_contra, sum(gp - gc)::int as saldo,
       rank() over (partition by l.temporada order by
            sum(case when gp > gc then 3 when gp = gc then 1 else 0 end) desc,
            sum((gp > gc)::int) desc, sum(gp - gc) desc, sum(gp) desc) as posicao
from linhas l join times t on t.id = l.time_id
group by l.temporada, t.id, t.nome;

create or replace view vw_artilharia with (security_invoker = true) as
-- Agrupa por jogador; o time mostrado é o do jogo mais recente (time_atual_id).
select p.temporada, e.jogador_id, j.nome, j.time_atual_id as time_id, t.nome as time_nome,
       count(*)::int as gols,
       count(*) filter (where e.tipo = 'gol de pênalti')::int as gols_penalti
from eventos e
join partidas p on p.id = e.partida_id
join jogadores j on j.id = e.jogador_id
left join times t on t.id = j.time_atual_id
where e.tipo in ('gol', 'gol de pênalti')
group by p.temporada, e.jogador_id, j.nome, j.time_atual_id, t.nome;

create or replace view vw_assistencias with (security_invoker = true) as
select p.temporada, e.jogador_secundario_id as jogador_id, j.nome, j.time_atual_id as time_id, t.nome as time_nome,
       count(*)::int as assistencias
from eventos e
join partidas p on p.id = e.partida_id
join jogadores j on j.id = e.jogador_secundario_id
left join times t on t.id = j.time_atual_id
where e.tipo = 'gol'
group by p.temporada, e.jogador_secundario_id, j.nome, j.time_atual_id, t.nome;

-- ------------------------------------------------------------------ permissões
-- Leitura pública (chave anon do site); gravação só com a chave service_role.
{rls}
grant select on vw_classificacao, vw_artilharia, vw_assistencias to anon, authenticated;
"""


# --------------------------------------------------------------------------- conversão
def converter(planilha: Path, pasta: Path, temporada: int | None):
    abas = ler_planilha(planilha)
    jogos = abas["jogos"]["linhas"]
    times = montar_times(jogos)
    id_time = {n: t["id"] for n, t in times.items()}

    def tid(nome):
        if nome not in id_time:
            sys.exit(f"Time '{nome}' aparece numa aba mas não na aba Jogos.")
        return id_time[nome]

    if temporada is None:
        anos = Counter(datetime.strptime(str(j["data"]).strip(), "%d/%m/%Y").year for j in jogos)
        temporada = anos.most_common(1)[0][0]

    # ---- partidas
    partidas, datas = [], {}
    for j in jogos:
        dh = data_hora(j["data"], j.get("hora"))
        datas[j["id"]] = dh
        partidas.append([
            j["id"], temporada, inteiro(j.get("ordem")), inteiro(j["rodada"]), dh, texto(j.get("status")),
            tid(j["mandante"]), tid(j["visitante"]), inteiro(j.get("placar_mandante")), inteiro(j.get("placar_visitante")),
            texto(j.get("placar_lista")), texto(j.get("formacao_mandante")), texto(j.get("formacao_visitante")),
            texto(j.get("tecnico_mandante")), texto(j.get("tecnico_visitante")), texto(j.get("link")),
            (str(j["extraido_em"]).replace("T", " ") + FUSO) if j.get("extraido_em") else None,
        ])
    ids_partidas = set(datas)

    def checar_partida(pid, aba):
        if pid not in ids_partidas:
            sys.exit(f"Aba {aba}: jogo '{pid}' não existe na aba Jogos.")
        return pid

    # ---- jogadores (de todas as abas)
    nomes_j, nac_j, pos_j, ultimo_time = {}, {}, defaultdict(Counter), {}

    def registrar(jid, nome, time_nome=None, pid=None, nac=None, pos=None):
        if not jid:
            return
        if nome and (jid not in nomes_j or len(str(nome)) > len(nomes_j[jid])):
            nomes_j[jid] = str(nome).strip()
        nomes_j.setdefault(jid, str(nome or jid).strip())
        if nac:
            nac_j[jid] = nac
        if pos:
            pos_j[jid][pos] += 1
        if time_nome and pid:
            if jid not in ultimo_time or datas[pid] > ultimo_time[jid][0]:
                ultimo_time[jid] = (datas[pid], tid(time_nome))

    for r in abas["escalacoes"]["linhas"]:
        registrar(texto(r.get("jogador_id")), r.get("jogador"), r.get("time"), r["id_jogo"], texto(r.get("nacionalidade")))
    for r in abas["jogadores"]["linhas"]:
        registrar(texto(r.get("jogador_id")), r.get("jogador"), r.get("time"), r["id_jogo"], pos=texto(r.get("posicao")))
    for r in abas["eventos"]["linhas"]:
        registrar(texto(r.get("jogador_id")), r.get("jogador"))
        registrar(texto(r.get("jogador_secundario_id")), r.get("jogador_secundario"))

    jogadores = [[jid, nomes_j[jid], nac_j.get(jid),
                  pos_j[jid].most_common(1)[0][0] if pos_j[jid] else None,
                  ultimo_time.get(jid, (None, None))[1]] for jid in sorted(nomes_j)]

    # ---- escalações
    escalacoes, seq = [], Counter()
    for r in abas["escalacoes"]["linhas"]:
        pid = checar_partida(r["id_jogo"], "Escalações")
        seq[pid] += 1
        em, ea = minuto(r.get("entrou_min"))
        sm, sa = minuto(r.get("saiu_min"))
        escalacoes.append([
            pid, seq[pid], r["lado"], tid(r["time"]), texto(r.get("jogador_id")), texto(r.get("jogador")),
            inteiro(r.get("numero")), texto(r.get("situacao")), booleano(r.get("goleiro")), booleano(r.get("capitao")),
            em, ea, sm, sa, booleano(r.get("jogou")), texto(r.get("motivo_ausencia")),
            inteiro(r.get("gols")), inteiro(r.get("gols_contra")), inteiro(r.get("cartao_amarelo")), inteiro(r.get("cartao_vermelho")),
        ])

    # ---- eventos
    eventos, seq = [], Counter()
    for r in abas["eventos"]["linhas"]:
        pid = checar_partida(r["id_jogo"], "Eventos")
        seq[pid] += 1
        base, acr = minuto(r.get("minuto"))
        eventos.append([
            pid, seq[pid], texto(r.get("periodo")),
            inteiro(r.get("minuto_num")) if r.get("minuto_num") is not None else base,
            inteiro(r.get("acrescimo")) if r.get("acrescimo") is not None else acr,
            texto(r.get("minuto")), texto(r.get("tipo")), texto(r.get("lado")),
            tid(r["time"]) if r.get("time") else None,
            texto(r.get("jogador_id")), texto(r.get("jogador")),
            texto(r.get("jogador_secundario_id")), texto(r.get("jogador_secundario")),
            texto(r.get("placar_parcial")), texto(r.get("observacoes")), texto(r.get("descricao_site")), texto(r.get("icone")),
        ])

    # ---- estatísticas da partida
    est_partida = []
    for r in abas["estatisticas"]["linhas"]:
        est_partida.append([
            checar_partida(r["id_jogo"], "Estatísticas"), texto(r["periodo"]), texto(r["setor"]), texto(r["estatistica"]),
            numero(r.get("valor_mandante")), numero(r.get("valor_visitante")),
            inteiro(r.get("certos_mandante")), inteiro(r.get("total_mandante")),
            inteiro(r.get("certos_visitante")), inteiro(r.get("total_visitante")),
            texto(r.get("texto_mandante")), texto(r.get("texto_visitante")),
        ])

    # ---- estatísticas por jogador (colunas dinâmicas: o que vier na planilha vira coluna)
    fixas = {"id_jogo", "lado", "time", "jogador", "jogador_id", "posicao"}
    rotulos = [c for c in abas["jogadores"]["cabecalho"] if c and c not in fixas]
    metricas, usados = [], set()
    for rot in rotulos:
        col = nome_coluna(rot)
        while col in usados or col in ("partida_id", "jogador_id", "lado", "time_id", "posicao"):
            col += "_2"
        usados.add(col)
        metricas.append((col, rot))
    est_jogador = []
    for r in abas["jogadores"]["linhas"]:
        est_jogador.append(
            [checar_partida(r["id_jogo"], "Jogadores"), texto(r["jogador_id"]), r["lado"], tid(r["time"]), texto(r.get("posicao"))]
            + [numero(r.get(rot)) for _, rot in metricas])

    qualidade = [[temporada, texto(r.get("checagem")), numero(r.get("resultado")), texto(r.get("detalhe"))]
                 for r in abas.get("qualidade", {}).get("linhas", []) if r.get("checagem")]

    # ---- gravação
    pasta.mkdir(parents=True, exist_ok=True)
    for antigo in pasta.glob("*.sql"):
        antigo.unlink()
    (pasta / "00_esquema.sql").write_text(esquema(metricas), encoding="utf-8")

    saida = Saida(pasta)
    saida.secao("cadastro")
    saida.add(f"insert into temporadas (ano) values ({temporada}) on conflict (ano) do update set importado_em = now();\n")
    saida.add(f"-- substitui os dados desta temporada (escalações, eventos e estatísticas vão junto, em cascata)\n"
              f"delete from partidas where temporada = {temporada};\n"
              f"delete from qualidade_importacao where temporada = {temporada};\n")
    inserts(saida, "times", ["id", "nome", "slug", "sigla", "nomes_alternativos", "football_data_id"],
            [[t["id"], t["nome"], t["slug"], t["sigla"], tuple(t["nomes_alternativos"]), t["football_data_id"]]
             for t in times.values()], "id")
    inserts(saida, "jogadores", ["id", "nome", "nacionalidade", "posicao", "time_atual_id"], jogadores, "id")
    inserts(saida, "partidas", [
        "id", "temporada", "ordem", "rodada", "data_hora", "status", "mandante_id", "visitante_id",
        "gols_mandante", "gols_visitante", "placar_lista", "formacao_mandante", "formacao_visitante",
        "tecnico_mandante", "tecnico_visitante", "link", "extraido_em"], partidas)
    inserts(saida, "qualidade_importacao", ["temporada", "checagem", "resultado", "detalhe"], qualidade)

    saida.secao("escalacoes")
    inserts(saida, "escalacoes", [
        "partida_id", "ordem", "lado", "time_id", "jogador_id", "jogador_nome", "numero", "situacao", "goleiro", "capitao",
        "entrou_min", "entrou_acrescimo", "saiu_min", "saiu_acrescimo", "jogou", "motivo_ausencia",
        "gols", "gols_contra", "cartao_amarelo", "cartao_vermelho"], escalacoes)
    saida.secao("eventos")
    inserts(saida, "eventos", [
        "partida_id", "ordem", "periodo", "minuto", "acrescimo", "minuto_texto", "tipo", "lado", "time_id",
        "jogador_id", "jogador_nome", "jogador_secundario_id", "jogador_secundario_nome",
        "placar_parcial", "observacoes", "descricao", "icone"], eventos)
    saida.secao("estatisticas_partida")
    inserts(saida, "estatisticas_partida", [
        "partida_id", "periodo", "setor", "estatistica", "valor_mandante", "valor_visitante",
        "certos_mandante", "total_mandante", "certos_visitante", "total_visitante",
        "texto_mandante", "texto_visitante"], est_partida)
    saida.secao("estatisticas_jogador")
    inserts(saida, "estatisticas_jogador",
            ["partida_id", "jogador_id", "lado", "time_id", "posicao"] + [c for c, _ in metricas], est_jogador)
    saida.fechar()
    renumerar(pasta)

    resumo = {
        "temporada": temporada, "times": len(times), "jogadores": len(jogadores), "partidas": len(partidas),
        "escalacoes": len(escalacoes), "eventos": len(eventos),
        "estatisticas_partida": len(est_partida), "estatisticas_jogador": len(est_jogador),
        "metricas_por_jogador": len(metricas), "qualidade": len(qualidade),
    }
    return resumo, sorted(pasta.glob("*.sql"))


def renumerar(pasta: Path):
    """Deixa os nomes sequenciais e legíveis: 02_escalacoes_1de2.sql, 03_escalacoes_2de2.sql..."""
    arquivos = sorted(a for a in pasta.glob("*.sql") if a.name != "00_esquema.sql")
    rotulos = [re.sub(r"^\d+_", "", a.stem) for a in arquivos]
    total = Counter(rotulos)
    vistos = Counter()
    temporarios = []
    for i, (arq, rot) in enumerate(zip(arquivos, rotulos), start=1):
        vistos[rot] += 1
        sufixo = f"_{vistos[rot]}de{total[rot]}" if total[rot] > 1 else ""
        tmp = arq.with_name(f"__{i:02d}_{rot}{sufixo}.sql")
        arq.rename(tmp)
        temporarios.append(tmp)
    for tmp in temporarios:
        tmp.rename(tmp.with_name(tmp.name[2:]))


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Converte a planilha do Flashscore em arquivos .sql para o Supabase.")
    ap.add_argument("planilha", type=Path, help="arquivo .xlsx exportado pelo extrator")
    ap.add_argument("--temporada", type=int, help="ano da temporada (padrão: deduzido das datas dos jogos)")
    ap.add_argument("--saida", type=Path, help="pasta dos .sql (padrão: supabase/sql/<ano>)")
    a = ap.parse_args()
    if not a.planilha.exists():
        sys.exit(f"Arquivo não encontrado: {a.planilha}")

    pasta_tmp = a.saida or RAIZ / "supabase" / "sql" / "_tmp"
    resumo, arquivos = converter(a.planilha, pasta_tmp, a.temporada)
    pasta = pasta_tmp
    if a.saida is None:
        pasta = RAIZ / "supabase" / "sql" / str(resumo["temporada"])
        pasta.mkdir(parents=True, exist_ok=True)
        for antigo in pasta.glob("*.sql"):
            antigo.unlink()
        for arq in arquivos:
            arq.replace(pasta / arq.name)
        pasta_tmp.rmdir()
        arquivos = sorted(pasta.glob("*.sql"))

    print(f"Temporada {resumo['temporada']}:")
    for k, v in resumo.items():
        if k != "temporada":
            print(f"  {k:<22} {v:>7}")
    print(f"\nArquivos gerados em {pasta} (rode na ordem no SQL Editor do Supabase):")
    for arq in arquivos:
        print(f"  {arq.name:<40} {arq.stat().st_size / 1024:>8.0f} KB")


if __name__ == "__main__":
    main()

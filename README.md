# Painel do Brasileirão Série A 2027

Site estático e interativo (GitHub Pages) com **5 abas** — Tabela (com recortes), Confrontos, Histórico de posição, Palpites e Previsão estatística — alimentado por arquivos JSON gerados a partir da **base oficial do projeto: o banco SQLite do coletor FlashScore** (`brasileirao.db`).

- O **coletor** (projeto separado, `flashscore_brasileirao.py`) baixa cada jogo e grava no banco assim que termina.
- `python atualizar_painel.py` lê o banco, calcula tudo e grava os JSON em `data/<ano>/`. Com `--publicar`, faz commit e push de `data/`; com `--coletar`, roda antes o coletor para baixar os jogos novos.
- O painel **não consome nenhuma API**: `rodar_api.py` só lê o banco local (o nome do script ficou por compatibilidade).
- **Vários anos**: o seletor "Temporada" no topo troca entre as temporadas geradas (ex.: 2026 encerrada e 2027 em pré-temporada).
- `index.html` lê esses JSON; o navegador não acessa o banco nem a internet para buscar dados.
- A GitHub Action só roda os testes. Os dados são atualizados no computador onde está o banco.

> As previsões são estimativas probabilísticas, não garantias, e não constituem recomendação de apostas.

**Primeira vez aqui?** Vá direto para a seção [2. Primeiro uso](#2-primeiro-uso-passo-a-passo). Em 5 minutos, sem o banco, você vê o painel funcionando com dados fictícios (modo demo).

---

## 1. Estrutura

```
atualizar_painel.py       # comando do dia a dia: banco → painel (→ publicar, com --publicar; coletor antes, com --coletar)
rodar_api.py              # gera o painel: leitura do banco → classificação → vagas → modelo → simulação → histórico
providers/                # camada de provedores (troca de fonte sem mexer no resto)
  base.py                 #   interface comum e esquema normalizado
  flashscore.py           #   fonte oficial: banco SQLite do coletor FlashScore (somente leitura)
  demo.py                 #   temporada fictícia completa (sem banco)
classificacao.py          # desempate oficial (versão de referência; espelhada no index.html)
vagas.py                  # motor de vagas (Libertadores, Sul-Americana, rebaixamento)
competicoes.py            # estado das copas (Libertadores, Sul-Americana, Copa do Brasil)
desfalques.py             # suspensões calculadas pelos cartões + lesionados + vendidos
estatisticas.py           # artilheiros, assistências, cartões, posse média
escudos.py                # brasões em base64 (WebP ~96 px)
historico_temporadas.py   # temporadas anteriores rodada a rodada (régua histórica)
modelo.py                 # Poisson + Dixon-Coles + Elo + prior, com 7 fatores explicáveis
simulacao.py              # Monte Carlo do restante do campeonato
prob_historica.py         # P_hist (regressão logística regularizada) e combinação empilhada
previsoes.py              # registro imutável das previsões e snapshots de probabilidades
backtest.py               # calibração walk-forward (Brier, log loss) e ajuste de pesos
gerar_preview.py          # painel em arquivo único, com dados embutidos (para compartilhar)
calendario.py             # tabela de jogos provisória da pré-temporada (antes da CBF divulgar a oficial)
config/                   # vagas.json, modelo.json, overrides.json, provedor.json, temporadas.json, clubes.json (editáveis)
data/                     # gerado pelo script (vem com dados do modo demo para você já ver o site)
  temporadas.json         #   índice dos anos que o seletor do site mostra
  escudos.json            #   brasões em base64, um arquivo só para todos os anos
  historico/<ano>.json    #   cada temporada passada, compacta (~15 KB): base da régua e do modelo
  2026/, 2027/ …          #   arquivos do painel de cada temporada
tests/                    # pytest (desempate, vagas, paridade Python × JS, modelo, provedores, pipeline)
index.html                # o site inteiro (HTML + CSS + JS puro, sem build)
.github/workflows/testes.yml   # testes a cada push
```

## 2. Primeiro uso (passo a passo)

### 2.1 O que você precisa ter instalado

| Item | Para quê | Como conferir |
|---|---|---|
| **Python 3.10 ou mais novo** (a Action usa o 3.12) | rodar o script e o servidor local | `python --version` (no Windows também funciona `py --version`) |
| **Git** | enviar o projeto para o GitHub | `git --version` |
| Node.js (opcional) | só para os 3 testes de paridade Python × JavaScript; sem ele, esses testes são pulados | `node --version` |
| Navegador atual (Chrome, Edge, Firefox, Safari) | abrir o painel | — |

> No Windows, se `python` abrir a Microsoft Store, instale o Python pelo site **python.org** e marque *Add python.exe to PATH* na instalação.

### 2.2 Testar agora, sem chave (modo demo)

Abra o terminal **na pasta do projeto** (a que tem o `index.html`).

**Windows (PowerShell):**
```powershell
python -m venv .venv                 # opcional, mas recomendado: ambiente isolado
.\.venv\Scripts\Activate.ps1         # ativa o ambiente (se der erro de política: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned)
pip install -r requirements.txt
python rodar_api.py --demo --temporada 2026 2027   # temporadas fictícias: 2026 completa e 2027 em pré-temporada
python -m http.server 8000           # deixe este terminal aberto
```

**macOS / Linux:**
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python rodar_api.py --demo --temporada 2026 2027
python -m http.server 8000
```

Abra **http://localhost:8000** no navegador. O cabeçalho mostra o selo amarelo **"DADOS FICTÍCIOS (modo demo)"** e o seletor **Temporada**. Para ver uma temporada do demo no meio do caminho, use `--demo-rodada 25`. Para desligar o servidor, volte ao terminal e aperte `Ctrl+C`.

> **Por que precisa do `http.server`?** O navegador bloqueia a leitura dos JSON quando o `index.html` é aberto com dois cliques (endereço `file://`). Nesse caso, o painel mostra "Não foi possível carregar os dados".

**Quer mandar o painel para alguém sem servidor?** Rode `python gerar_preview.py`. O comando cria `preview.html`, um arquivo único com os dados embutidos que abre com dois cliques. Ele não vai para o GitHub (está no `.gitignore`) e precisa ser gerado de novo sempre que os dados mudarem.

### 2.3 Conferir que está tudo certo

```bash
python -m pytest -q tests
```
O esperado é que todos passem. Sem Node.js instalado, o resultado é `40 passed, 3 skipped`: os 3 testes pulados são os de paridade com o JavaScript.

### 2.4 Ligar o painel ao banco do FlashScore

O banco é gerado pelo coletor (projeto `flashscore_brasileirao`, veja o `MANUAL.md` dele). Este painel só **lê** o banco, nunca o altera.

1. Na pasta do painel, crie o `.env` a partir do modelo:
   - Windows (PowerShell): `Copy-Item .env.example .env` e depois `notepad .env`
   - macOS / Linux: `cp .env.example .env`
2. Preencha os dois caminhos (sem aspas):
   ```
   FLASHSCORE_DB=C:\caminho\do\coletor\dados\brasileirao.db
   FLASHSCORE_COLETOR=C:\caminho\do\coletor
   ```
3. Salve. O `.env` está no `.gitignore` e **não vai para o GitHub** (os caminhos são do seu computador).

Teste: `python rodar_api.py --temporada 2026 --verbose`. A primeira linha do log mostra o banco, quantos jogos ele tem na temporada e a data da última importação.

| O que aparece | O que significa | O que fazer |
|---|---|---|
| `FlashScore (banco local): ... | 380 jogos de 2026` | banco encontrado | nada: siga para a seção 2.5 |
| `Banco do FlashScore não configurado` | falta `FLASHSCORE_DB` no `.env` | repita o passo 2 |
| `Banco do FlashScore não encontrado em ...` | caminho errado | confira o caminho do `brasileirao.db` |
| `A temporada ... ainda não tem jogos no banco` | o coletor ainda não baixou esse ano | rode o coletor; se for pré-temporada, o painel usa `config/temporadas.json` |

### 2.5 Uso do dia a dia (a cada jogo ou rodada)

```bash
python atualizar_painel.py --publicar     # gera o painel com o que está no banco e publica no GitHub Pages
```

O comando faz, em ordem:

1. **Coletor** (só com `--coletar`; `FLASHSCORE_COLETOR`): `descobrir` e `extrair` da temporada. Só os jogos que ainda não foram baixados são abertos, e cada um vai para o banco assim que termina.
2. **Painel**: `rodar_api.py --temporada <ano>`, que lê o banco e regrava `data/<ano>/`.
3. **Publicar** (só com `--publicar`): `git add data/`, commit e push. Só a pasta `data/` entra no commit.

| Objetivo | Comando |
|---|---|
| Só gerar o painel com o que já está no banco | `python atualizar_painel.py` |
| Baixar os jogos novos antes de gerar | `python atualizar_painel.py --coletar` |
| Outra temporada | `python atualizar_painel.py --temporada 2027` |
| Coletar sem mostrar o navegador | `--coletar --oculto` |
| Recalcular as previsões das rodadas passadas | `python rodar_api.py --temporada 2026 --reconstruir` |
| O mesmo, sem o banco (usa só o que já está em `data/`) | `python reconstruir_rodadas.py --temporada 2025` |
| Calibrar o modelo nas temporadas passadas | `python backtest.py` (de vez em quando) |

**Como funcionam os vários anos**

- Cada ano tem a sua pasta `data/<ano>/` e entra no seletor do site. O ano aberto por padrão é o `"padrao"` de `config/temporadas.json`.
- Os anos anteriores ao escolhido saem do banco e ficam compactos em `data/historico/<ano>.json` (o banco começa em 2022: `config/provedor.json` → `historico.inicio`). Uma temporada encerrada do próprio painel vira histórico automaticamente.
- `--reconstruir` refaz as previsões de cada rodada já disputada **usando só o que se sabia antes dela**. Elas ficam marcadas como *reconstruídas (retrospectivas)*.
- Escolher uma **rodada** no site leva todas as seções (menos Palpites) para como estavam depois dela. O modelo de cada rodada fica em `data/<ano>/modelo_rodadas.json` (cerca de 1 MB por temporada): a atualização normal grava a rodada atual, e `reconstruir_rodadas.py` completa as que faltarem.
- **Temporada em andamento:** o banco só tem jogos disputados. Os confrontos que faltam (turno e returno) entram como agendados, com **rodada e data estimadas** (aviso na tela), até a temporada terminar.
- **Pré-temporada:** enquanto o banco não tiver jogos do ano, os 20 clubes vêm de `config/temporadas.json`: os do ano-base, menos os que caíram (`saem`) e mais os que subiram (`entram`). Clubes que nunca jogaram a Série A no banco (ex.: Novorizontino, Vila Nova) ficam em `config/clubes.json` → `fora_do_banco`. A tabela de jogos é **provisória** e some sozinha quando os jogos chegarem ao banco.

### 2.5.1 Conferir no seu computador antes de publicar

```bash
python atualizar_painel.py                # gera data/ com o que está no banco
python -m http.server 8000                # deixe aberto e acesse http://localhost:8000
```

- Troque de ano pelo seletor **Temporada**, no topo.
- Para ver no celular, na mesma rede Wi-Fi: `python -m http.server 8000 --bind 0.0.0.0` e acesse `http://IP-DO-COMPUTADOR:8000` (o IP aparece com `ipconfig` no Windows).
- Para mandar para alguém conferir sem servidor: `python gerar_preview.py` cria `preview.html` (arquivo único, abre com dois cliques).

### 2.6 Publicar no GitHub Pages

1. Envie esta pasta para um repositório no GitHub. O `.gitignore` já impede que `.env`, `cache/` e `preview.html` subam. Antes do commit, confira com `git status` que o `.env` **não** aparece na lista.
2. **Settings → Pages → Build and deployment → Source**: *GitHub Actions*. Quem publica é o workflow `.github/workflows/pages.yml`.
3. O endereço aparece na mesma tela (algo como `https://seu-usuario.github.io/seu-repositorio/`).

Depois disso, cada `python atualizar_painel.py --publicar` atualiza o site em 1 ou 2 minutos.

#### Ambiente de teste (homologação)

O mesmo Pages publica duas versões:

| Ramo | Endereço | Para quê |
|---|---|---|
| `main` | `https://jaxolv.github.io/brasileirao/` | produção |
| `teste` | `https://jaxolv.github.io/brasileirao/teste/` | conferir antes de ir para a produção |

A versão de teste mostra uma faixa laranja **AMBIENTE DE TESTE** no topo e não aparece em buscadores (`noindex`). Um push em qualquer dos dois ramos republica os dois.

```bash
# 1. trabalhar no teste (traz o que já está na produção)
git checkout teste
git merge main

# 2. mudar o que quiser, gerar os dados e publicar no teste
python atualizar_painel.py --publicar      # no ramo teste, publica em /teste/
#   (ou: git add ... && git commit -m "..." && git push)

# 3. conferido em /teste/? levar para a produção
git checkout main
git merge teste
git push
```

### 2.7 GitHub Actions

`.github/workflows/testes.yml` roda os testes a cada push. `.github/workflows/pages.yml` publica o site (produção + `/teste/`) a cada push em `main` ou `teste`. A Action **não atualiza dados**: ela não tem acesso ao banco do seu computador.

### 2.8 De vez em quando

- **Uma vez por mês (ou quando mudar algo no modelo)**: `python backtest.py`, para recalibrar os pesos, e depois um commit do `config/modelo.json`.
- **Quando a fonte não souber de algo** (portões fechados, jogo adiado, chaveamento de copa, brasão de clube novo): edite `config/overrides.json` (seção 8).
- **Clube novo na Série A**: confira sigla, estádio e cores em `config/clubes.json`.
- **Quando sair o regulamento de 2027**: revise `config/vagas.json` (seção 6, "Pendências").
- **Na virada de ano** (ex.: fim de 2027): em `config/temporadas.json`, mude `"padrao"` para 2028 e crie a entrada de 2028 com `base`, `saem` e `entram`. Depois rode `python atualizar_painel.py --temporada 2027 2028`.

## 3. Guia rápido do painel

| Aba | O que mostra | Como usar |
|---|---|---|
| **1. Tabela** | Classificação com zonas (Libertadores, Sul-Americana, rebaixamento), últimos 5 jogos e variação de posição. Embaixo, a **Mini-liga** (escolha clubes e veja a tabela só dos jogos entre eles, com o quadro "quem venceu quem"), a **projeção de pontos e chances** (régua histórica × modelo) e as estatísticas: artilheiros, assistências, cartões e posse. | **Rodada**: ‹ e › voltam ou avançam uma rodada; clicar no número abre a lista de todas as rodadas (✓ verde = completa, tracejada = em andamento, cinza = ainda sem jogos e não clicável). A tabela mostra como estava ao fim da rodada escolhida. **Recorte**: Geral, 1º turno, 2º turno, Mandante (só jogos em casa) ou Visitante (só jogos fora). Os recortes podem ser combinados com a rodada. O ⓘ de cada linha explica o critério que decidiu a posição. |
| **2. Confrontos** | Os 20 clubes em **duas prateleiras de 10** (1º ao 10º e 11º ao 20º), na ordem atual da tabela, com posição, pontos e uma faixa no topo na cor da zona. | Clique num brasão para ver os jogos, os próximos jogos, a forma e os desfalques do clube. Clique num segundo brasão para ver o confronto direto. Os placares contra o clube selecionado aparecem nos brasões (C = em casa, F = fora). No celular, cada prateleira rola para o lado. |
| **3. Histórico de posição** | Gráfico da posição de cada clube rodada a rodada (ou por data). | À esquerda do gráfico ficam as **posições (1º a 20º)**; à direita, **os 20 clubes na posição atual**. Clique num clube da direita para destacar a linha dele: as outras ficam em cinza. Dá para destacar vários; clique de novo para tirar. "Mostrar todos por igual" volta às 20 linhas coloridas. |
| **4. Palpites** | Seus palpites rodada a rodada e a tabela projetada com eles. | Os palpites ficam salvos só no seu navegador. Exporte em PNG ou PDF para compartilhar. |
| **5. Previsão estatística** | Próximos jogos, Temporada (Monte Carlo), Cenários "E se…", Evolução, Histórico de previsões, Régua histórica, **Laboratório de acerto** e Qualidade do modelo. | Passe o mouse (ou toque) nos **ⓘ** para ver como cada número é calculado. No fim da aba, o rodapé **"Como os cálculos são feitos"** traz o método completo, com as seções da visão atual já abertas. |

Manual completo da Previsão estatística, para quem não é da área de estatística: [docs/manual-previsao-estatistica.md](docs/manual-previsao-estatistica.md).

## 4. Mudanças recentes

### 28/12/2026: seletor de rodada da tabela

- **"Ver tabela" virou "Rodada: ‹ 32 ›"** (aba 1). As setas vão para a rodada anterior ou a próxima; clicar no número abre uma janela com todas as rodadas, separadas em Turno (1–19) e Returno (20–38). Rodadas completas (todos os jogos encerrados) aparecem em verde com ✓; rodadas com só parte dos jogos aparecem tracejadas, com a contagem (ex.: 9/10); rodadas sem nenhum jogo ficam cinza e não podem ser escolhidas. A última rodada com jogos equivale à antiga opção "Atual".

### 26/12/2026: fonte oficial passa a ser o banco do FlashScore

- **Sem API:** os provedores API-Football e football-data.org saíram. O painel lê o banco SQLite do coletor FlashScore (`providers/flashscore.py`), em modo somente leitura.
- **Mais dados reais:** estatísticas de jogo, eventos (gols, assistências, cartões), escalações com minutos e desfalques por lesão, que o football-data.org não tinha. O desempate por cartões passa a valer.
- **Histórico 2022–2025** vem do banco.
- **`atualizar_painel.py`**: um comando para gerar o painel e, se pedido, coletar antes (`--coletar`) e publicar depois (`--publicar`).
- **GitHub Action** só roda os testes; a atualização dos dados é feita no computador onde está o banco.
- **Ids novos** (do FlashScore): `config/overrides.json` e `data/escudos.json` foram convertidos; `config/clubes.json` guarda sigla, estádio e cores. As previsões de 2026 foram recalculadas como retrospectivas (`--reconstruir`).

### 03/12/2026: várias temporadas, régua de pontos e laboratório de acerto

- **Seletor de temporada** no topo. Cada ano fica em `data/<ano>/`, e o site lembra o último ano aberto. Também dá para abrir um ano direto pelo endereço, com `?ano=2026`.
- **2026 encerrada + 2027 em pré-temporada**, montada com os 4 que caíram e os 4 que subiram (`config/temporadas.json`), com aviso de tabela de jogos provisória.
- **Histórico em arquivos leves:** cada temporada passada ocupa cerca de 15 KB em `data/historico/<ano>.json` e é baixada uma vez só. Os brasões ficam em base64 num único `data/escudos.json`.
- **Régua de pontos** (aba 1, abaixo da tabela; aba 5 → Régua histórica):
  - responde "com N pontos depois de J jogos, quantos clubes foram campeões, Libertadores ou caíram?";
  - mostra as linhas de segurança, Libertadores e título (ex.: "com 43 pontos, 95% escaparam") e quanto falta para cada clube;
  - parâmetros editáveis na tela: janela de pontos, confiança, G-Libertadores e anos usados.
- **Laboratório de acerto** (aba 5):
  - mude os pesos dos 7 fatores (em %) e a regra de palpite (ex.: "empate quando os dois estão a menos de 5 p.p.") e veja na hora o acerto, o Brier e o log loss rodada a rodada, contra o modelo original, o "só Elo" e o "sempre mandante";
  - com a temporada encerrada, mostra também em cada rodada quantos rebaixados, o campeão e o G-Lib cada método acertou, e o erro nos pontos finais;
  - "Copiar percentuais (JSON)" leva os percentuais para `config/modelo.json`.
- Links diretos para uma visão da aba 5: `#previsao/laboratorio`, `#previsao/regua`.
- **Histórico de posição (aba 3):** posições de 1º a 20º à esquerda e clubes à direita. Clicar no clube destaca a linha dele; a fileira de seleção acima do gráfico saiu. Ao passar o mouse (ou usar as setas ← →), o quadro mostra também os jogos dos clubes destacados naquela rodada ou data, com placar e V/E/D. Um jogo entre dois destacados aparece uma vez só, com as cores dos dois unidas.
- **Previsão → Temporada:** a tabela começa na ordem da classificação, e clicar no título de uma coluna ordena por ela (clicar de novo inverte).
- **Seleção de clubes nos gráficos da aba 5** (Evolução, Régua, Projeção de pontos): uma fileira só de brasões, na ordem da tabela. A barrinha colorida embaixo do brasão é a cor da linha do clube. Dá para selecionar **todos os 20** (botões "Todos" e "Limpar"); quando os nomes não cabem no fim das linhas, a legenda abaixo do gráfico identifica cada clube.
- **Mini-liga (aba 1):**
  - escolha 2 ou mais clubes (por exemplo, os de um mesmo estado) e veja a classificação só com os jogos entre eles, com os mesmos critérios de desempate;
  - mostra o melhor e o pior do grupo e o quadro "quem venceu quem" (até 10 clubes);
  - segue a rodada e o recorte escolhidos em "Rodada";
  - a seleção fica salva por temporada neste navegador.

### 02/12/2026

- **Aba "Recortes" incorporada à aba 1.** Os recortes (Geral, 1º turno, 2º turno, Mandante, Visitante) viraram um seletor ao lado de "Ver tabela" e podem ser combinados com a rodada. As abas foram renumeradas: são 5, e a Previsão estatística passou a ser a aba 5. Links antigos com `#recortes` abrem a aba 1.
- **"Ver tabela" com textos mais curtos:** "Atual" (antes "Atual (todos os jogos encerrados)") e "Após rodada N" (antes "Como estava após a rodada N").
- **Histórico de posição:** todos os clubes vêm destacados por padrão, com paleta de 20 cores, e o usuário desmarca os que não quer ver. Novo botão "Destacar todos". Rótulos com escudo e posição atual de todos os clubes à direita do gráfico (antes, só os destacados).
- **Confrontos:** brasões organizados em duas prateleiras de 10, na ordem da tabela, com posição, pontos e faixa da zona em cada cartão.
- **Previsão estatística:** tooltips ⓘ explicando os cálculos (probabilidades, gols esperados, placar mais provável, confiança, retrospecto, explicação por fator, colunas da simulação, mapa de posições, pesos, métricas de acerto, calibração, régua e backtest) e rodapé "Como os cálculos são feitos", com os valores atuais do modelo.

## 5. Fonte de dados

A fonte oficial é o banco SQLite do coletor FlashScore (`brasileirao.db`). O painel só o lê, nunca altera, e não chama nenhuma API.

| Dado | Banco FlashScore |
|---|---|
| Placares, rodadas, datas | ✓ (jogos disputados) |
| Estatísticas (posse, chutes, chutes no alvo, escanteios, faltas, cartões) | ✓ |
| Eventos (gols, gols contra, pênaltis, cartões, assistências) | ✓ |
| Escalações, minutos jogados, posições | ✓ |
| Desfalques (indisponíveis do último jogo de cada clube) | ✓ (suspensões são calculadas pelos cartões) |
| Histórico de temporadas | ✓ desde 2022 |
| Jogos futuros | ✗ — estimados (temporada em andamento) ou tabela provisória (pré-temporada) |
| Forma em outras competições, Libertadores, Sul-Americana, Copa do Brasil | ✗ — via `config/overrides.json` |
| Transferências | ✗ |

**Ids:** o FlashScore identifica clubes, jogos e jogadores por códigos de 8 caracteres (ex.: `hMn9FTbH`). O painel usa ids numéricos, então cada código vira um número fixo (base 62). O código original aparece como `flashscore_id` em `data/<ano>/times.json` e `partidas.json`, e pode ser usado como chave em `config/overrides.json`.

## 6. Regras da tabela e das vagas

**Desempate** (implementado uma vez em `classificacao.py` e espelhado no site; o teste `test_paridade_js.py` garante o mesmo resultado): pontos → vitórias → saldo → gols marcados → confronto direto (**só com exatamente dois clubes empatados** nos critérios anteriores) → menos vermelhos → menos amarelos → sorteio (ordem alfabética provisória). O selo "empate total — sorteio CBF" só aparece com a tabela completa (todos os jogos disputados) e empate em todos os critérios; antes disso a ordem alfabética é só provisória e não ganha selo. O ⓘ de cada linha explica o critério que decidiu a posição. Nos recortes da aba 1 valem os mesmos critérios, com o confronto direto considerando só os jogos do recorte; as zonas só aparecem na visão Geral.

**Motor de vagas** (`vagas.py` + versão JS): cada **clube** dono de rota externa ativa (campeão da Libertadores, os dois finalistas da Copa do Brasil, campeão da Sul-Americana) abre uma vaga a mais. **As classificações não se acumulam**: um clube com duas rotas (ex.: campeão da Libertadores e finalista da Copa do Brasil) ocupa uma vaga só e a rota repetida não abre outra. O Brasil manda no máximo `libertadores.max_clubes` (8) clubes. A vaga que o dono de rota teria pela tabela passa para o próximo colocado; donos rebaixados perdem a vaga. **Copa do Brasil:** o campeão vai à fase de grupos e o vice à preliminar, mas o vice **herda a vaga direta** quando o campeão já tem vaga na fase de grupos (G4 da tabela ou outra rota, como o título da Libertadores); a vaga de preliminar que sobra volta para a tabela. Com a final marcada (`"finalistas": [id1, id2]` em `config/overrides.json` → `competicoes_externas.copa_do_brasil`, com `"temporada"` para limitar ao ano), os finalistas já entram como classificados quando o resultado da final não muda as vagas. Na tabela, só ganha selo de destaque quem se classificou fora do Brasileirão; os demais aparecem "pela tabela".

**Vagas extras só depois do resultado:** na tabela de cada rodada, uma copa só mexe nas vagas a partir da data informada em `config/overrides.json` → `competicoes_externas.<ano>.<copa>.vale_desde` (Libertadores: dia da final; Copa do Brasil: dia em que os finalistas foram definidos). Sem essa data, a copa só conta na tabela final da temporada encerrada. A origem da vaga (tabela, título ou final de copa) aparece só no tooltip ⓘ do fim da linha.

### Pendências a confirmar no regulamento oficial de 2027 (CBF e CONMEBOL)

Ficaram configuráveis em `config/vagas.json`, sem decisão no código:

1. Vagas-base pela tabela (hoje 4 na fase de grupos + 2 na preliminar) e quantas vagas a Copa do Brasil dá.
2. ~~Se o vice da Copa do Brasil herda a vaga direta~~ — confirmado: herda quando o campeão já tem vaga na fase de grupos (`herda_ativo` ligado).
3. Se o rebaixamento anula também as rotas continentais (`rebaixado_perde_vaga`, padrão: sim).
4. Se o campeão da Sul-Americana entra como rota (`ativa: false` por padrão).
5. Quantas vagas da Sul-Americana e onde começam (hoje: 6, logo após a última vaga da Libertadores).
6. Em que fase os clubes da Série A entram na Copa do Brasil (`fase_entrada_serie_a`, hoje 5).

Regra de suspensão usada (`desfalques.py`): 3º amarelo acumulado = 1 jogo; vermelho = pelo menos 1 jogo (penas maiores do STJD não vêm da fonte — use `overrides.json`); amarelos do jogo da expulsão não acumulam. Confirme no regulamento.

## 7. Modelo de previsão (aba 5)

`log λ = μ + Σ multiplicador × contribuição do fator`, com placares por Poisson e correção de Dixon-Coles. O peso de cada fator é um **percentual** (os ligados somam 100%): a fatia do efeito total do modelo que cabe a ele, medida como a média de |contribuição do mandante − do visitante|. O multiplicador sai de `(percentual ÷ soma) × escala ÷ influencia_ref`, com `influencia_ref` (efeito médio do fator com multiplicador 1) e `escala` (efeito total) em `config/modelo.json`; o `backtest.py` mede e atualiza os dois. Cada fator tem percentual e liga/desliga em `config/modelo.json` e nos sliders do site. No próprio site, os ⓘ e o rodapé "Como os cálculos são feitos" explicam essas contas em linguagem simples, com os valores do modelo em uso.

| Fator | O que mede | Validado no backtest? |
|---|---|---|
| Desempenho no ano e forma recente | força Dixon-Coles com decaimento no tempo (estimativa MAP, puxada para o prior com poucos jogos), Elo, forma nos últimos 6 jogos, chutes no gol | sim |
| Outras competições e cansaço | forma em copas/estaduais, dias de descanso, jogos em 14 dias, viagens | não (sem dados históricos) |
| Fator casa | vantagem de mando estimada dos dados + ajuste por clube + torcida (`overrides.json`) | sim |
| Desfalques | lesionados, suspensos e vendidos ponderados pela importância (gols, assistências, minutos, pontos com/sem; goleiro com peso próprio) | não |
| Momento do adversário | últimos 7 jogos em todas as competições | não |
| Últimos anos (prior) | 3 temporadas anteriores, peso decrescente, regressão à média | sim |
| Retrospecto do confronto | últimos 10 jogos entre os clubes, fraco e com encolhimento forte | sim |

**Confiança da previsão** (selo em cada jogo): alta com 10+ jogos dos dois clubes no campeonato e fonte completa; média com 4 a 9 jogos ou fonte sem estatísticas, desfalques ou forma externa; baixa com menos de 4 jogos.

**Simulação**: 10.000 temporadas (servidor em Python a cada execução; navegador em Web Worker ao mexer nos cenários), com desempate completo e motor de vagas em cada simulação, sorteando também os mata-matas das copas ainda indefinidas. O site mostra o erro de Monte Carlo (≈ ±1 p.p. perto de 50% com 10.000 simulações, no intervalo de 95%) e quanto da chance de Libertadores depende das copas.

**Régua histórica e combinação**: `P_hist` vem de uma regressão logística regularizada com 6 variáveis (posição, aproveitamento, distância para o 1º, 4º e 16º escalada pelos jogos restantes, fração jogada), com intervalo de 95% e o número de temporadas. `P_final` combina simulação e régua por empilhamento (pesos aprendidos no `backtest.py`); até o primeiro backtest, usa só a simulação.

**Prestação de contas**: a cada execução, a previsão de cada jogo ainda não iniciado é gravada em `historico_previsoes.json` (primeira e última antes do apito, por versão do modelo). Depois do apito nada é reescrito; ao fim do jogo entram o placar e as métricas (acerto, placar exato, erro em gols, Brier, log loss), comparadas com "só Elo" e "sempre mandante". Mudar `modelo.json` cria nova versão sem apagar as antigas. Reconstruções levam o rótulo "retrospectivo" e ficam fora das métricas.

**Calibração**: `python backtest.py` faz walk-forward nas últimas 8 temporadas, testa encolhimento e mistura com o Elo, ajusta os pesos validáveis, aprende o empilhamento e grava uma nova versão em `modelo.json` (use `--sem-ajuste` para só medir). No modo demo, o modelo empata com a base "só Elo" (o mundo fictício é gerado com uma força única por clube); com dados reais, rode o backtest para saber como ele se sai.

## 8. Ajustes manuais (`config/overrides.json`)

- `partidas.<id>.mando`: `portoes_fechados`, `neutro` ou `torcida_unica` (muda o fator casa).
- `partidas.<id>.nova_data` / `status`: jogo adiado com nova data.
- `desfalques`: jogadores fora que a fonte não conhece (`time_id`, `jogador`, `motivo`, `ate`).
- `competicoes_externas`: chaveamento ou campeão das copas (a fonte só tem a Série A) (exemplos no próprio arquivo).
- `clubes`: corrige **nome, sigla e brasão** que a fonte manda errado. Vale para todos os anos (inclusive o histórico) e é reaplicado a cada atualização, então a fonte nunca desfaz a correção.

```json
"clubes": {
  "1766": { "nome": "Atlético-MG", "sigla": "CAM", "escudo": "config/escudos/atletico-mg.png" },
  "Paranaense": { "nome": "Athletico-PR" }
}
```
  - A chave é o **id** do clube (em `data/<ano>/times.json`) ou o **nome exatamente como a fonte manda** (ex.: `"Mineiro"`). Prefira o id: ele não muda.
  - Todos os campos são opcionais: dá para corrigir só o nome, só a sigla ou só o brasão.
  - `escudo`: salve a imagem (PNG, JPG ou WebP; SVG não serve) em `config/escudos/` e aponte o caminho. Quadrada e com fundo transparente fica melhor; o programa reduz para 96 px.
  - Chaves que começam com `_` são ignoradas (é assim que o exemplo do arquivo fica desligado).
  - Depois de editar, rode `python rodar_api.py` (e `--temporada` com os anos que quiser corrigir). Para desfazer um brasão próprio, apague a entrada e também a linha do clube em `data/escudos.json`: o brasão da fonte é baixado de novo.

## 9. Testes

```bash
python -m pytest -q tests
```
Cobrem: os 7 critérios de desempate (incluindo confronto direto ignorado com três clubes e recortes), os casos obrigatórios do motor de vagas e propriedades aleatórias, **paridade Python × JavaScript** (classificação, vagas e simulação), suspensões, modelo, congelamento das previsões, normalização dos provedores com respostas simuladas e o pipeline demo completo. Os testes de paridade precisam do Node.js; sem ele, são pulados (aparecem como `skipped`).

## 10. O que ficou de fora ou degradado (limitações da fonte de dados)

- **Jogos futuros**: o banco só tem jogos disputados. Na temporada em andamento, os jogos restantes têm rodada e data estimadas; na pré-temporada, a tabela é provisória.
- **Copas e forma externa**: o banco só tem a Série A. Libertadores, Sul-Americana e Copa do Brasil (vagas extras) entram por `config/overrides.json`; o fator "outras competições" fica neutro.
- **Desfalques**: são os indisponíveis informados no último jogo de cada clube (o FlashScore não dá previsão de retorno).
- **Brasões** de clubes novos não vêm do banco: use `escudo` em `config/overrides.json` (sem brasão, o site mostra "—").
- **Viagens** no fator de cansaço usam "jogos fora nos últimos 14 dias" como aproximação (a fonte não dá distâncias).
- **Cansaço** só é aplicado aos jogos dos próximos 10 dias (o calendário das outras copas mais à frente não é conhecido).
- **Copas na simulação**: com a fase de grupos em andamento, o mata-mata é sorteado sem respeitar grupos; clubes estrangeiros usam Elo padrão (`elo_externo`). É o elo mais frágil do modelo, e o site mostra quanto da probabilidade depende dele.
- **Clube brasileiro de fora da Série A** nas copas continentais é tratado como estrangeiro (a fonte não informa o país do clube no jogo).
- **Retrospecto**: calculado com os jogos de Série A do histórico do banco (desde 2022).
- **Fatores sem validação histórica** (outras competições, desfalques, momento do adversário) mantêm os pesos padrão.
- **Exportação PNG/PDF** precisa de internet na primeira visita (html2canvas e jsPDF vêm do cdnjs); depois fica no cache do navegador.

## 11. Problemas comuns

| Sintoma | Causa provável |
|---|---|
| Site mostra "Não foi possível carregar os dados" | arquivo aberto direto do disco (use `python -m http.server`) ou `data/` não gerado |
| `python` abre a Microsoft Store (Windows) | Python não instalado ou fora do PATH: instale pelo python.org marcando *Add python.exe to PATH* |
| Erro ao ativar o `.venv` no PowerShell | política de execução: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| Porta 8000 ocupada | use outra: `python -m http.server 8080` e abra `http://localhost:8080` |
| Painel não mostra as mudanças mais recentes | cache do navegador: recarregue com `Ctrl+F5` (no Mac, `Cmd+Shift+R`) |
| `Banco do FlashScore não configurado / não encontrado` | `FLASHSCORE_DB` ausente ou errado no `.env` |
| `A temporada … ainda não tem jogos no banco` | rode o coletor (`python atualizar_painel.py`); em pré-temporada é normal |
| `Coletor não encontrado` | `FLASHSCORE_COLETOR` ausente ou errado no `.env` |
| O coletor parou com "PAREI: o FlashScore pediu verificação" | espere algumas horas; o painel é gerado com o que já está no banco |
| `ZoneInfoNotFoundError` (Windows) | rode `pip install -r requirements.txt` (instala o `tzdata`) |
| `git push` falha no `--publicar` | confira o login do Git e o ramo atual (o site publica `main` e `teste`) |

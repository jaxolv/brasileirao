# Painel do Brasileirão Série A 2027

Site estático e interativo (GitHub Pages) com **5 abas** — Tabela (com recortes), Confrontos, Histórico de posição, Palpites e Previsão estatística — alimentado por arquivos JSON que um único comando gera a partir de uma API oficial de futebol.

- `python rodar_api.py` consulta a API, calcula tudo e grava `data/*.json`.
- `index.html` lê esses JSON. O navegador **nunca** chama a API (a chave fica protegida e não há problema de CORS).
- Uma GitHub Action roda o script sozinha (a cada 30 min em dias de jogo, 1x por dia nos demais) e publica os dados.

> As previsões são estimativas probabilísticas, não garantias, e não constituem recomendação de apostas.

**Primeira vez aqui?** Vá direto para a seção [2. Primeiro uso](#2-primeiro-uso-passo-a-passo). Em 5 minutos, sem chave de API, você vê o painel funcionando com dados fictícios.

---

## 1. Estrutura

```
rodar_api.py              # comando único: ingestão → classificação → vagas → modelo → simulação → histórico
providers/                # camada de provedores (troca de fonte sem mexer no resto)
  base.py                 #   interface comum, esquema normalizado, cache, HTTP com retry/backoff/429
  api_football.py         #   provedor principal (API-Football / API-Sports)
  football_data.py        #   alternativa gratuita (football-data.org)
  demo.py                 #   temporada fictícia completa (sem chave)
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
config/                   # vagas.json, modelo.json, overrides.json, provedor.json (editáveis)
data/                     # gerado pelo script (vem com dados do modo demo para você já ver o site)
tests/                    # pytest (desempate, vagas, paridade Python × JS, modelo, provedores, pipeline)
index.html                # o site inteiro (HTML + CSS + JS puro, sem build)
.github/workflows/atualizar.yml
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
python rodar_api.py --demo           # temporada fictícia: clubes, brasões e resultados inventados
python -m http.server 8000           # deixe este terminal aberto
```

**macOS / Linux:**
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python rodar_api.py --demo
python -m http.server 8000
```

Abra **http://localhost:8000** no navegador. O cabeçalho mostra o selo amarelo **"DADOS FICTÍCIOS (modo demo)"**. Para desligar o servidor, volte ao terminal e aperte `Ctrl+C`.

> **Por que precisa do `http.server`?** O navegador bloqueia a leitura dos JSON quando o `index.html` é aberto com dois cliques (endereço `file://`). Nesse caso, o painel mostra "Não foi possível carregar os dados".

**Quer mandar o painel para alguém sem servidor?** Rode `python gerar_preview.py`. O comando cria `preview.html`, um arquivo único com os dados embutidos que abre com dois cliques. Ele não vai para o GitHub (está no `.gitignore`) e precisa ser gerado de novo sempre que os dados mudarem.

### 2.3 Conferir que está tudo certo

```bash
python -m pytest -q tests
```
O esperado é que todos passem. Sem Node.js instalado, o resultado é `39 passed, 3 skipped`: os 3 testes pulados são os de paridade com o JavaScript.

### 2.4 Obter a chave da API

1. Crie a conta em **https://dashboard.api-football.com** (plano gratuito: 100 requisições/dia e 30/min; Pro: US$ 19/mês, 7.500/dia).
2. Copie a chave em *Account → My Access*.
3. Copie `.env.example` para `.env` e cole a chave em `API_FOOTBALL_KEY=sua_chave`.
   - Windows (PowerShell): `Copy-Item .env.example .env` e depois `notepad .env`.
   - macOS / Linux: `cp .env.example .env`.

> **Valide a temporada no seu plano antes de tudo.** O primeiro comando já faz essa checagem (`/status` e `/leagues?id=71&season=…`) e avisa com clareza se a temporada não estiver liberada. Segundo a própria API-Football, a diferença entre planos é o volume e o alcance histórico. O gratuito cobre só temporadas recentes, então a régua histórica de 2006 em diante provavelmente vai exigir o plano Pro (sem ele, a régua usa menos temporadas e a tela avisa).

### 2.5 Rodar com dados reais

```bash
python rodar_api.py --temporada 2026   # temporada real anterior: teste o site enquanto 2027 não começa
python rodar_api.py                    # temporada 2027 (padrão)
python backtest.py                     # calibra o modelo nas temporadas passadas (rode de vez em quando)
```

Opções: `--provedor football_data` (alternativa gratuita, precisa de `FOOTBALL_DATA_KEY`), `--forcar` (ignora o cache), `--reconstruir` (recalcula rodadas passadas, rotulado como retrospectivo), `--simulacoes N`, `--verbose` (log detalhado).

A **primeira execução com dados reais demora mais e consome mais requisições**, porque baixa o histórico. As seguintes usam o cache (`cache/`) e buscam só o que mudou.

### 2.6 Publicar no GitHub Pages

1. Crie um repositório vazio no GitHub e envie esta pasta. O `.gitignore` já impede que `.env`, `cache/` e `preview.html` subam.
   ```bash
   git add .
   git commit -m "Painel do Brasileirão"
   git branch -M main
   git remote add origin https://github.com/SEU-USUARIO/SEU-REPOSITORIO.git
   git push -u origin main
   ```
   Antes do commit, confira com `git status` que o `.env` **não** aparece na lista.
2. **Settings → Pages → Build and deployment**: *Deploy from a branch*, branch `main`, pasta `/ (root)`.
3. O endereço aparece na mesma tela (algo como `https://seu-usuario.github.io/seu-repositorio/`). A primeira publicação leva de 1 a 2 minutos.

### 2.7 Automação (GitHub Actions)

1. **Settings → Secrets and variables → Actions → New repository secret**: nome `API_FOOTBALL_KEY`, valor = sua chave. (Se usar a alternativa: `FOOTBALL_DATA_KEY`.)
2. Opcional, em *Variables*: `PROVEDOR` (`api_football` ou `football_data`) e `TEMPORADA` (`2027`).
3. **Settings → Actions → General → Workflow permissions**: marque *Read and write permissions*.
4. Pronto. A aba **Actions** mostra cada execução; o botão *Run workflow* roda na hora (com opção de reconstruir).

O cache das respostas da API é guardado entre execuções (`actions/cache`), por isso cada rodada da Action busca só o que mudou.

### 2.8 Depois de configurado: o que fazer de vez em quando

- **Nada, no dia a dia**: a Action atualiza os dados e o site sozinha.
- **Uma vez por mês (ou quando mudar algo no modelo)**: `python backtest.py`, para recalibrar os pesos, e depois um commit do `config/modelo.json`.
- **Quando a API não souber de algo** (portões fechados, jogo adiado, lesão não informada, chaveamento de copa): edite `config/overrides.json` (seção 8).
- **Quando sair o regulamento de 2027**: revise `config/vagas.json` (seção 6, "Pendências").

## 3. Guia rápido do painel

| Aba | O que mostra | Como usar |
|---|---|---|
| **1. Tabela** | Classificação com zonas (Libertadores, Sul-Americana, rebaixamento), últimos 5 jogos e variação de posição. Embaixo, estatísticas: artilheiros, assistências, cartões e posse. | **Ver tabela**: "Atual" ou "Após rodada N" (como a tabela estava ao fim daquela rodada). **Recorte**: Geral, 1º turno, 2º turno, Mandante (só jogos em casa) ou Visitante (só jogos fora). Os recortes podem ser combinados com a rodada. O ⓘ de cada linha explica o critério que decidiu a posição. |
| **2. Confrontos** | Os 20 clubes em **duas prateleiras de 10** (1º ao 10º e 11º ao 20º), na ordem atual da tabela, com posição, pontos e uma faixa no topo na cor da zona. | Clique num brasão para ver os jogos, os próximos jogos, a forma e os desfalques do clube. Clique num segundo brasão para ver o confronto direto. Os placares contra o clube selecionado aparecem nos brasões (C = em casa, F = fora). No celular, cada prateleira rola para o lado. |
| **3. Histórico de posição** | Gráfico da posição de cada clube rodada a rodada (ou por data). | **Todos os clubes começam destacados**, cada um com sua cor: clique nos clubes para tirar ou recolocar o destaque. "Destacar todos" e "Limpar destaques" fazem isso de uma vez. À direita do gráfico ficam **sempre os 20 clubes na posição atual**; os não destacados aparecem em cinza. |
| **4. Palpites** | Seus palpites rodada a rodada e a tabela projetada com eles. | Os palpites ficam salvos só no seu navegador. Exporte em PNG ou PDF para compartilhar. |
| **5. Previsão estatística** | Próximos jogos, Temporada (Monte Carlo), Cenários "E se…", Evolução, Histórico de previsões, Régua histórica e Qualidade do modelo. | Passe o mouse (ou toque) nos **ⓘ** para ver como cada número é calculado. No fim da aba, o rodapé **"Como os cálculos são feitos"** traz o método completo, com as seções da visão atual já abertas. |

## 4. Mudanças recentes (02/12/2026)

- **Aba "Recortes" incorporada à aba 1.** Os recortes (Geral, 1º turno, 2º turno, Mandante, Visitante) viraram um seletor ao lado de "Ver tabela" e podem ser combinados com a rodada. As abas foram renumeradas: são 5, e a Previsão estatística passou a ser a aba 5. Links antigos com `#recortes` abrem a aba 1.
- **"Ver tabela" com textos mais curtos:** "Atual" (antes "Atual (todos os jogos encerrados)") e "Após rodada N" (antes "Como estava após a rodada N").
- **Histórico de posição:** todos os clubes vêm destacados por padrão, com paleta de 20 cores, e o usuário desmarca os que não quer ver. Novo botão "Destacar todos". Rótulos com escudo e posição atual de todos os clubes à direita do gráfico (antes, só os destacados).
- **Confrontos:** brasões organizados em duas prateleiras de 10, na ordem da tabela, com posição, pontos e faixa da zona em cada cartão.
- **Previsão estatística:** tooltips ⓘ explicando os cálculos (probabilidades, gols esperados, placar mais provável, confiança, retrospecto, explicação por fator, colunas da simulação, mapa de posições, pesos, métricas de acerto, calibração, régua e backtest) e rodapé "Como os cálculos são feitos", com os valores atuais do modelo.

## 5. Fontes de dados e orçamento de requisições

**SofaScore e Flashscore não são usados**: não têm API pública oficial, os endpoints mudam sem aviso, têm bloqueio anti-bot e raspar costuma violar os termos de uso.

| Dado | API-Football | football-data.org (grátis) |
|---|---|---|
| Calendário, placares, classificação | ✓ | ✓ (com atraso) |
| Estatísticas (posse, chutes, escanteios, faltas) | ✓ | ✗ — aviso na tela |
| Eventos (gols, cartões) e jogadores | ✓ | ✗ — cartões ficam zerados no desempate |
| Lesionados, transferências | ✓ | ✗ |
| Forma em outras competições | ✓ | parcial |
| Libertadores / Sul-Americana / Copa do Brasil | ✓ | só Libertadores (resto via `overrides.json`) |

**Economia de chamadas** (API-Football): a lista de partidas sai em 1 chamada; os detalhes vêm em lotes de 20 jogos com `GET /fixtures?ids=…` (380 jogos ≈ 19 chamadas no ano, contra 760 a 1.140 se fosse endpoint por endpoint). Se o seu plano não trouxer os detalhes nesse lote, ligue `usar_endpoints_individuais` em `config/provedor.json`. O retrospecto entre clubes é calculado do histórico já baixado (a API só é chamada para os jogos da próxima rodada).

Estimativa num dia de jogo com os tempos de cache padrão: ~65 a 75 chamadas (lista de partidas a cada execução, detalhes dos jogos encerrados, forma externa 1x/dia, rankings e copas 2x/dia). Cabe no plano gratuito com folga pequena; no primeiro dia, o download do histórico consome mais. Cada execução imprime no log e grava em `meta.json` quantas chamadas fez e em quais endpoints. Os limites ficam em `config/provedor.json` (`limite_execucao`, `ttl_horas`, `intervalo_seg`).

## 6. Regras da tabela e das vagas

**Desempate** (implementado uma vez em `classificacao.py` e espelhado no site; o teste `test_paridade_js.py` garante o mesmo resultado): pontos → vitórias → saldo → gols marcados → confronto direto (**só com exatamente dois clubes empatados** nos critérios anteriores) → menos vermelhos → menos amarelos → sorteio (ordem alfabética provisória com o selo "empate total — sorteio CBF"). O ⓘ de cada linha explica o critério que decidiu a posição. Nos recortes da aba 1 valem os mesmos critérios, com o confronto direto considerando só os jogos do recorte; as zonas só aparecem na visão Geral.

**Motor de vagas** (`vagas.py` + versão JS): cada rota externa ativa (campeão da Libertadores, campeão e vice da Copa do Brasil, campeão da Sul-Americana) abre uma vaga a mais; donos rebaixados perdem a vaga; um clube com duas rotas ocupa uma só; as vagas que sobram descem pela tabela ("vaga herdada"). Rotas ainda indefinidas deixam a borda tracejada e o selo "pode mudar".

### Pendências a confirmar no regulamento oficial de 2027 (CBF e CONMEBOL)

Ficaram configuráveis em `config/vagas.json`, sem decisão no código:

1. Vagas-base pela tabela (hoje 4 na fase de grupos + 2 na preliminar) e quantas vagas a Copa do Brasil dá.
2. Se o vice da Copa do Brasil herda a vaga direta quando o campeão já está no G4 (`herda_ativo`, desligado).
3. Se o rebaixamento anula também as rotas continentais (`rebaixado_perde_vaga`, padrão: sim).
4. Se o campeão da Sul-Americana entra como rota (`ativa: false` por padrão).
5. Quantas vagas da Sul-Americana e onde começam (hoje: 6, logo após a última vaga da Libertadores).
6. Em que fase os clubes da Série A entram na Copa do Brasil (`fase_entrada_serie_a`, hoje 5).

Regra de suspensão usada (`desfalques.py`): 3º amarelo acumulado = 1 jogo; vermelho = pelo menos 1 jogo (penas maiores do STJD não vêm da API — use `overrides.json`); amarelos do jogo da expulsão não acumulam. Confirme no regulamento.

## 7. Modelo de previsão (aba 5)

`log λ = μ + Σ peso × contribuição do fator`, com placares por Poisson e correção de Dixon-Coles. Cada fator tem peso e liga/desliga em `config/modelo.json` e nos sliders do site. No próprio site, os ⓘ e o rodapé "Como os cálculos são feitos" explicam essas contas em linguagem simples, com os valores do modelo em uso.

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
- `desfalques`: jogadores fora que a API não conhece (`time_id`, `jogador`, `motivo`, `ate`).
- `competicoes_externas`: chaveamento ou campeão quando a API não traz (exemplos no próprio arquivo).

## 9. Testes

```bash
python -m pytest -q tests
```
Cobrem: os 7 critérios de desempate (incluindo confronto direto ignorado com três clubes e recortes), os casos obrigatórios do motor de vagas e propriedades aleatórias, **paridade Python × JavaScript** (classificação, vagas e simulação), suspensões, modelo, congelamento das previsões, normalização dos provedores com respostas simuladas e o pipeline demo completo. Os testes de paridade precisam do Node.js; sem ele, são pulados (aparecem como `skipped`).

## 10. O que ficou de fora ou degradado (limitações da fonte de dados)

- **Temporada 2027 e histórico ainda não validados com a chave real**: o script checa na primeira execução.
- **football-data.org**: sem cartões, estatísticas, escalações, lesionados e transferências; o desempate por cartões fica sem efeito e as telas mostram aviso. Copa do Brasil e Sul-Americana só via `overrides.json`.
- **Viagens** no fator de cansaço usam "jogos fora nos últimos 14 dias" como aproximação (a API não dá distâncias).
- **Cansaço** só é aplicado aos jogos dos próximos 10 dias (o calendário das outras copas mais à frente não é conhecido).
- **Copas na simulação**: com a fase de grupos em andamento, o mata-mata é sorteado sem respeitar grupos; clubes estrangeiros usam Elo padrão (`elo_externo`). É o elo mais frágil do modelo, e o site mostra quanto da probabilidade depende dele.
- **Clube brasileiro de fora da Série A** nas copas continentais é tratado como estrangeiro (a API não informa o país do clube no jogo).
- **Retrospecto**: calculado com os jogos de Série A do histórico baixado; via API, só para a próxima rodada.
- **Fatores sem validação histórica** (outras competições, desfalques, momento do adversário) mantêm os pesos padrão, porque a API não guarda esses dados para temporadas passadas.
- **Endpoint `teams/statistics`**: não é chamado; tudo o que ele traria é calculado das partidas (economiza 20 chamadas por execução).
- **Exportação PNG/PDF** precisa de internet na primeira visita (html2canvas e jsPDF vêm do cdnjs); depois fica no cache do navegador.

## 11. Problemas comuns

| Sintoma | Causa provável |
|---|---|
| Site mostra "Não foi possível carregar os dados" | arquivo aberto direto do disco (use `python -m http.server`) ou `data/` não gerado |
| `python` abre a Microsoft Store (Windows) | Python não instalado ou fora do PATH: instale pelo python.org marcando *Add python.exe to PATH* |
| Erro ao ativar o `.venv` no PowerShell | política de execução: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| Porta 8000 ocupada | use outra: `python -m http.server 8080` e abra `http://localhost:8080` |
| Painel não mostra as mudanças mais recentes | cache do navegador: recarregue com `Ctrl+F5` (no Mac, `Cmd+Shift+R`) |
| `Acesso negado (401/403)` | chave errada ou ausente no `.env` / Secret |
| "Temporada … não está disponível no seu plano" | plano sem acesso à temporada: teste `--temporada 2026` ou `--demo`, ou mude de plano |
| "Cota da API esgotada" | limite diário atingido; os dados anteriores são mantidos e a próxima execução continua de onde parou |
| Action falha no `git push` | falta *Read and write permissions* em Settings → Actions |

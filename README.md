# Painel do Brasileirão Série A 2027

Site estático e interativo (GitHub Pages) com **5 abas** — Tabela (com recortes), Confrontos, Histórico de posição, Palpites e Previsão estatística — alimentado por arquivos JSON que um único comando gera a partir de uma API oficial de futebol.

- `python rodar_api.py` consulta a API, calcula tudo e grava os JSON em `data/<ano>/`.
- **Vários anos**: o seletor "Temporada" no topo troca entre as temporadas geradas (ex.: 2026 encerrada e 2027 em pré-temporada).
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
calendario.py             # tabela de jogos provisória da pré-temporada (antes da CBF divulgar a oficial)
config/                   # vagas.json, modelo.json, overrides.json, provedor.json, temporadas.json (editáveis)
data/                     # gerado pelo script (vem com dados do modo demo para você já ver o site)
  temporadas.json         #   índice dos anos que o seletor do site mostra
  escudos.json            #   brasões em base64, um arquivo só para todos os anos
  historico/<ano>.json    #   cada temporada passada, compacta (~15 KB): base da régua e do modelo
  2026/, 2027/ …          #   arquivos do painel de cada temporada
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

### 2.4 Obter a chave da API (passo a passo)

O painel funciona sem chave, no modo demo. A chave só é necessária para trocar os dados fictícios pelos reais. Ela é **gratuita** para começar e não pede cartão de crédito.

**a) Criar a conta e copiar a chave**

1. Acesse **https://dashboard.api-football.com** e clique em *Sign up*. Use o seu e-mail e confirme o cadastro pelo link que chega na caixa de entrada (confira também o spam).
2. Entre no painel. O plano **Free** já vem ativo: 100 requisições por dia, zeradas à meia-noite UTC (21h de Brasília).
3. Copie a chave em **Account → My Access**. É um texto longo de letras e números.
4. Guarde a chave como uma senha: **nunca** a cole no `index.html`, em issues, prints ou mensagens. Quem tiver a chave gasta a sua cota.

> Use o cadastro direto no site da API-Football (dashboard.api-football.com), não o da RapidAPI. As chaves são diferentes e o script usa o endereço direto (`v3.football.api-sports.io`).

**b) Colocar a chave no projeto (no seu computador)**

1. Na pasta do projeto, crie o arquivo `.env` a partir do modelo:
   - Windows (PowerShell): `Copy-Item .env.example .env` e depois `notepad .env`
   - macOS / Linux: `cp .env.example .env` e abra o arquivo num editor
2. Cole a chave na linha `API_FOOTBALL_KEY=` (sem espaços nem aspas): `API_FOOTBALL_KEY=abc123...`
3. Salve. O `.env` está no `.gitignore` e **não vai para o GitHub**. Antes de qualquer commit, confira com `git status` que ele não aparece na lista.

**c) Testar a chave**

```bash
python rodar_api.py --temporada 2026 --verbose
```

A primeira coisa que o script faz é checar a conta (`/status`) e se a temporada está liberada no seu plano (`/leagues?id=71&season=2026`). As respostas possíveis:

| O que aparece | O que significa | O que fazer |
|---|---|---|
| `API-Football: plano=Free, uso hoje=N/100, liga=71` e o script segue | chave válida e temporada liberada | nada: siga para a seção 2.5 |
| `Chave ausente` | o `.env` não foi criado ou está com outro nome | repita o passo b (o arquivo se chama exatamente `.env`) |
| `Acesso negado (401/403)` ou `recusou …: token: …` | chave copiada errada ou com espaço | copie de novo em *My Access* e confira o `.env` |
| `recusou …: plan: …` ou `Temporada … não está disponível no seu plano` | o plano gratuito não cobre esse ano | veja "Limites do plano gratuito" abaixo |
| `cota da API esgotada` ou `Orçamento desta execução esgotado` (o script termina com código 2) | as requisições do dia (ou da execução) acabaram | rode de novo depois das 21h de Brasília: o cache guarda o que já veio, então ele continua de onde parou |

**d) Limites do plano gratuito (e quando vale pagar)**

- **100 requisições por dia** (o script para sozinho em 90 por execução, em `config/provedor.json` → `limite_execucao`).
- A **primeira carga é a mais cara**: lista de jogos, detalhes (20 jogos por chamada, ≈ 19 chamadas para 380 jogos), elencos, desfalques, outras competições e o histórico, com uma chamada por temporada passada. No plano gratuito ela pode levar **2 ou 3 dias**: rode uma vez por dia até o aviso de cota sumir. Depois disso, o dia a dia cabe folgado na cota, porque o cache (`cache/`) só busca o que mudou.
- **Alcance histórico:** a API-Football diz que a diferença entre os planos é o volume e o alcance histórico. O gratuito cobre temporadas recentes. Se um ano não estiver liberado, o script avisa, anota em `data/historico/_indisponiveis.json` (tenta de novo em 7 dias) e a régua usa os anos que houver.
- **Plano Pro** (cerca de US$ 19/mês, 7.500 requisições/dia): carrega tudo numa execução só e libera o histórico completo desde 2006. Dá para assinar por um mês, fazer a carga inicial (histórico + `--reconstruir`) e voltar para o gratuito: o que já foi baixado fica salvo em `data/historico/`.
- **Alternativa 100% gratuita:** o **football-data.org** cobre o Brasileirão Série A no plano gratuito (10 requisições/min). Cadastre-se em https://www.football-data.org/client/register, coloque a chave em `FOOTBALL_DATA_KEY=` no `.env` e rode com `--provedor football_data`. Ela traz menos coisas: sem estatísticas de jogadores, desfalques e outras competições. A tela avisa o que ficou de fora.

**e) Levar a chave para o GitHub (só quando for publicar)**

No repositório: **Settings → Secrets and variables → Actions → New repository secret**, nome `API_FOOTBALL_KEY`, valor = a chave. É assim que a automação (seção 2.7) usa a chave sem que ela apareça no código.

### 2.5 Rodar com dados reais

```bash
python rodar_api.py --temporada 2026 2027 --reconstruir   # uma vez: 2026 inteira, rodada a rodada, + 2027
python rodar_api.py                    # dia a dia: só a temporada "padrao" de config/temporadas.json (2027)
python backtest.py                     # calibra o modelo nas temporadas passadas (rode de vez em quando)
```

**Como funcionam os vários anos**

- Cada ano tem a sua pasta `data/<ano>/` e entra no seletor do site. O ano aberto por padrão é o `"padrao"` de `config/temporadas.json`.
- Os anos anteriores ao escolhido são baixados **uma vez** e guardados compactos em `data/historico/<ano>.json`. Nas execuções seguintes, saem do disco, sem requisição. Uma temporada encerrada do próprio painel (ex.: 2026) vira histórico automaticamente.
- `--reconstruir` refaz as previsões de cada rodada já disputada **usando só o que se sabia antes dela**. Essas previsões ficam marcadas como *reconstruídas (retrospectivas)*, separadas das feitas ao vivo. É assim que 2026 ganha o acompanhamento rodada a rodada mesmo sem o painel ter rodado durante o ano.
- **Pré-temporada:** enquanto a API não tiver os jogos de 2027, os 20 clubes vêm de `config/temporadas.json`: os de 2026, menos os que caíram (`saem`) e mais os que subiram (`entram`). A tabela de jogos é **provisória** (sorteio em turno e returno, avisado na tela) e é trocada sozinha pela oficial assim que a API publicar. Confira os nomes em `saem`/`entram` com a grafia da API.
- **Plano da API:** com o plano gratuito, a API-Football pode não liberar 2026 inteira nem os anos antigos. O script avisa qual temporada ficou de fora; o painel funciona com o que houver.

Opções: `--provedor football_data` (alternativa gratuita, precisa de `FOOTBALL_DATA_KEY`), `--forcar` (ignora o cache), `--reconstruir` (recalcula rodadas passadas, rotulado como retrospectivo), `--simulacoes N`, `--verbose` (log detalhado).

A **primeira execução com dados reais demora mais e consome mais requisições**, porque baixa o histórico. As seguintes usam o cache (`cache/`) e buscam só o que mudou.

### 2.5.1 Conferir no seu computador antes de publicar

Nada precisa ir para o GitHub para você ver o painel com os dados reais:

```bash
python rodar_api.py --temporada 2026 2027 --reconstruir   # gera data/2026 e data/2027 com os dados da API
python -m http.server 8000                                # deixe aberto e acesse http://localhost:8000
```

- Troque de ano pelo seletor **Temporada**, no topo. Confira a tabela final de 2026 (campeão e rebaixados), a pré-temporada de 2027 (quem saiu e quem chegou), a régua (aba 1) e o Laboratório de acerto (aba 5).
- Para ver no celular, na mesma rede Wi-Fi: `python -m http.server 8000 --bind 0.0.0.0` e acesse `http://IP-DO-COMPUTADOR:8000` (o IP aparece com `ipconfig` no Windows). Se o Windows perguntar, permita o acesso só na rede privada.
- Para mandar para alguém conferir sem servidor: `python gerar_preview.py` cria `preview.html` (arquivo único, abre com dois cliques).
- Se algo estiver errado (ex.: nome de clube diferente em `config/temporadas.json`), corrija e rode o script de novo. As requisições já feitas ficam no cache.
- **Antes da primeira carga real**, apague as pastas do demo para não publicar dados fictícios junto: `data/2026`, `data/2027`, `data/historico` e `data/temporadas.json`. No Windows (PowerShell): `Remove-Item -Recurse data\2026, data\2027, data\historico, data\temporadas.json`. Elas são recriadas pelo script. Para voltar ao demo depois: `python rodar_api.py --demo --temporada 2026 2027`.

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
2. Opcional, em *Variables*: `PROVEDOR` (`api_football` ou `football_data`). O ano vem de `config/temporadas.json` (`"padrao"`). `TEMPORADA` só é necessária para forçar outro.
3. **Settings → Actions → General → Workflow permissions**: marque *Read and write permissions*.
4. Pronto. A aba **Actions** mostra cada execução. O botão *Run workflow* roda na hora, com as opções de reconstruir e de escolher os anos (ex.: `2026 2027`).

O cache das respostas da API é guardado entre execuções (`actions/cache`), por isso cada rodada da Action busca só o que mudou.

### 2.8 Depois de configurado: o que fazer de vez em quando

- **Nada, no dia a dia**: a Action atualiza os dados e o site sozinha.
- **Uma vez por mês (ou quando mudar algo no modelo)**: `python backtest.py`, para recalibrar os pesos, e depois um commit do `config/modelo.json`.
- **Quando a API não souber de algo** (portões fechados, jogo adiado, lesão não informada, chaveamento de copa): edite `config/overrides.json` (seção 8).
- **Quando sair o regulamento de 2027**: revise `config/vagas.json` (seção 6, "Pendências").
- **Na virada de ano** (ex.: fim de 2027): em `config/temporadas.json`, mude `"padrao"` para 2028 e crie a entrada de 2028 com `base`, `saem` e `entram`. Depois rode `python rodar_api.py --temporada 2027 2028`.

## 3. Guia rápido do painel

| Aba | O que mostra | Como usar |
|---|---|---|
| **1. Tabela** | Classificação com zonas (Libertadores, Sul-Americana, rebaixamento), últimos 5 jogos e variação de posição. Embaixo, a **Mini-liga** (escolha clubes e veja a tabela só dos jogos entre eles, com o quadro "quem venceu quem"), a **projeção de pontos e chances** (régua histórica × modelo) e as estatísticas: artilheiros, assistências, cartões e posse. | **Ver tabela**: "Atual" ou "Após rodada N" (como a tabela estava ao fim daquela rodada). **Recorte**: Geral, 1º turno, 2º turno, Mandante (só jogos em casa) ou Visitante (só jogos fora). Os recortes podem ser combinados com a rodada. O ⓘ de cada linha explica o critério que decidiu a posição. |
| **2. Confrontos** | Os 20 clubes em **duas prateleiras de 10** (1º ao 10º e 11º ao 20º), na ordem atual da tabela, com posição, pontos e uma faixa no topo na cor da zona. | Clique num brasão para ver os jogos, os próximos jogos, a forma e os desfalques do clube. Clique num segundo brasão para ver o confronto direto. Os placares contra o clube selecionado aparecem nos brasões (C = em casa, F = fora). No celular, cada prateleira rola para o lado. |
| **3. Histórico de posição** | Gráfico da posição de cada clube rodada a rodada (ou por data). | À esquerda do gráfico ficam as **posições (1º a 20º)**; à direita, **os 20 clubes na posição atual**. Clique num clube da direita para destacar a linha dele: as outras ficam em cinza. Dá para destacar vários; clique de novo para tirar. "Mostrar todos por igual" volta às 20 linhas coloridas. |
| **4. Palpites** | Seus palpites rodada a rodada e a tabela projetada com eles. | Os palpites ficam salvos só no seu navegador. Exporte em PNG ou PDF para compartilhar. |
| **5. Previsão estatística** | Próximos jogos, Temporada (Monte Carlo), Cenários "E se…", Evolução, Histórico de previsões, Régua histórica, **Laboratório de acerto** e Qualidade do modelo. | Passe o mouse (ou toque) nos **ⓘ** para ver como cada número é calculado. No fim da aba, o rodapé **"Como os cálculos são feitos"** traz o método completo, com as seções da visão atual já abertas. |

Manual completo da Previsão estatística, para quem não é da área de estatística: [docs/manual-previsao-estatistica.md](docs/manual-previsao-estatistica.md).

## 4. Mudanças recentes

### 03/12/2026: pesos dos fatores em percentual

- O peso de cada fator agora é um percentual (os ligados somam 100%): a fatia do efeito total do modelo que cabe a ele. 50% = o fator responde, em média, por metade do efeito.
- Cenários e Laboratório de acerto: barra de 0 a 100%, caixa para digitar, percentual efetivo e multiplicador ao lado, botão "Ajustar para somar 100%" e aviso nos fatores sem dados nos jogos registrados.
- `config/modelo.json` em percentuais, com a nova divisão v2: desempenho 32%, outras competições 2%, casa 48%, desfalques 4%, adversário 1%, últimos anos 12% e retrospecto 1% (backtest 2024–2026: log loss 1,013 contra 1,014 da v1). O `backtest.py` passa a gravar percentuais.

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
  - segue a rodada e o recorte escolhidos em "Ver tabela";
  - a seleção fica salva por temporada neste navegador.

### 02/12/2026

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

**Desempate** (implementado uma vez em `classificacao.py` e espelhado no site; o teste `test_paridade_js.py` garante o mesmo resultado): pontos → vitórias → saldo → gols marcados → confronto direto (**só com exatamente dois clubes empatados** nos critérios anteriores) → menos vermelhos → menos amarelos → sorteio (ordem alfabética provisória). O selo "empate total — sorteio CBF" só aparece com a tabela completa (todos os jogos disputados) e empate em todos os critérios; antes disso a ordem alfabética é só provisória e não ganha selo. O ⓘ de cada linha explica o critério que decidiu a posição. Nos recortes da aba 1 valem os mesmos critérios, com o confronto direto considerando só os jogos do recorte; as zonas só aparecem na visão Geral.

**Motor de vagas** (`vagas.py` + versão JS): cada **clube** dono de rota externa ativa (campeão da Libertadores, campeão e vice da Copa do Brasil, campeão da Sul-Americana) abre uma vaga a mais. **As classificações não se acumulam**: um clube com duas rotas (ex.: campeão da Libertadores e finalista da Copa do Brasil) ocupa uma vaga só e a rota repetida não abre outra. O Brasil manda no máximo `libertadores.max_clubes` (8) clubes. A vaga que o dono de rota teria pela tabela passa para o próximo colocado; donos rebaixados perdem a vaga. **Copa do Brasil:** o campeão vai à fase de grupos e o vice à preliminar, mas o vice **herda a vaga direta** quando o campeão já tem vaga na fase de grupos (G4 da tabela ou outra rota, como o título da Libertadores); a vaga de preliminar que sobra volta para a tabela. Com a final marcada (`"finalistas": [id1, id2]` em `config/overrides.json` → `competicoes_externas.copa_do_brasil`, com `"temporada"` para limitar ao ano), os finalistas já entram como classificados quando o resultado da final não muda as vagas. Na tabela, só ganha selo de destaque quem se classificou fora do Brasileirão; os demais aparecem "pela tabela".

### Pendências a confirmar no regulamento oficial de 2027 (CBF e CONMEBOL)

Ficaram configuráveis em `config/vagas.json`, sem decisão no código:

1. Vagas-base pela tabela (hoje 4 na fase de grupos + 2 na preliminar) e quantas vagas a Copa do Brasil dá.
2. ~~Se o vice da Copa do Brasil herda a vaga direta~~ — confirmado: herda quando o campeão já tem vaga na fase de grupos (`herda_ativo` ligado).
3. Se o rebaixamento anula também as rotas continentais (`rebaixado_perde_vaga`, padrão: sim).
4. Se o campeão da Sul-Americana entra como rota (`ativa: false` por padrão).
5. Quantas vagas da Sul-Americana e onde começam (hoje: 6, logo após a última vaga da Libertadores).
6. Em que fase os clubes da Série A entram na Copa do Brasil (`fase_entrada_serie_a`, hoje 5).

Regra de suspensão usada (`desfalques.py`): 3º amarelo acumulado = 1 jogo; vermelho = pelo menos 1 jogo (penas maiores do STJD não vêm da API — use `overrides.json`); amarelos do jogo da expulsão não acumulam. Confirme no regulamento.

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
- `desfalques`: jogadores fora que a API não conhece (`time_id`, `jogador`, `motivo`, `ate`).
- `competicoes_externas`: chaveamento ou campeão quando a API não traz (exemplos no próprio arquivo).
- `clubes`: corrige **nome, sigla e brasão** que a fonte manda errado. Vale para todos os anos (inclusive o histórico) e é reaplicado a cada atualização, então a API nunca desfaz a correção.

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

- **Temporada 2027 e histórico ainda não validados com a chave real**: o script checa na primeira execução.
- **football-data.org**: sem cartões, estatísticas, escalações, lesionados e transferências; o desempate por cartões fica sem efeito e as telas mostram aviso. Copa do Brasil e Sul-Americana só via `overrides.json`.
- **Viagens** no fator de cansaço usam "jogos fora nos últimos 14 dias" como aproximação (a API não dá distâncias).
- **Cansaço** só é aplicado aos jogos dos próximos 10 dias (o calendário das outras copas mais à frente não é conhecido).
- **Copas na simulação**: com a fase de grupos em andamento, o mata-mata é sorteado sem respeitar grupos; clubes estrangeiros usam Elo padrão (`elo_externo`). É o elo mais frágil do modelo, e o site mostra quanto da probabilidade depende dele.
- **Clube brasileiro de fora da Série A** nas copas continentais é tratado como estrangeiro (a API não informa o país do clube no jogo).
- **Retrospecto**: calculado com os jogos de Série A do histórico baixado; via API, só para a próxima rodada.
- **Fatores sem validação histórica** (outras competições, desfalques, momento do adversário) mantêm os pesos padrão, porque a API não guarda esses dados para temporadas passadas. Para outras competições e desfalques, a `influencia_ref` é uma estimativa (`influencia_ref_estimada`).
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

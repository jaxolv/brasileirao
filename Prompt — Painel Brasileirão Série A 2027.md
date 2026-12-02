# Prompt para o agente: Painel Interativo do Brasileirão Série A 2027

Prompt pronto para colar no agente de desenvolvimento web. Tudo abaixo da linha é o prompt.

---

## 1. Papel e objetivo

Você é um engenheiro full stack sênior (Python + JavaScript puro). Construa um projeto completo, pronto para publicar, que:

1. Roda com um único comando, `python rodar_api.py`, que consulta uma API de futebol e gera arquivos JSON atualizados do **Campeonato Brasileiro Série A 2027**, rodada a rodada.
2. Publica no **GitHub Pages** um site estático e interativo com **6 abas** (descritas na seção 7), em português do Brasil.
3. Inclui um modelo estatístico de previsão que recalcula cenários a cada atualização, para que eu veja as probabilidades mudando ao longo da temporada.

Entregue arquivos completos e funcionais, não trechos. Não invente dados: se a API não trouxer um campo, grave `null` e mostre "—" na tela.

## 2. Decisões de arquitetura (obrigatórias)

- **Site estático, sem build e sem framework**: `index.html` com CSS e JS inline (JavaScript puro). Única exceção: bibliotecas de exportação (html2canvas e jsPDF) carregadas de `cdnjs.cloudflare.com` com versão fixa.
- **Os dados vêm de JSON estáticos** em `data/`, gerados pelo Python. O navegador nunca chama a API de futebol (evita expor a chave e problemas de CORS).
- **Chave de API** só em `.env` (local) e em *GitHub Secrets* (automação). Crie `.gitignore` com `.env` e `cache/`.
- **Brasões em base64**: o script baixa o brasão de cada clube uma única vez (URL fornecida pela API), redimensiona para \~96 px, converte para WebP (fallback PNG) com Pillow e grava `data/escudos.json` no formato `{ "<id_time>": "data:image/webp;base64,..." }`. O site não faz nenhum download de imagem.
- **Nada de times fixos no código.** Os 20 clubes de 2027 só serão conhecidos depois do fim da Série B 2026; leia times, rodadas e calendário da API.
- **Atualização incremental e idempotente**: guarde em `cache/` o que já foi baixado e só busque partidas novas ou que mudaram de status. Respeite limites de requisições (contador no log, retry com backoff exponencial, tratamento de HTTP 429).
- **Fuso horário**: converta todas as datas de UTC para `America/Sao_Paulo`; formato `dd/mm/aaaa HH:mm`.
- **Automação**: crie `.github/workflows/atualizar.yml` que roda `python rodar_api.py` por cron (a cada 30 min em dias de jogo e 1x ao dia nos demais), faz commit dos JSON alterados e deixa o Pages publicar.
- Dependências Python mínimas: `requests`, `Pillow`, `python-dotenv`, `pytest`. Gere `requirements.txt`.

## 3. Fontes de dados

**Não use SofaScore nem Flashscore como fonte principal.** Nenhum dos dois tem API pública oficial; os endpoints que existem são não documentados, mudam sem aviso, têm bloqueio anti-bot e raspá-los costuma violar os termos de uso. Use APIs oficiais, com uma camada de abstração para eu poder trocar de provedor:

- `providers/base.py`: interface comum e esquema normalizado (seção 5).
- `providers/api_football.py` (**provedor principal**): API-Football / API-Sports, base `https://v3.football.api-sports.io`, autenticação pelo header `x-apisports-key`. O Brasileirão Série A costuma ser `league=71`; confirme com `GET /leagues?country=Brazil` e `season=2027`. Endpoints a usar: `fixtures`, `fixtures/statistics` (posse, chutes, escanteios, faltas), `fixtures/events` (gols e cartões), `fixtures/lineups`, `fixtures/players`, `standings` (apenas para validar a minha classificação), `players/topscorers`, `players/topassists`, `players/topyellowcards`, `players/topredcards`, `injuries`, `transfers`, `teams/statistics`, `fixtures?team={id}&last=7` (últimos jogos em todas as competições) e `fixtures/headtohead`. O plano gratuito tem 100 requisições/dia e limita as temporadas disponíveis; o plano Pro é US$ 19/mês com 7.500/dia. **Antes de codar, valide com a minha chave se `season=2027` está liberada no meu plano** e me avise.
- `providers/football_data.py` (**alternativa gratuita**): football-data.org, código `BSA`, 10 req/min, placares com atraso. Cobre classificação, partidas e artilharia, mas não traz cartões, estatísticas de jogo nem escalações no plano gratuito. Se for o único provedor, as abas que dependem desses dados devem degradar com aviso claro na tela (por exemplo, "posse de bola indisponível nesta fonte").
- Opcional: Sportmonks (teste gratuito de 14 dias) como terceiro provedor.
- Para anos anteriores, busque as classificações finais de 2024, 2025 e 2026 (poucas chamadas) e guarde em `data/historico_anos.json`.

**Orçamento de requisições**: calcule e imprima no log quantas chamadas cada execução fez. Uma temporada completa (380 jogos) exige aproximadamente 760 a 1.140 chamadas de estatísticas e eventos no total, distribuídas ao longo do ano, e isso deve caber no plano escolhido graças ao cache incremental.

**Modos extras do script** (obrigatórios):

- `python rodar_api.py --temporada 2026`: roda com a temporada real anterior, para eu testar o site enquanto 2027 não começou.
- `python rodar_api.py --demo`: gera uma temporada sintética (clubes fictícios, brasões geométricos gerados em código, rodadas parciais) para testar a interface sem chave.
- `--provedor api_football|football_data` e `--forcar` (ignora cache).

## 4. Arquivos de dados gerados (contrato)

Todos em `data/`, JSON UTF-8, chaves em português:

- `meta.json`: temporada, `atualizado_em`, `rodada_atual`, `total_rodadas` (38), provedor, requisições usadas.
- `times.json`: id, nome, sigla, cidade, estádio, cores.
- `escudos.json`: brasões em base64 (seção 2).
- `partidas.json`: por partida: id, rodada, data, status (`agendado`, `ao_vivo`, `encerrado`, `adiado`), mandante\_id, visitante\_id, gols\_mandante, gols\_visitante, estádio, árbitro, `estatisticas` (posse, chutes, chutes no gol, escanteios, faltas, amarelos, vermelhos, por time), `eventos` (gols com jogador, minuto e tipo; cartões com jogador e minuto).
- `artilheiros.json`, `assistencias.json`, `cartoes.json` (jogadores e times).
- `forma_externa.json`: últimos 7 jogos de cada clube em **todas** as competições (Copa do Brasil, Libertadores, Sul-Americana, estaduais, Copa do Nordeste etc.), com competição, data, adversário, placar e mando.
- `desfalques.json`: lesionados e suspensos por clube e jogadores vendidos. **Suspensões são calculadas pelo script** a partir dos cartões (3º amarelo acumulado e vermelhos), pois a API não traz isso pronto.
- `historico_anos.json`: desempenho final de 2024, 2025 e 2026.
- `historico_probabilidades.json`: um *snapshot* das probabilidades do modelo a cada execução (rodada, data, probabilidades por clube). É a base do gráfico de evolução da aba 6.
- `config/overrides.json` (editável por mim): ajustes manuais, como jogos com portões fechados, mando neutro ou torcida única, desfalques que a API não conhece e jogos adiados com nova data.
- `config/vagas.json`: regras de vagas e zonas da tabela (seção 5.1: vagas-base pela tabela, rotas externas por títulos e finais, rebaixamento em 17–20). Confirme no regulamento de 2027 e mantenha configurável.
- `config/modelo.json`: pesos do modelo (seção 8).

* `historico_previsoes.json`: **registro imutável** das previsões do modelo, uma entrada por partida e por versão pré-jogo (rodada, `gerado_em`, hash do `modelo.json` usado, pesos, λ de cada lado, probabilidades de vitória/empate/derrota, placar mais provável, 5 placares mais prováveis e contribuição de cada fator). Depois do jogo o script preenche `resultado` e as métricas de acerto. Nada é reescrito depois do apito inicial (detalhes na seção 8).

- `competicoes_externas.json`: estado da Libertadores, da Sul-Americana e da Copa do Brasil (chaveamento, jogos restantes, finalistas, campeões, `status` `indefinido` ou `definido`) e a situação de cada clube da Série A nelas.
- `historico_temporadas.json`: para cada temporada de 2006 até a anterior, pontos, posição, aproveitamento e saldo de cada clube após cada rodada, e o desfecho final (campeão, G4, rebaixado). Detalhes na seção 8.

## 5. Regras da classificação (implementar uma única vez e reutilizar em todas as abas)

Pontuação: vitória 3, empate 1, derrota 0. Critérios de desempate, nesta ordem:

1. Pontos.
2. Maior número de vitórias.
3. Maior saldo de gols.
4. Maior número de gols marcados.
5. **Confronto direto**: soma de pontos nos jogos entre os clubes. **Vale somente quando exatamente dois clubes estão empatados nos critérios 1 a 4.** Com três ou mais clubes empatados, pule este critério. Considere apenas os jogos já realizados entre os dois; se nenhum foi jogado, o critério empata.
6. Menor número de cartões vermelhos.
7. Menor número de cartões amarelos.
8. Empate total: sorteio da CBF. Mantenha ordem alfabética provisória e marque o clube com um selo "empate total — sorteio CBF".

Implemente `classificar(partidas, filtro)` em Python (`classificacao.py`, para validação) e em JavaScript (no site), com o mesmo resultado. Crie testes `pytest` cobrindo: desempate por vitórias, por saldo, por gols, confronto direto entre dois clubes, confronto direto ignorado com três clubes, cartões e empate total. Em cada linha da tabela, um *tooltip* deve explicar qual critério decidiu a posição.

Colunas: Pos, brasão, clube, P, J, V, E, D, GP, GC, SG, CA, CV, aproveitamento %, últimos 5 jogos (bolinhas V/E/D), variação de posição desde a rodada anterior. Colorir as faixas conforme `vagas.json`.

### 5.1 Vagas continentais e rebaixamento (motor de vagas)

As zonas da tabela **não são faixas fixas por posição**: são calculadas por um motor de vagas (`vagas.py` e uma versão equivalente em JavaScript, com os mesmos testes) a partir de `config/vagas.json` e de `data/competicoes_externas.json`. As zonas aparecem na visão Geral da aba 1 e nas simulações; nos recortes da aba 5 (turno, mandante, visitante) não há zonas.

**Calendário de referência**: as vagas do Brasileirão 2027 valem para a Libertadores e a Sul-Americana de 2028, e os rebaixados jogam a Série B de 2028. Os títulos e finais que mexem nas vagas são os de 2027 (Libertadores, Sul-Americana e Copa do Brasil). Todos os 20 clubes da Série A entram na Copa do Brasil na fase 5 (valor em `copa_do_brasil.fase_entrada_serie_a`, a confirmar no regulamento de 2027); use isso ao montar a forma recente de cada clube.

**Valores iniciais** (todos em `vagas.json`, marcados "confirmar"):

- Libertadores pela tabela: 1º ao 4º na fase de grupos; 5º e 6º na fase preliminar.
- Sul-Americana pela tabela: 6 vagas, começando logo após a última vaga da Libertadores (inicialmente 7º ao 12º).
- Rebaixamento: 17º ao 20º, sempre fixo.
- Rotas externas à tabela: campeão da Libertadores (fase de grupos); campeão da Copa do Brasil (fase de grupos) e vice (fase preliminar); campeão da Sul-Americana (fase de grupos, rota ativável).

**Algoritmo** (cada rota externa ativa cria uma vaga a mais para o Brasil):

1. Vagas totais na Libertadores = vagas-base da tabela (4 + 2) + número de rotas externas ativas.
2. Cada rota tem um dono (um clube). O dono é **válido** se não estiver entre os rebaixados (17º ao 20º): quem cai para a Série B perde a vaga conquistada nas copas (`rebaixado_perde_vaga`, padrão verdadeiro).
3. Os donos válidos entram na Libertadores **uma vez só**. Um clube com mais de uma rota ocupa uma única vaga, e a rota repetida volta para a tabela (passo 4).
4. As vagas que sobram (rota repetida, dono rebaixado ou dono que já seria classificado pela tabela) vão para a tabela, em ordem de posição, **pulando** os clubes já classificados por rota externa. É assim que o G6 vira G7, G8 e assim por diante.
5. Fases: as vagas de fase de grupos (4 da tabela mais as rotas de grupos) são preenchidas primeiro, depois as preliminares. O dono de uma rota de grupos entra na fase de grupos; o dono da rota preliminar entra na preliminar, salvo se também tiver rota de grupos.
6. Sul-Americana: as próximas 6 posições depois da última vaga da Libertadores, também pulando clubes já classificados à Libertadores (por isso "7º ao 12º" vira "8º ao 13º", ou "8º, 9º, 10º, 12º, 13º e 14º" quando o dono da rota está no meio da faixa).
7. Rebaixamento: sempre 17º ao 20º.

**Casos de teste obrigatórios** (clubes fictícios, base 4 + 2, Sul-Americana com 6 vagas; confira cada resultado também à mão):

- Só o campeão da Libertadores ativo, dono em 1º: Libertadores do 1º ao 7º (grupos do 1º ao 5º, preliminar 6º e 7º), Sul-Americana do 8º ao 13º.
- Só os dois finalistas da Copa do Brasil, um em 2º e outro em 18º: o de 2º já tem vaga pela tabela e o de 18º perde a dele, então a Libertadores vai do 1º ao 8º e a Sul-Americana do 9º ao 14º.
- Só os dois finalistas, um em 11º e outro em 18º: Libertadores do 1º ao 7º mais o clube do 11º; Sul-Americana no 8º, 9º, 10º, 12º, 13º e 14º.
- Propriedades que valem sempre: a Libertadores tem exatamente vagas-base mais rotas ativas; os rebaixados são sempre 17º ao 20º; nenhum clube aparece em duas zonas.

**Exibição**: cabeçalho "Vagas do Brasileirão para a Libertadores: G{n}" calculado, cor da zona em cada linha e um selo com a origem da vaga ("pela tabela", "via Copa do Brasil", "título da Libertadores", "título da Sul-Americana", "vaga herdada"). O tooltip explica quais rotas abriram vagas. Zonas que dependem de rota ainda indefinida (final não disputada) ganham borda tracejada e o aviso "pode mudar". Mostrar também a diferença de pontos até a linha de corte de cada zona.

**Pendências a confirmar no regulamento oficial da CBF e da CONMEBOL de 2027** (expor em `vagas.json` e no README, sem decidir sozinho): (1) vagas-base da tabela e quantas vagas a Copa do Brasil dá; (2) se o vice herda a vaga direta quando o campeão já está classificado à fase de grupos; (3) se o rebaixamento anula também as rotas continentais (padrão: sim); (4) se o campeão da Sul-Americana entra como rota; (5) quantas vagas da Sul-Americana e onde começam; (6) fase de entrada na Copa do Brasil.

## 6. Interface geral

- Mobile-first, responsivo, tema claro/escuro automático, acessível (contraste, foco visível, navegação por teclado), todo texto em pt-BR.
- Cabeçalho com "Atualizado em dd/mm/aaaa HH:mm" e rodada atual. Tratamento de erro amigável se algum JSON faltar.
- Gráficos em **SVG escrito à mão**, sem bibliotecas.
- Clicar em uma partida abre um modal com placar, eventos (gols e cartões com minuto), posse de bola e estatísticas detalhadas.
- **Painel complementar "Estatísticas"** (não conta como aba), acessível na aba 1: artilheiros, assistências, cartões amarelos e vermelhos (jogadores e clubes) e posse média por clube.

## 7. As 6 abas

**Aba 1 — Tabela**: classificação padrão completa (seções 5 e 5.1, com zonas e selos de vaga), com rodada selecionável para ver a tabela "como estava" naquele ponto.

**Aba 2 — Confrontos**: grade com os 20 brasões. Ao clicar em um clube, destacar nessa tela seus jogos anteriores (resultado, mando, adversário, placar, cor de V/E/D) e os próximos (data, adversário, mando). Clique em um segundo brasão mostra o confronto direto entre os dois na temporada.

**Aba 3 — Histórico de posição**: gráfico de linhas com eixo Y invertido (1º no topo, 20º embaixo) e faixas coloridas das zonas. Dois modos alternáveis:

- **Por rodada**: a posição do clube após cada rodada N (considera jogos já realizados com rodada ≤ N; mostrar quando algum clube tem menos jogos por adiamento).
- **Por data**: reconstrói a classificação a cada data em que houve jogo, para refletir jogos adiados. Seleção múltipla de clubes (o selecionado em destaque, os demais esmaecidos), tooltip com posição, pontos e jogos, e brasão no fim da linha.

**Aba 4 — Palpites**: navegar por todas as rodadas com calendário já definido; digitar placares nos jogos ainda não realizados; ver a tabela projetada (resultados reais + meus palpites) ao lado da real, com setas de variação de posição. Salvar em `localStorage`, botão "limpar". Campo "Palpites de \_\_\_" para o nome. **Exportar em PDF (jsPDF) e em imagem PNG (html2canvas)** contendo os palpites da(s) rodada(s) e a tabela projetada.

**Aba 5 — Recortes**: a mesma tabela da aba 1, com seletor: **Geral | 1º turno (rodadas 1–19) | 2º turno (20–38) | Mandante | Visitante**. Os desempates seguem as mesmas regras, aplicando o confronto direto apenas aos jogos dentro do recorte.

**Aba 6 — Previsão estatística**: seção 8, inclusive o histórico de previsões por rodada.

## 8. Modelo de previsão (aba 6)

Transparente, explicável e calibrável. Parâmetros em `config/modelo.json`, nada "escondido" no código.

**Base**: gols esperados (λ) de mandante e visitante por modelo de Poisson bivariado com correção de Dixon-Coles para placares baixos. Força de ataque e defesa por clube com decaimento exponencial no tempo, combinada com um rating Elo e com *prior* dos últimos 3 anos. No início da temporada o *prior* domina, com encolhimento (shrinkage) proporcional a `jogos/(jogos+k)`.

**Fatores, cada um com peso configurável e liga/desliga** (multiplicadores de λ):

1. **Posição e desempenho no ano e nos últimos 5–7 jogos** do campeonato (pontos, saldo, chutes no gol como proxy de xG).
2. **Outras competições simultâneas**: resultados e placares dos últimos jogos em Copa do Brasil, Libertadores, Sul-Americana, estaduais e Copa do Nordeste (via `forma_externa.json`), mais **cansaço**: dias desde o último jogo, jogos nos últimos 14 dias e viagens.
3. **Fator casa**: vantagem de mando **estimada dos dados do próprio campeonato**, não um número fixo, com ajuste por clube (desempenho como mandante e visitante, com encolhimento) e **modificador de torcida** vindo de `overrides.json` (portões fechados, mando neutro, torcida única).
4. **Desfalques**: importância do jogador = participação em gols e assistências, minutos e pontos por jogo do time com e sem ele (com encolhimento). Aplicar a lesionados, suspensos (calculados dos cartões) e vendidos. Goleiro titular tem tratamento próprio.
5. **Desempenho recente do adversário** (últimos 7 jogos, incluindo outras competições).
6. **Desempenho nos últimos anos** (2024–2026, com peso decrescente).

**Saídas por partida**: λ de cada lado, probabilidades de vitória/empate/derrota, placar mais provável, os 5 placares mais prováveis e uma **explicação por fator** (gráfico em cascata mostrando quanto cada fator moveu a previsão). Confiança baixa quando os dados forem escassos.

**Simulação da temporada**: Monte Carlo com 10.000 simulações do restante do campeonato, em *Web Worker* para não travar a tela, usando os critérios da seção 5 (aplique o desempate completo, porque nas linhas de corte (rebaixamento e fim das zonas) o confronto direto e os cartões decidem; só simplifique se medir a diferença nas probabilidades e documentar). Resultados: probabilidade de título, de vaga na Libertadores (fase de grupos e qualquer fase), de vaga na Sul-Americana e de rebaixamento por clube, sempre passando cada simulação pelo motor de vagas da seção 5.1; pontos finais esperados; mapa de calor da distribuição de posições.

**Cenários interativos** (o ponto central desta aba):

- Sliders para os pesos de cada fator e toggles para ligá-los e desligá-los, com recálculo imediato.
- "E se...": fixar o resultado de uma partida futura, ou marcar um jogador como desfalque, e ver o efeito nas probabilidades.
- Comparação lado a lado entre cenário-base e cenário alterado.
- **Gráfico de evolução**: probabilidades de cada clube ao longo das rodadas, lido de `historico_probabilidades.json`.

**Calibração**: crie `backtest.py` que roda o modelo em modo *walk-forward* nas temporadas passadas disponíveis, mede Brier score e log loss contra bases simples (sempre mandante, só Elo) e ajusta os pesos em `modelo.json`. Mostre na aba um cartão "Qualidade do modelo" com esses números e um aviso: previsões são estimativas probabilísticas, não garantias, e não constituem recomendação de apostas.

**Histórico de previsões por rodada (acompanhamento)**: a aba 6 ganha uma visão "Histórico" para eu ver o que o modelo gerou em cada rodada e se as previsões estão se concretizando.

- **Congelamento antes do jogo**: a cada execução, `rodar_api.py` grava em `historico_previsoes.json` a previsão de toda partida ainda não iniciada. Guarde a primeira versão e a última antes do apito inicial, e nunca sobrescreva uma previsão depois que o jogo começou, para não haver retrospecto enviesado. Cada registro leva o hash e os pesos do `modelo.json` usado.
- **Fechamento**: ao encerrar a partida, o script grava o placar real e calcula acerto do resultado (V/E/D), acerto do placar exato, erro em gols, Brier score e log loss da partida.
- **Tela por rodada**: seletor de rodada e, por jogo, previsão vs. resultado real com ✓ ou ✗, barra de probabilidades, placar previsto vs. real, confiança do modelo e a explicação por fator daquela época. Resumo da rodada: % de acerto do resultado, placares exatos, Brier e log loss.
- **Acumulado da temporada**: gráfico de linhas com o % de acerto acumulado por rodada, ao lado das bases de comparação (sempre mandante e só Elo), e **gráfico de calibração** (probabilidade prevista por faixa × frequência observada), exibido a partir de 50 jogos encerrados.
- **Esperado vs. real por clube**: pontos esperados pelo modelo nos jogos já disputados contra os pontos conquistados, para ver quem está acima ou abaixo do esperado, e a projeção de pontos finais de cada rodada contra o que de fato aconteceu depois.
- **Filtros**: por clube, mandante/visitante, faixa de confiança e versão do modelo. Se eu mudar os pesos, a versão anterior continua no histórico, identificada. Pode haver um botão "reprocessar com o modelo atual", mas rotulado como retrospectivo, nunca como previsão feita na época.
- **Meus palpites (aba 4)**: o mesmo painel mostra, em série separada, o acerto dos palpites que salvei, quando houver, para comparar meu desempenho com o do modelo.
- Tudo em SVG e calculado a partir dos JSON, sem chamar a API.

**Estatísticas ampliadas da aba 6**

**Probabilidades rodada a rodada**: a cada execução, `historico_probabilidades.json` guarda, por clube, a probabilidade de título, de Libertadores em fase de grupos, de qualquer vaga na Libertadores, de Sul-Americana e de rebaixamento, além de pontos e posição esperados. Telas: um gráfico de linhas por clube para cada uma de três probabilidades (título, Libertadores, rebaixamento), com seleção de clubes. Clicar em uma rodada mostra o que mudou: as maiores variações e os jogos que as causaram.

- Cada simulação sorteia também o desfecho das rotas externas ainda indefinidas (Copa do Brasil, Libertadores e Sul-Americana), com mata-mata de ida e volta e mando, usando Elo e os λ do modelo. O chaveamento vem da API (`competicoes_externas.json`); se não vier, use cenários manuais em `overrides.json` e avise na tela.
- Se o projeto começar no meio da temporada, `--reconstruir` recalcula as rodadas passadas usando apenas os dados disponíveis até cada uma, e essas linhas ficam rotuladas "reconstruído (retrospectivo)", nunca como previsão feita na época.
- Mostre o erro de Monte Carlo (com 10.000 simulações, cerca de ±0,5 ponto percentual em probabilidades perto de 50%).

**Confronto direto por rodada**: para cada partida da rodada, probabilidade de vitória do mandante, empate e vitória do visitante, placar mais provável e o retrospecto entre os dois clubes (últimos 10 jogos, via `fixtures/headtohead`). O retrospecto entra no modelo como fator fraco, com peso baixo, encolhimento forte e liga/desliga em `modelo.json`.

**Régua histórica (temporadas anteriores)**:

- **Coleta**: de 2006 até a temporada anterior (20 clubes e 38 rodadas; 2003 a 2005 tiveram outro formato e ficam fora). Uma chamada `fixtures` por temporada traz todas as partidas; `historico_temporadas.py` reconstrói rodada a rodada pontos, posição, aproveitamento e saldo, e o desfecho final (campeão, G4, rebaixado). Verifique a cobertura da API por temporada (campo `coverage` em `/leagues`) e confira o que o seu plano libera; onde faltar, complemente com CSV público ou avise na tela. Sinalize a temporada de 2020 por seu calendário atípico.
- **Régua visual**: por rodada, faixas (mínimo, mediana e máximo) de pontos dos campeões, dos clubes que terminaram no G4, do 16º colocado (linha de corte) e dos rebaixados, com a linha de cada clube atual por cima e o número de temporadas usadas.
- **Probabilidade histórica** (`P_hist`): regressão logística regularizada, com poucas variáveis (rodada, pontos, aproveitamento, diferença de pontos para o 16º e para o 1º e o 4º, posição), treinada nas temporadas anteriores e validada deixando uma temporada de fora de cada vez (*leave-one-season-out*). A amostra é pequena (cerca de 80 rebaixados e 20 campeões em 20 temporadas): mostre intervalos e o n, e nunca use `P_hist` como previsão isolada.
- **Combinação**: `P_final` combina `P_sim` (Monte Carlo) e `P_hist` por empilhamento (*stacking*), com pesos aprendidos no backtest para minimizar log loss e Brier, e não uma média fixa. A tela mostra as três (simulação, histórica e combinada) e o peso usado.

## 9. Entregáveis

```
rodar_api.py
providers/ (base, api_football, football_data)
classificacao.py
vagas.py (motor de vagas)
historico_temporadas.py
modelo.py
backtest.py
config/ (vagas.json, modelo.json, overrides.json)
data/ (gerado)
tests/
index.html
requirements.txt
.env.example
.gitignore
.github/workflows/atualizar.yml
README.md
```

O `README.md` em pt-BR deve ter o passo a passo: obter a chave da API, criar `.env`, instalar dependências, rodar `python rodar_api.py`, testar com `--demo` e `--temporada 2026`, configurar o GitHub Pages e cadastrar o *Secret* da Action.

## 10. Ordem de trabalho (rode os testes a cada etapa)

1. Provedores, esquema normalizado, cache, modo `--demo` e geração dos brasões em base64.
2. Desempate e motor de vagas (Python + JS) com testes.
3. Abas 1 e 5.
4. Aba 2.
5. Aba 3.
6. Aba 4 com exportação em PDF e PNG.
7. Régua histórica, modelo, simulação e aba 6; depois `backtest.py`.
8. GitHub Actions e README.

## 11. Critérios de aceite

- `python rodar_api.py --demo` gera os JSON e o site abre com as 6 abas funcionando, sem erros no console.
- A classificação do site bate com a do provedor, ou a divergência é explicada pelo critério de desempate.
- Todos os testes de desempate passam.
- O site funciona offline depois de carregado, com brasões embutidos em base64.
- Nenhuma chave de API no repositório.
- Cada atualização acrescenta um *snapshot* em `historico_probabilidades.json` e o gráfico da aba 6 reflete isso.
- Ao final, liste o que ficou de fora ou degradado por limitação da fonte de dados.

* Depois que um jogo termina, o histórico mostra a previsão congelada (inalterada desde antes do apito) ao lado do resultado real, com as métricas de acerto.
* Alterar `modelo.json` cria uma nova versão no histórico sem reescrever as previsões antigas.

- O motor de vagas passa nos testes da seção 5.1, e o cabeçalho da tabela mostra o G{n} correto quando uma rota externa muda.
- Os gráficos de probabilidade de título, Libertadores e rebaixamento mostram uma linha por rodada para cada clube, sem buracos, e o Monte Carlo mostra seu erro.
- A régua histórica mostra as faixas de campeões e rebaixados por rodada, com o número de temporadas usadas.

## 12. Como os cálculos se encaixam

Os cálculos formam uma cadeia, e cada etapa usa a anterior:

1. **Ingestão**: partidas, estatísticas, eventos, forma em outras competições, desfalques, competições externas e temporadas anteriores.
2. **Classificação com desempate** (seção 5): a única fonte de verdade para tabela, recortes, histórico de posição, palpites e simulação.
3. **Motor de vagas** (5.1): transforma a posição final em destino (Libertadores, preliminar, Sul-Americana ou rebaixamento) conforme as rotas externas.
4. **Força dos clubes**: Dixon-Coles com decaimento no tempo, Elo e *prior* dos últimos anos, ajustados pelos seis fatores da seção 8.
5. **Partida**: λ de cada lado, probabilidades de vitória, empate e derrota, e placares prováveis.
6. **Simulação**: sorteia os jogos restantes e as rotas externas indefinidas, aplica o desempate completo e o motor de vagas, e devolve as probabilidades por clube.
7. **Régua histórica**: `P_hist` a partir das 20 temporadas anteriores.
8. **Combinação**: `P_final` por empilhamento, com um *snapshot* por rodada para os gráficos.
9. **Prestação de contas**: previsões congeladas antes do jogo, fechadas com o resultado, com Brier, log loss, calibração e esperado vs. real; o `backtest.py` reajusta os pesos e cria uma nova versão do modelo.

**Pontos de atenção, que o agente deve tratar e documentar**:

- **Regras de vagas incertas**: as pendências da seção 5.1 mudam os números de Libertadores e Sul-Americana. Por isso ficam em configuração, não no código.
- **Rotas externas indefinidas**: até as finais, a probabilidade de Libertadores depende de simular Copa do Brasil, Libertadores e Sul-Americana, que são o elo mais frágil do modelo. Mostre sempre quanto da probabilidade vem desses cenários.
- **Amostra histórica pequena**: com 20 temporadas, o risco é sobreajuste. Poucas variáveis, regularização e validação por temporada.
- **Dupla contagem**: pontos entram no modelo de Poisson e na régua histórica. Por isso a combinação é empilhada e calibrada, não somada.
- **Empates nas linhas de corte**: o desempate completo (incluindo confronto direto e cartões) decide justamente as zonas de Libertadores e rebaixamento.
- **Insumos incompletos**: lesões, suspensões, transferências e forma externa dependem de dados parciais. Marque a confiança como baixa quando faltarem e permita ajuste manual.
- **Retrospectivo não é previsão**: tudo o que for reconstruído depois do fato leva rótulo próprio e fica fora das métricas de acerto.
- **Aviso**: as probabilidades são estimativas, não garantias nem recomendação de apostas.

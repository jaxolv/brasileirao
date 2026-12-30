# Manual da seção "Previsão estatística"

Guia para usar a seção **Previsão estatística** do painel sem precisar saber estatística. Explica o que cada tela mostra, como mexer nela, como os números são calculados e o que o modelo leva em conta (e o que ele **não** leva).

> **Aviso:** as previsões são estimativas de probabilidade, não garantias, e não são recomendação de apostas.

---

## Sumário

1. [Cinco ideias para entender tudo o resto](#1-cinco-ideias-para-entender-tudo-o-resto)
2. [Como o modelo pensa, em 4 passos](#2-como-o-modelo-pensa-em-4-passos)
3. [O que o modelo considera: os 7 fatores](#3-o-que-o-modelo-considera-os-7-fatores)
4. [O que o modelo NÃO considera](#4-o-que-o-modelo-não-considera)
5. [De onde vêm os dados e quando atualizam](#5-de-onde-vêm-os-dados-e-quando-atualizam)
6. [As 8 visões da seção, uma a uma](#6-as-8-visões-da-seção-uma-a-uma)
7. [Como saber se o modelo está acertando](#7-como-saber-se-o-modelo-está-acertando)
8. [Receitas prontas: "quero saber…"](#8-receitas-prontas-quero-saber)
9. [Armadilhas de interpretação](#9-armadilhas-de-interpretação)
10. [Bônus: o quadro de projeção na seção Tabela](#10-bônus-o-quadro-de-projeção-na-seção-tabela)
11. [Problemas comuns](#11-problemas-comuns)
12. [Glossário](#12-glossário)
13. [Onde ficam as coisas (para quem for mexer no projeto)](#13-onde-ficam-as-coisas-para-quem-for-mexer-no-projeto)

---

## 1. Cinco ideias para entender tudo o resto

### 1.1 Probabilidade (ou "chance")

"O mandante tem **60%** de chance de vencer" quer dizer: **se esse mesmo jogo fosse disputado 10 vezes, nas mesmas condições, o mandante ganharia mais ou menos 6.** Nas outras 4, empataria ou perderia.

Por isso:

- 60% **não** é "vai ganhar". Um time com 60% perde ou empata 4 em cada 10 vezes. Quando isso acontece, o modelo **não errou**: aconteceu uma das 4.
- Só dá para dizer se o modelo é bom olhando **muitos jogos juntos** (veja a [seção 7](#7-como-saber-se-o-modelo-está-acertando)).

### 1.2 Gols esperados (o "λ", lê-se "lambda")

É a **média** de gols que um time deve marcar naquele jogo. "Gols esperados 1,60 x 1,00" quer dizer que, em média, o mandante faria 1,6 gol e o visitante 1,0.

Hoje, a média da liga é de **cerca de 1,26 gol por time por jogo**. Um time com λ acima disso está melhor que a média naquele jogo; abaixo, pior.

### 1.3 Simulação (o "Monte Carlo")

Para responder "qual a chance de o meu time ser campeão?", o computador **joga o resto do campeonato 10.000 vezes**. Em cada vez, sorteia o placar de cada jogo que falta, usando as chances de cada placar. No fim de cada "campeonato imaginário", monta a tabela com todos os critérios de desempate.

Se o clube terminou em 1º em 2.300 das 10.000 vezes, a chance de título é **23%**.

Como é um sorteio, existe uma pequena margem de erro: **cerca de ±1 ponto percentual** quando a chance está perto de 50%, e menos ainda quando está perto de 0% ou de 100%. Ou seja, 23% e 24% são, na prática, a mesma coisa.

### 1.4 Ponto percentual (p.p.) não é a mesma coisa que %

Se a chance de queda foi de **10% para 15%**:

- subiu **5 p.p.** (pontos percentuais): é a diferença simples, 15 − 10;
- subiu **50%** em termos relativos: 5 é metade de 10.

O painel usa **p.p.** quando mostra diferenças, para não confundir.

### 1.5 Encolhimento: "com poucos dados, desconfie"

Um time que venceu os 3 primeiros jogos por 3 x 0 não é, necessariamente, o melhor do Brasil. Foram só 3 jogos.

Por isso o modelo **puxa os números para a média quando há poucos dados**, e solta essa "rédea" aos poucos, conforme os jogos se acumulam. Isso se chama **encolhimento**. Ele aparece em quase todos os fatores e é o motivo de o modelo parecer "conservador" no começo do campeonato.

---

## 2. Como o modelo pensa, em 4 passos

```
 Dados (resultados, chutes, lesões, copas, anos anteriores…)
        │
        ▼
 1. Força de cada time  ──  7 fatores, cada um com um peso em % (somam 100%)
        │
        ▼
 2. Gols esperados de cada time no jogo (λ do mandante e λ do visitante)
        │
        ▼
 3. Chance de cada placar (0x0, 1x0, 0x1, 1x1…) → vitória / empate / derrota
        │
        ▼
 4. Simulação de 10.000 campeonatos → chance de título, Libertadores, queda…
```

**Passo 1. Os fatores.** Começa-se de dois times "iguais" em campo neutro, ambos com a média da liga. Cada fator empurra os gols esperados de cada time **para cima ou para baixo**. Por exemplo, o fator casa aumenta um pouco os gols do mandante e diminui os do visitante.

**Passo 2. Gols esperados.** Somando os empurrões de todos os fatores, chega-se ao λ de cada time. Os empurrões são multiplicativos: um empurrão de **+0,10** significa **cerca de 10% a mais** de gols esperados.

**Passo 3. Placares.** Com os dois λ, uma fórmula clássica chamada **distribuição de Poisson** calcula a chance de cada time marcar 0, 1, 2, 3… gols. Cruzando as duas, sai a chance de cada placar. Um ajuste chamado **Dixon-Coles** corrige os placares baixos (0x0, 1x0, 0x1 e 1x1), que a fórmula pura erra no futebol.

- Vitória do mandante = soma das chances de todos os placares em que o mandante faz mais gols.
- Empate = soma de 0x0, 1x1, 2x2…

**Passo 4. Simulação.** Para a temporada inteira, os jogos que faltam são sorteados 10.000 vezes, como explicado na [ideia 1.3](#13-simulação-o-monte-carlo). Nessa simulação entram também:

- todos os critérios de desempate do regulamento;
- o "motor de vagas", que sorteia até as copas ainda indefinidas (Copa do Brasil, Libertadores), porque elas podem abrir ou mover vagas.

> **Peso de um fator:** é um **percentual**, a fatia do efeito total do modelo que cabe ao fator. Os fatores ligados somam **100%**.
> - **50%** = o fator responde, em média, por metade do quanto a previsão se afasta de um jogo entre times iguais em campo neutro.
> - Se a soma não der 100%, os valores são normalizados (cada um é dividido pela soma).
> - Desligar um fator divide a fatia dele entre os outros, na mesma proporção.
> - Mudar os percentuais **redistribui** a força entre os fatores; o efeito total continua o mesmo, então o modelo não fica mais nem menos "confiante" no geral.
>
> Por trás, o percentual vira um multiplicador do empurrão do fator: multiplicador = (percentual ÷ soma) × efeito total ÷ efeito médio do fator. A tela mostra os dois (ex.: "33,7% · ×1,00").
>
> Você pode mexer nos pesos em **Cenários** e no **Laboratório de acerto** sem estragar nada: essas mudanças valem só para a sua tela.

---

## 3. O que o modelo considera: os 7 fatores

| # | Fator (nome na tela) | Peso padrão | Testado contra o passado? |
|---|---|---|---|
| 1 | Desempenho no ano e forma recente | 32% | sim |
| 2 | Outras competições e cansaço | 2% | não (não há dados antigos) |
| 3 | Fator casa | 48% | sim |
| 4 | Desfalques | 4% | não (não há dados antigos) |
| 5 | Momento do adversário | 1% | não (não há dados antigos) |
| 6 | Últimos anos (prior) | 12% | sim |
| 7 | Retrospecto do confronto | 1% | sim |

Esses são os pesos da versão v2, escolhidos testando divisões diferentes em 1.140 jogos de 2024 a 2026. A versão v1 dividia assim: desempenho 33,7%, outras competições 1,8%, casa 50,9%, desfalques 4,5%, adversário 1,4%, últimos anos 7,2% e retrospecto 0,5%. Nas duas, o fator casa e o desempenho no ano respondem por perto de 80% do efeito. Para "Outras competições" e "Desfalques", que não têm dados antigos, o efeito médio usado na conta é uma estimativa.

> Com a fonte gratuita (football-data.org), "Desfalques" fica sempre zerado (ela não traz dados de jogadores) e "Outras competições" quase não tem dados. A fatia dada a eles fica parada e tira força dos outros fatores.

"Testado contra o passado" quer dizer que existe histórico suficiente para medir se o fator melhora as previsões (veja **Qualidade do modelo** na [seção 6.8](#68-qualidade-do-modelo)). Os fatores marcados com "não" seguem o bom senso e a literatura, mas não foram medidos com dados deste campeonato.

### 3.1 Desempenho no ano e forma recente

É o fator principal. Junta quatro coisas:

- **Força de ataque e de defesa no campeonato:** gols marcados e sofridos, ajustados pela força dos adversários. Fazer 3 gols no líder vale mais do que fazer 3 no lanterna.
  - Jogos recentes pesam mais. Um jogo de **5 meses atrás vale metade** de um jogo de hoje.
- **Rating Elo:** uma pontuação como a do xadrez, calculada com todo o histórico de temporadas que o projeto baixou.
  - O time ganha pontos ao vencer, e ganha mais quando vence um adversário forte. Perde pontos ao perder.
  - A cada temporada nova, o Elo é puxado um pouco de volta para a média.
  - A força final mistura **60% Elo** com **40% força de ataque e defesa**.
- **Forma nos últimos 6 jogos:** o time marcou ou sofreu mais gols do que o modelo esperava nesses jogos?
- **Chutes no gol:** usados como uma aproximação de "gols merecidos" (o chamado xG).
  - Um time que chuta muito no gol, mas marca pouco, tende a melhorar.
  - Só entra quando a fonte de dados traz as estatísticas das partidas.

### 3.2 Outras competições e cansaço

- **Forma fora do Brasileirão:** resultados dos últimos 7 jogos em Copa do Brasil, Libertadores, Sul-Americana e estaduais.
- **Cansaço:**
  - menos de 4 dias de descanso desde o último jogo;
  - mais de 3 jogos nos últimos 14 dias;
  - mais de 2 viagens (jogos fora de casa) nos últimos 14 dias.
- O cansaço só é calculado para jogos dos **próximos 10 dias**. Para jogos mais distantes, ainda não se sabe o calendário de copas de cada clube.

### 3.3 Fator casa

- **Vantagem média de jogar em casa**, medida nos próprios jogos da liga (e não um valor fixo).
- **Ajuste por clube:** alguns clubes rendem muito mais em casa do que fora. Com poucos jogos, esse ajuste fica perto de zero (encolhimento).
- **Torcida:** ajustada manualmente no arquivo `config/overrides.json`.

  | Situação | Efeito na vantagem de casa |
  |---|---|
  | Normal | 100% |
  | Portões fechados | 50% |
  | Campo neutro | nenhuma |
  | Torcida única | 115% |

### 3.4 Desfalques

- **Quem conta como desfalque:**
  - lesionados informados pela fonte de dados;
  - suspensos, calculados pelos cartões (3º amarelo acumulado = 1 jogo; vermelho = pelo menos 1 jogo);
  - jogadores vendidos;
  - ausências que você cadastrar à mão em `overrides.json`.
- **Peso de cada jogador:** depende da importância dele, medida por:
  - participação nos gols do time (gols + 70% das assistências);
  - minutos em campo;
  - pontos por jogo do time **com** e **sem** ele.
- **Onde o desfalque pesa:**
  - um atacante ou meia importante **reduz os gols do próprio time**;
  - um **goleiro titular** ou um zagueiro titular **aumenta os gols do adversário**.
- **O que não conta:** jogador marcado como **"dúvida"**. Uma lesão sem data de volta vale por cerca de 2 jogos.

### 3.5 Momento do adversário

Pontos por jogo do **adversário** nos seus últimos 7 jogos, em todas as competições. Se o adversário vem numa sequência boa, os seus gols esperados caem um pouco. É um efeito pequeno.

### 3.6 Últimos anos (prior)

"Prior" é o que se sabia **antes** de a temporada começar. Funciona assim:

- **Força nas 3 temporadas anteriores:** a mais recente vale 50%, a anterior 30% e a mais antiga 20%. Depois, tudo é puxado um pouco para a média, porque elencos mudam de um ano para outro.
- **Clubes que acabaram de subir** começam com força um pouco abaixo da média.
- **O peso do passado diminui** a cada jogo da temporada atual:

  | Jogos do clube no ano | Peso dos anos anteriores | Peso da temporada atual |
  |---|---|---|
  | 0 | 100% | 0% |
  | 12 | 50% | 50% |
  | 36 | 25% | 75% |

É por isso que, nas primeiras rodadas, as previsões parecem "o ano passado de novo". É de propósito: 2 ou 3 jogos dizem pouco.

### 3.7 Retrospecto do confronto

Os **últimos 10 jogos entre os dois clubes**. É um fator **fraco de propósito**:

- o peso padrão é 1% do efeito total;
- o encolhimento é forte, então mesmo 10 jogos mexem pouco.

Muita gente superestima o "freguês", mas os dados mostram que o histórico do confronto prevê pouco quando já se conhece a força atual dos times.

---

## 4. O que o modelo NÃO considera

Vale saber, para usar as previsões com o pé no chão:

- **Troca de técnico**, crise interna, salários atrasados.
- **Motivação:** time já classificado (ou já rebaixado) que poupa titulares, ou time que prioriza uma copa.
- **Escalação real do dia.** O modelo só conhece as lesões e suspensões informadas, não o time que vai a campo.
- **Clima, gramado, altitude, arbitragem.**
- **Notícias de última hora.** O modelo só sabe o que chegou na última atualização dos dados.
- **Penas do STJD maiores que 1 jogo.** A fonte de dados não informa essas penas; é preciso cadastrá-las à mão em `overrides.json`.

Se você sabe de algo assim, use **Cenários** (por exemplo, marque um jogador como desfalque) para ver o efeito.

---

## 5. De onde vêm os dados e quando atualizam

- **Fonte:** a API de futebol configurada no projeto. Os detalhes estão no README, seção 5.
  - Na API gratuita alternativa (football-data.org), faltam estatísticas, lesões e forma em outras competições. Com ela, alguns fatores ficam zerados e o selo de confiança das previsões cai para "média".
- **Quando atualiza:** uma automação do GitHub roda sozinha.
  - **A cada 30 minutos** nos dias e horários típicos de jogo: quarta, quinta, sábado e domingo, das 14h à 1h59 de Brasília.
  - **Uma vez por dia** nos outros dias, às 8h05 de Brasília.
- **Previsões guardadas:** a cada atualização, a previsão de cada jogo ainda não iniciado é gravada. **Depois do apito inicial, nada é reescrito.** É isso que permite cobrar o modelo depois (veja a [seção 6.5](#65-histórico-de-previsões)).

---

## 6. As 8 visões da seção, uma a uma

Ao abrir **Previsão estatística**, aparece no topo uma fileira de botões: são as 8 visões.

Em qualquer uma:

- passe o mouse (ou toque) nos botões **ⓘ** para ver como cada número é calculado;
- no fim da página, o rodapé **"Como os cálculos são feitos"** traz o método completo, já aberto na parte que explica a visão atual.

> **Atalho:** dá para abrir uma visão direto pelo endereço, colocando no fim do link `#previsao/` seguido do nome da visão. Os nomes são: `rodada`, `temporada`, `cenarios`, `evolucao`, `historico`, `regua`, `laboratorio` e `qualidade`. Exemplo: `#previsao/regua`.
>
> **Temporada encerrada:** a seção abre direto em **Histórico de previsões**, porque não há próximos jogos para prever. Para ver o que o modelo dizia no meio do campeonato, escolha uma rodada.

**Escolher uma rodada passada.** O seletor **Rodada**, no topo da seção, leva o painel inteiro para como estava depois daquela rodada:

- **Próximos jogos** mostra a previsão dos jogos que faltavam e, ao lado, o placar que aconteceu, com ✓ (saiu o resultado mais provável: vitória do mandante, empate ou vitória do visitante) ou ✗ (saiu outro resultado).
- **Temporada** e **Cenários** partem da tabela e da força dos clubes naquele momento.
- **Evolução**, **Histórico**, **Laboratório** e **Qualidade** contam só até aquela rodada.
- A escolha vale também para Tabela, Confrontos e Histórico de posição, e **continua ao trocar de temporada**. É o jeito mais rápido de comparar dois anos na mesma altura do campeonato. **Palpites** não muda.
- Lesões e suspensões de rodadas passadas não ficam guardadas. Uma copa só conta para as vagas a partir da data em `vale_desde` (`config/overrides.json`); sem a data, aparece como indefinida.

As previsões de 2022 a 2026 foram **reconstruídas**: cada uma usa só o que se sabia antes do jogo, mas o cálculo foi feito depois. A de 2022 é a mais fraca, porque a base não tem anos anteriores a ela.

### 6.1 Próximos jogos

**Para que serve:** ver as chances de cada jogo de uma rodada.

**Como usar:** escolha a rodada com **‹** e **›**, ou clique no número para ver todas as rodadas. Os jogos aparecem numa lista em duas colunas, cada um com um resumo: times, data e barra de chances. **Clique num jogo** para abrir os detalhes logo abaixo dele (clique de novo para fechar):

| Item | O que significa |
|---|---|
| **Barra colorida** | Azul = vitória do mandante, cinza = empate, laranja = vitória do visitante. A largura de cada parte é a chance. Os três números têm uma casa decimal e somam sempre 100,0%. |
| **Gols esperados** (ex.: 1,60 x 1,00) | A média de gols de cada time nesse jogo (λ). |
| **Selo de confiança** | **Alta:** os dois clubes têm 10+ jogos no campeonato e a fonte de dados está completa.<br>**Média:** 4 a 9 jogos, ou falta algum dado.<br>**Baixa:** menos de 4 jogos; a previsão se apoia quase só nos anos anteriores. |
| **Retrospecto** | Os últimos confrontos entre os dois, contados do ponto de vista do mandante (V/E/D). |
| **Explicação por fator** | Botão que abre a "cascata", explicada logo abaixo. |

**A cascata ("Explicação por fator")** mostra quanto cada fator mudou a chance de vitória do mandante:

- A primeira linha é o **ponto de partida**: times iguais, em campo neutro (cerca de 36% para cada lado e 28% de empate).
- Cada linha seguinte soma um fator.
- **Barras azuis aumentam** a chance do mandante; **vermelhas diminuem**. O número à direita é a mudança em p.p.
- Abaixo da cascata aparece a lista dos **desfalques considerados** naquele jogo.

É a melhor forma de entender **por que** o modelo acha o que acha. Exemplo de leitura: "+8 p.p. do fator casa, −5 p.p. por desfalques".

Se você alterou algo em **Cenários**, aparece o selo **"usando o cenário alterado"**. As chances mostradas já incluem as suas mudanças.

### 6.2 Temporada

**Para que serve:** ver as chances de cada clube ao **fim do campeonato**.

**A tabela** tem as colunas abaixo. Clique no título de uma coluna para ordenar por ela; clique de novo para inverter.

| Coluna | O que significa |
|---|---|
| **Pts esp.** | Pontos finais esperados: a média das 10.000 simulações. |
| **Pos. esp.** | Posição final média. **1,0** = campeão em todas as simulações. |
| **Título (sim · hist · final)** | Três números (explicados logo abaixo). |
| **Lib. grupos** | Chance de vaga direta na fase de grupos da Libertadores, pela tabela ou pelas copas. |
| **Lib. qualquer** | Chance de qualquer vaga na Libertadores (fase de grupos + preliminar). |
| **da Lib. via copas** | Que parte da chance de Libertadores **depende das copas** (títulos ou finais) ou das vagas que elas abrem na tabela, e não só da posição na tabela. |
| **Sul-Americana** | Chance de terminar na faixa da Sul-Americana. |
| **Rebaixamento (sim · hist · final)** | Mesma lógica do Título. |

**Os três números do Título e do Rebaixamento:**

- **Sim:** a simulação (o Monte Carlo).
- **Hist:** a "régua histórica". Responde: "nas temporadas anteriores, clubes nessa mesma situação terminaram como?" Leva em conta a posição, o aproveitamento, a distância em pontos para o 1º, o 4º e o 16º, e quanto do campeonato já foi jogado.
- **Final:** a combinação dos dois. O peso de cada um é aprendido medindo o desempenho no passado (o chamado backtest).

> **Hoje, "Final" é igual a "Sim".** O backtest ainda não foi rodado, então o combinado usa só a simulação. A legenda abaixo da tabela avisa isso ("ainda sem backtest"). Para mudar, rode `python backtest.py` (veja a [seção 6.8](#68-qualidade-do-modelo)).

**Botões:**

- **"Recalcular aqui (10.000 simulações)":** refaz a simulação no seu navegador, com o cenário alterado se você mexeu em Cenários. Leva alguns segundos; a barra de progresso mostra o andamento.
- **"Voltar ao resultado do servidor":** descarta o seu recálculo.

**Mapa de calor (Distribuição de posições):** cada linha é um clube e cada coluna uma posição final.

- O número da célula é a % de simulações em que o clube terminou naquela posição. Quanto mais escuro, mais provável.
- Abaixo de 5%, a célula fica sem número; passe o mouse para ver o valor.
- Cada linha soma 100%.
- Serve para ver se o futuro do clube está "concentrado" (uma ou duas posições prováveis) ou "aberto" (espalhado por muitas).

**Copas que podem mexer nas vagas:** mostra a situação de cada copa (definida ou não, quem segue vivo). Enquanto as finais não acontecem, essa é a **parte mais frágil** do modelo, porque o resultado das copas é sorteado de forma simples.

### 6.3 Cenários "E se…"

**Para que serve:** testar hipóteses. "E se o Flamengo perder o clássico?", "e se o artilheiro se machucar?", "e se eu não acreditar no fator casa?"

A tela tem três cartões.

**1. Pesos dos fatores (%):** para cada um dos 7 fatores, uma barra de **0 a 100%** e uma caixa para digitar o valor.

- À direita aparecem o **percentual efetivo** (depois de normalizar a soma para 100%) e o **multiplicador** resultante.
- **"Ajustar para somar 100%"** reescreve os valores já normalizados.
- Desmarcar a caixinha desliga o fator e divide a fatia dele entre os outros.
- **"Restaurar padrão"** desfaz tudo.

**2. E se…**

- **Fixar o resultado de uma partida futura:** escolha o jogo, digite o placar e clique em **Fixar**. Em todas as simulações, esse jogo passa a terminar com esse placar.
- **Marcar um jogador como desfalque:**
  1. escolha o clube e o jogador (a lista mostra posição, gols e assistências);
  2. escolha se a ausência vale **só para o próximo jogo** ou para o **resto da temporada**;
  3. clique em **Marcar**.
- **Alterações ativas:** lista o que você mudou. O **×** remove cada item.

**3. Cenário-base × cenário alterado:** recalcula automaticamente, cerca de meio segundo depois de cada mudança.

- Mostra cada clube com as chances de título, Libertadores, Sul-Americana e rebaixamento: **antes → depois (diferença em p.p.)**.
- Os clubes que mais mudaram aparecem primeiro.

> **Por que a comparação é confiável?** Os dois cenários usam **exatamente os mesmos sorteios**. Assim, a diferença entre eles mostra só o efeito das suas mudanças, não a sorte do sorteio.

> **Atenção:** o cenário **não fica salvo**. Ao recarregar a página, tudo volta ao padrão.
>
> Enquanto você não recarrega, o cenário alterado também vale para **Próximos jogos** e para o botão "Recalcular aqui" da visão **Temporada**.

### 6.4 Evolução

**Para que serve:** ver como as chances mudaram **rodada a rodada**.

Aparece um gráfico por vez. Use as setas **‹** e **›** para trocar, nesta ordem: **Título**, **Vaga na Libertadores (qualquer fase)**, **Vaga na Libertadores (fase de grupos)**, **Vaga na pré-Libertadores**, **Vaga na Sul-Americana** e **Rebaixamento**. Cada ponto é o último cálculo salvo naquela rodada.

- **Vagas pelas copas:** os gráficos de vaga contam os classificados pela tabela e pelas copas. Com a temporada encerrada, o último ponto é a classificação final, já com as copas. Nas rodadas anteriores, a copa só conta a partir da data em `vale_desde` (`config/overrides.json`); sem a data, a vaga dela fica reservada e não entra na chance de nenhum clube.
- **Escolher clubes:** clique nos brasões acima do gráfico para escolher quem destacar. Começa com os 3 primeiros e os 3 últimos da tabela.
- **Trechos tracejados:** foram **reconstruídos depois**, com os dados da época. Não são previsões feitas ao vivo.
- **Clique numa rodada do gráfico:** aparece **"O que mudou na rodada N"**, com:
  - as 8 maiores mudanças de chance;
  - os jogos daquela rodada que envolveram esses clubes.

  Ótimo para entender "por que meu time despencou?".

### 6.5 Histórico de previsões

**Para que serve:** a **prestação de contas**. O modelo acertou ou errou?

Cada previsão fica congelada antes do apito e, quando o jogo termina, é comparada com o resultado.

**Filtros** (clique em **"O modelo está acertando?"** para abrir; o bloco começa recolhido):

| Filtro | Opções |
|---|---|
| **Qual previsão** | "Última antes do apito" (padrão) ou "Primeira previsão" (a mais antiga, feita dias antes). |
| **Versão do modelo** | Cada mudança em `config/modelo.json` cria uma versão nova; as antigas continuam aqui. |
| **Clube, mando e confiança** | Para ver, por exemplo, "como o modelo se sai com o meu time jogando fora". |
| **Incluir previsões reconstruídas** | Previsões refeitas depois, com dados da época. Ficam **fora** das métricas oficiais. |
| **Mostrar reprocessamento com o modelo atual** | Usa o modelo de hoje nos jogos passados. Serve só para comparar versões: o modelo atual já "conhece" esses resultados. |

**O que aparece:**

- **Acumulado da temporada** e **Resumo da rodada** (recolhível, no fim da aba): acerto, Brier e log loss, comparados com duas "bases" simples. Tudo isso é explicado na [seção 7](#7-como-saber-se-o-modelo-está-acertando).
- **Jogos da rodada**, na mesma disposição de "Próximos jogos" (clique no jogo para abrir os detalhes):
  - a barra prevista;
  - o placar real, com ✓ se saiu o resultado mais provável (vitória do mandante, empate ou vitória do visitante) ou ✗ se saiu outro;
  - nos detalhes, o Brier, a confiança, a versão do modelo e o botão **"Explicação da época"**, que mostra a cascata como ela era antes do jogo.
- **Gráfico "% de acerto acumulado por rodada":** o modelo × "só Elo" × "sempre mandante". Se você fez palpites na seção **Palpites** antes dos jogos, eles aparecem como uma linha a mais. Dá para disputar com o modelo.
- **Calibração:** explicada na [seção 7](#7-como-saber-se-o-modelo-está-acertando). Aparece a partir de 50 jogos encerrados.
- **Pontos esperados × conquistados:**
  - em cada jogo, pontos esperados = 3 × chance de vitória + 1 × chance de empate;
  - a barra **azul** indica um clube que fez **mais** pontos do que o modelo esperava; a **vermelha**, menos.
  - Clubes muito no azul podem estar com sorte, ou podem ser melhores do que o modelo pensa.
- **Projeção de pontos finais × o que aconteceu depois:**
  - linha cheia = pontos finais que o modelo projetava em cada rodada;
  - linha tracejada = pontos que o clube tinha de fato.

### 6.6 Régua histórica

**Para que serve:** comparar o seu clube com **o que aconteceu nas temporadas anteriores**. A régua não usa o modelo, só o histórico.

**Gráfico:** em cada rodada, faixas cinzas mostram do **mínimo ao máximo de pontos** que quatro grupos tinham naquela altura:

- campeões;
- G4;
- 16º colocado (o último a escapar);
- rebaixados.

A linha tracejada de cada faixa é a mediana (o valor do meio). As linhas coloridas são os clubes que você escolher nos brasões.

Exemplo de leitura: "meu time está dentro da faixa dos rebaixados na rodada 20".

**Cartão "Régua de pontos: com N pontos, o que costuma acontecer?":**

1. Escolha **"Depois de quantos jogos"**. O padrão é 19, o fim do 1º turno.
2. A tabela mostra, para cada pontuação:

   | Coluna | O que significa |
   |---|---|
   | **n** | Quantos clubes do histórico tinham essa pontuação depois desse número de jogos. |
   | **Campeão / G6 / Rebaixado** | % desses clubes que terminaram em cada situação. |
   | **Pts finais** | Média de pontos finais desses clubes (e o mínimo e o máximo). |

3. As linhas destacadas mostram onde estão os clubes desta temporada.
4. Pontuações com menos de 3 casos no histórico ficam de fora.

**Linhas-resumo** (os cartões acima da tabela), por exemplo:

- **Linha de segurança:** "com X pontos finais, 95% dos clubes escaparam".
- **Linha da Libertadores** e **linha do título:** a mesma ideia.
- Faixas de pontos que campeões, o 6º colocado, o 16º e o 17º costumam fazer.

**Parâmetros que você pode mudar.** Ficam salvos no seu navegador e valem também para o quadro de projeção da seção Tabela.

| Parâmetro | O que faz | Padrão |
|---|---|---|
| Clubes "parecidos": ± | Quantos pontos de diferença ainda contam como "mesma pontuação". Aumente se o **n** estiver pequeno. | ±2 |
| Confiança das linhas | O rigor das linhas de segurança, Libertadores e título. "100%" = nunca falhou na história. | 95% |
| Libertadores = G | Até que posição conta como vaga. Muda de ano para ano por causa das copas. | G6 |
| Sul-Americana até | Última posição da faixa da Sul-Americana. | 12º |
| Anos de… até… | Quais temporadas entram na comparação. | todas |
| Sem a temporada atípica (2020) | Tira 2020, que teve o calendário bagunçado pela pandemia. | desmarcado |

"Restaurar padrão" volta tudo ao original.

> **Régua × modelo:** a régua é uma **referência** ("o que costuma acontecer"), não uma previsão. Ela não sabe se o seu time é forte ou fraco, só quantos pontos ele tem. Quando a régua e o modelo concordam, o sinal é forte; quando discordam, vale investigar.

### 6.7 Laboratório de acerto

**Para que serve:** testar **outros pesos** e ver, na hora, como as previsões desta temporada **teriam se saído**. Nada aqui muda o modelo publicado.

**Controles** (ficam salvos no navegador):

- **Pesos dos 7 fatores em %**, iguais aos de Cenários: barra, caixa para digitar, caixinha para ligar e desligar, percentual efetivo e multiplicador. Fatores que valem zero em todos os jogos registrados ganham o aviso "sem dados nos jogos registrados": a fatia deles não pode ser testada aqui.
- **Conta como palpite:**
  - **"o resultado mais provável"** (padrão);
  - **"empate quando mandante e visitante estão perto"**: se a diferença entre as chances do mandante e do visitante for menor que a **margem** (padrão: 5 p.p.), o palpite vira empate. O modelo puro quase nunca aponta empate como mais provável, e essa regra testa se "chutar empate" em jogos parelhos ajuda.
- **Previsão usada:** a última antes do jogo, ou a primeira registrada.
- **Incluir reconstruídas:** use quando a temporada foi reconstruída depois do fato.
- **Restaurar pesos do modelo** e **Copiar percentuais (JSON)**. O segundo copia o `ativo` e o `percentual` (já somando 100%) de cada fator, para você levar ao `config/modelo.json`.

**Resultados:**

- **Cartões** com o acerto, o Brier e o log loss de quatro métodos: **seus pesos**, **modelo original**, **só Elo** e **sempre mandante**.
- **Gráfico do acerto acumulado** por rodada.
- **Tabela rodada a rodada:** **verde** = seus pesos foram melhores que o original naquela rodada; **vermelho** = piores.

**Com a temporada encerrada,** aparece também o cartão **"Laboratório de acerto: temporada"**. Ele compara, em cada rodada, três métodos:

- **Modelo:** as chances guardadas naquela rodada.
- **Régua:** o histórico, com os parâmetros da Régua.
- **Posição atual:** "se o campeonato terminasse hoje", com os pontos finais estimados pelo ritmo atual.

Para cada método, mede quantos dos 4 rebaixados ele apontou certo, se acertou o campeão, quantos do G-Libertadores acertou, o Brier da queda e o erro médio nos pontos finais.

> **Cuidado com "decorar o passado".** Se você ajustar os pesos até acertar o máximo nesta temporada, pode estar só encaixando o acaso. Esse problema se chama sobreajuste. Pesos assim tendem a ir mal no ano seguinte.
>
> - Julgue pelo **acumulado** e pelo **Brier**, nunca por uma rodada isolada.
> - Antes de adotar pesos novos, confirme com `python backtest.py`, que testa em várias temporadas.

**Para adotar pesos novos de verdade:**

1. Clique em **"Copiar percentuais (JSON)"**.
2. Abra `config/modelo.json` e, dentro de `"fatores"`, atualize só os valores de `ativo` e `percentual` de cada fator, conforme o que você copiou. **Não apague** `influencia_ref`, `rotulo` nem `descricao`: o primeiro entra na conta e os outros são os textos que aparecem na tela.
3. Rode `python rodar_api.py`.

Isso cria uma **versão nova** do modelo; as previsões antigas continuam guardadas com a versão anterior.

### 6.8 Qualidade do modelo

**Para que serve:** o "boletim" geral do modelo.

- **Temporada escolhida:** as métricas das previsões feitas antes dos jogos. Se todas foram reconstruídas depois, o título avisa.
- **Backtest walk-forward:** aparece depois de rodar `python backtest.py`.
  - O script volta às temporadas passadas e prevê cada rodada usando **só o que se sabia antes dela**, como se fosse ao vivo.
  - Com isso, ele mede o modelo contra as bases simples e escolhe os pesos dos fatores "testáveis" (os quatro com "sim" na [tabela da seção 3](#3-o-que-o-modelo-considera-os-7-fatores)).
  - Ele também aprende a combinação "Final" entre a simulação e a régua.
- A tela mostra o Brier, o log loss e o acerto do modelo com os pesos calibrados, com os pesos anteriores, do "só Elo" e do "sempre mandante".

Enquanto o backtest não roda, aparece o aviso "O backtest ainda não foi rodado".

---

## 7. Como saber se o modelo está acertando

Um jogo isolado não diz nada (lembre da [ideia 1.1](#11-probabilidade-ou-chance)). O painel usa quatro medidas, sempre sobre **muitos jogos**.

### 7.1 Acerto (%)

Em quantos jogos o resultado **mais provável** (vitória, empate ou derrota) foi o que aconteceu.

É a medida mais intuitiva, mas a mais pobre. Ela trata igual quem disse 34% e quem disse 90% para o mesmo resultado. No futebol, mesmo bons modelos acertam em torno de **metade** dos jogos, porque o empate é frequente e difícil de prever.

### 7.2 Brier (menor é melhor)

Mede **o quão longe** as chances ficaram do que aconteceu. Varia de 0 (perfeito) a 2.

- **Referência:** chutar 1/3 para tudo (vitória, empate e derrota) dá **0,667**. Um modelo útil precisa ficar abaixo disso, e abaixo das bases simples.
- **Exemplo:** o modelo deu 60% / 25% / 15%.
  - Se o mandante venceu: Brier = **0,245**. Ótimo, deu bastante chance ao que aconteceu.
  - Se o visitante venceu: Brier = **1,145**. Ruim, deu só 15% ao que aconteceu.

### 7.3 Log loss (menor é melhor)

Parecido com o Brier, mas **pune muito mais** a previsão confiante que erra.

- **Referência:** chutar 1/3 para tudo dá **1,099**.
- **Exemplo:** dar 15% ao resultado que aconteceu custa 1,90; dar 60% custa 0,51. Dar 1% a algo que acontece custa 4,6. Por isso o log loss "denuncia" modelos arrogantes.

### 7.4 Calibração

Pergunta: **"quando o modelo diz 30%, acontece mais ou menos 30% das vezes?"**

- No gráfico de calibração, cada ponto agrupa as previsões de uma faixa (0–10%, 10–20%…).
  - O eixo horizontal é a chance prevista; o vertical, a frequência real.
  - Pontos **perto da diagonal tracejada** = modelo bem calibrado.
- Pontos **abaixo** da diagonal na parte alta (o modelo disse 70%, aconteceu 55%) = o modelo é **otimista demais** com favoritos.
- O tamanho do ponto indica quantos casos há naquela faixa.

### 7.5 As bases de comparação

Um modelo só vale a pena se ganhar de alternativas simples:

- **Só Elo:** a mesma conta, mas com gols esperados vindos só do rating Elo e do mando de campo.
- **Sempre mandante:** usa as frequências históricas de vitória, empate e derrota em casa, sem olhar para os times.

Se o modelo não ganha dessas duas no **acumulado**, algo está errado com os pesos ou com os dados.

---

## 8. Receitas prontas: "quero saber…"

**…a chance do meu time cair (ou ser campeão).**
Abra **Temporada**, clique no título da coluna **Rebaixamento** (ou **Título**) e olhe o número **final**. Depois veja a linha do clube no **mapa de calor**, para saber se o futuro dele é "concentrado" ou "aberto".

**…quantos pontos meu time precisa para escapar.**
Abra **Régua histórica** e veja o cartão **"Linha de segurança"**. Ou, na seção **Tabela**, abra o quadro de projeção e veja a coluna **"Falta p/ escapar"** ([seção 10](#10-bônus-o-quadro-de-projeção-na-seção-tabela)).

**…o que acontece se o meu time perder o próximo jogo.**
Abra **Cenários** e, em **"Fixar o resultado de uma partida futura"**, escolha o jogo e o placar (ex.: 0 x 1). Clique em **Fixar** e veja o "antes → depois" no cartão de comparação.

**…o efeito de perder o artilheiro.**
Em **Cenários**, use **"Marcar um jogador como desfalque"**, com "resto da temporada". Compare as chances.

**…por que o modelo acha que o visitante é favorito.**
Em **Próximos jogos**, clique no jogo para abrir os detalhes, depois em **"Explicação por fator"**, e veja que fatores puxam para cada lado.

**…por que a chance do meu time despencou.**
Em **Evolução**, clique na rodada da queda e leia **"O que mudou na rodada"**.

**…se o modelo é confiável.**
Abra **Histórico de previsões**, olhe o **acumulado da temporada** (o Brier do modelo deve ficar abaixo das duas bases) e o gráfico de **calibração**. Para uma visão de várias temporadas, abra **Qualidade do modelo**.

**…se o fator casa está pesando demais.**
No **Laboratório de acerto**, baixe o percentual do "Fator casa" (ex.: de 51% para 35%) e compare o Brier acumulado com o do modelo original. Se melhorar de forma consistente ao longo das rodadas, confirme com `python backtest.py` antes de adotar.

**…disputar com o modelo.**
Faça os seus palpites na seção **Palpites** **antes** dos jogos. Depois, em **Histórico de previsões**, a linha "Meus palpites" aparece no gráfico de acerto acumulado.

---

## 9. Armadilhas de interpretação

1. **"Deu 70% e perdeu, o modelo é ruim."** Não necessariamente: 70% quer dizer perder 3 em cada 10. Julgue por muitos jogos.
2. **"Subiu de 2% para 4%, dobrou!"** Em termos relativos, sim, mas são só 2 p.p. e continua muito improvável. Chances pequenas oscilam muito com pouca coisa.
3. **"No começo do campeonato o modelo ignora que meu time está voando."** É de propósito (encolhimento). Com 3 ou 4 jogos, o passado ainda pesa muito ([seção 3.6](#36-últimos-anos-prior)).
4. **"A régua diz 95%, então está garantido."** A régua só olha pontos e número de jogos, não a força do time nem a tabela de jogos que falta. E um **n** pequeno deixa o número instável.
5. **"Ajustei os pesos no laboratório e o acerto foi a 60%!"** Cuidado com o sobreajuste: confirme no backtest.
6. **"23,4% é diferente de 24,1%."** Com a margem de erro da simulação (±1 p.p.), não é.
7. **"Os números não somam 100%."** Vitória, empate e derrota de um jogo somam sempre 100,0%. Nas outras listas pode sobrar ou faltar um pouco: cada número é arredondado sozinho. E título, Libertadores e queda são chances independentes, que não precisam somar 100%.
8. **"A chance de Libertadores do meu time é alta."** Confira a coluna **"da Lib. via copas"**. Se uma boa parte vem das copas, ela depende de resultados que o modelo prevê de forma bem simples.

---

## 10. Bônus: o quadro de projeção na seção Tabela

Abaixo da classificação, na seção **Tabela**, há o quadro recolhível **"Projeção de pontos e chances: régua histórica × modelo"**. Ele junta as duas fontes numa tabela só e acompanha a rodada escolhida em "Rodada".

| Coluna | O que significa |
|---|---|
| **Pts (jogos)** | Pontos atuais e jogos disputados. |
| **Ritmo** | Pontos ÷ jogos × 38: onde o clube termina se mantiver o aproveitamento. |
| **Régua: pts finais** | Média (mín.–máx.) dos pontos finais de clubes do histórico com a mesma pontuação, na mesma altura. |
| **Modelo: pts esp.** | Pontos finais esperados pela simulação. |
| **Régua: título · G · queda** | O que aconteceu, no histórico, com quem tinha essa pontuação. |
| **n** | Quantos casos do histórico entraram na régua. Poucos casos = número instável. |
| **Modelo: título · Lib · queda** | As chances da simulação. |
| **Falta p/ escapar** e **Falta p/ G** | Pontos que faltam para a linha de segurança e para a linha da Libertadores, e quanto isso representa dos pontos ainda em disputa. Aparece "✓ já tem" ou "inalcançável" quando for o caso. |

Os parâmetros são os mesmos da **Régua histórica** ([seção 6.6](#66-régua-histórica)) e ficam salvos no navegador.

---

## 11. Problemas comuns

| O que aparece | Por quê | O que fazer |
|---|---|---|
| "O arquivo data/modelo_saida.json não foi encontrado" | O modelo ainda não foi gerado. | Rode `python rodar_api.py` (ou `--demo` para testar). |
| "Não há jogos futuros para prever" | A temporada acabou. | Use **Histórico de previsões**, ou troque a temporada no topo da página. |
| "Régua histórica indisponível" | O histórico de temporadas não foi baixado. | Veja os "Avisos da fonte de dados" no topo e rode o script de novo. |
| Calibração: "aparece a partir de 50 jogos" | Poucos jogos para formar as faixas. | Aguarde mais rodadas. |
| "O backtest ainda não foi rodado" | Falta medir o modelo no passado. | Rode `python backtest.py`. |
| Selo de confiança "média" em todos os jogos | A fonte de dados não traz estatísticas, desfalques ou forma externa. | Normal com a API gratuita; veja o README, seção 5. |
| Cenário sumiu | Ao recarregar a página, os cenários voltam ao padrão. | Refaça as alterações. |

---

## 12. Glossário

| Termo | Explicação curta |
|---|---|
| **Backtest** | Testar o modelo no passado, prevendo cada rodada só com o que se sabia antes dela. |
| **Brier** | Nota de erro das chances: 0 = perfeito; chutar 1/3 dá 0,667. Menor é melhor. |
| **Calibração** | Quando o modelo diz X%, acontece cerca de X% das vezes? |
| **Cascata** | Gráfico que mostra quanto cada fator mudou a chance de vitória do mandante. |
| **Dixon-Coles** | Ajuste que corrige a chance dos placares baixos (0x0, 1x0, 0x1, 1x1). |
| **Elo** | Pontuação de força (como no xadrez): sobe ao vencer, mais quando o adversário é forte. |
| **Empilhamento** | A combinação de duas previsões (simulação e régua) numa só, a "Final". |
| **Encolhimento** | Puxar números para a média quando há poucos dados. |
| **Fator** | Cada aspecto que o modelo considera (casa, desfalques…). |
| **Gols esperados (λ)** | Média de gols que um time deve marcar no jogo. |
| **Hist** | A régua histórica: o que aconteceu com clubes na mesma situação em anos anteriores. |
| **Log loss** | Nota de erro que pune forte a confiança errada; chutar 1/3 dá 1,099. Menor é melhor. |
| **Mediana** | O valor do meio de uma lista ordenada. Sofre menos com casos extremos que a média. |
| **Monte Carlo** | Simular o campeonato milhares de vezes por sorteio e contar os resultados. |
| **n** | Tamanho da amostra: quantos casos entraram na conta. |
| **Peso** | Multiplicador do efeito de um fator (1 = calibrado, 0 = desligado). |
| **Poisson** | Fórmula que dá a chance de 0, 1, 2… gols a partir dos gols esperados. |
| **p.p.** | Ponto percentual: a diferença simples entre duas porcentagens. |
| **Prior** | O que se sabia antes da temporada (os anos anteriores). |
| **Reconstruída / retrospectiva** | Previsão refeita depois do fato; fica fora das métricas oficiais. |
| **Sobreajuste** | Ajustar tanto ao passado que o modelo "decora" o acaso e piora no futuro. |
| **Walk-forward** | Backtest que avança rodada a rodada, sem olhar o futuro. |

---

## 13. Onde ficam as coisas (para quem for mexer no projeto)

| O quê | Onde |
|---|---|
| Pesos e parâmetros do modelo | `config/modelo.json` (cada fator tem `ativo`, `percentual`, `influencia_ref`, `rotulo` e `descricao`; o bloco `percentuais` guarda a `escala`, o efeito total) |
| Torcida, mando especial, desfalques manuais, penas do STJD | `config/overrides.json` |
| Cálculo dos fatores e dos placares | `modelo.py` |
| Simulação da temporada | `simulacao.py` (e o mesmo cálculo no navegador, no bloco `core-lib` do `index.html`) |
| Régua histórica (P_hist) | `prob_historica.py` |
| Backtest e calibração | `backtest.py` (`python backtest.py --sem-ajuste` só mede, sem alterar nada) |
| Previsões guardadas | `data/<ano>/historico_previsoes.json` |
| Chances por rodada (Evolução) | `data/<ano>/historico_probabilidades.json` |
| O modelo como estava em cada rodada | `data/<ano>/modelo_rodadas.json` |
| Visão técnica resumida | `README.md`, seção 7 |

> Mudar qualquer valor em `fatores`, `parametros` ou `combinacao` do `config/modelo.json` cria uma **nova versão** do modelo. As previsões antigas ficam guardadas com a versão em que foram feitas.

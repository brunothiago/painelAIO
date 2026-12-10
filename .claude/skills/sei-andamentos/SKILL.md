---
name: sei-andamentos
description: Lê no SEI (sei.mi.gov.br, no Chrome do usuário já logado) o histórico completo dos processos dos AIOs em andamento do painelAIO e atualiza o painel (momento, datas-marco e localização) com python/10_sei_andamentos.py. Use quando o usuário pedir para atualizar o painelAIO pelo SEI, ler andamentos do SEI, conferir em que pé estão os processos de AIO ou corrigir datas/momentos pelo SEI.
---

# Andamentos do SEI → painelAIO

Só leitura no SEI: nada é clicado, assinado ou tramitado. O usuário entra no SEI; Claude nunca digita senha.
Regras de negócio e exemplos conferidos: `NOTAS_APRENDIZADO.md` (nesta pasta) e o cabeçalho de
`python/10_sei_andamentos.py`.

## Escopo (decisão do usuário, 10/12/2026)
- Só AIOs **em andamento** (não concluídos). Concluídos pelo e-mail/TGOV só com `--com-concluidos-email`.
- **Nunca SNH** (fica de fora por padrão; `--com-snh` só se o usuário pedir).
- **O SEI vale mais que o TransfereGov.** O `09_concluir_pelo_tgov.py` não conclui AIO cujo processo já foi
  lido no SEI, nem AIO de contrato em etapas: esses casos vão para `relatorios/tgov_revisar_*.csv`.
- **Etapas:** um processo pode levar o AIO de várias etapas, um ciclo CGPAC → GAB-SE por etapa. Contrato em
  etapas com mais de um ciclo desde o pedido só recebe a localização e vai para o relatório como "revisar":
  mostrar esses casos ao usuário, que decide qual ciclo é de qual AIO. Processo com mais de um AIO no painel,
  idem.

## Passo a passo (na raiz do painelAIO)
1. `.venv/bin/python python/10_sei_andamentos.py lista` → `relatorios/sei/lista.json`.
2. Em segundo plano: `.venv/bin/python python/10_sei_andamentos.py receber --minutos 60`.
3. Chrome: abrir uma aba em `https://sei.mi.gov.br/sei/` e conferir que está logado na CGPAC-MCID
   (`#txtPesquisaRapida` existe). Se não estiver, pedir ao usuário que entre.
4. Colar `sei_ler.js` inteiro com `javascript_tool`.
5. `seiBotaoPonte()` e clicar **de verdade** no botão laranja (`find` + `computer left_click`).
   Pop-up aberto por script sem clique é bloqueado. Abre a janela `http://127.0.0.1:8765/ponte`.
6. `seiRodar()` e acompanhar `window.seiProgresso` (lidos, enviados, erros, fim). ~5 s por processo.
   Se a sessão expirar, pedir ao usuário para entrar de novo e rodar `seiRodar({inicio: N})`.
7. Ao terminar: `await ponte('fim')` (encerra o `receber`).
8. `.venv/bin/python python/10_sei_andamentos.py importar` (simula) → mostrar ao usuário o resumo e o
   `relatorios/sei_atualizacao_*.csv`, destacando os AIOs cujo momento muda. Só com o "pode gravar" dele:
   `importar --commit`.

## Por que a ponte
A CSP do SEI (`default-src 'self'`) bloqueia fetch da página para 127.0.0.1. A página-ponte é servida
pelo próprio `receber`; o SEI fala com ela por `postMessage`, e ela grava no servidor local.

## Detalhes técnicos do SEI (descobertos em 10/12/2026)
- Páginas em ISO-8859-1 (decodificar com `TextDecoder('iso-8859-1')`).
- Pesquisa rápida: POST do `#frmProtocoloPesquisaRapida` com `txtPesquisaRapida` = nº do processo →
  `procedimento_trabalhar`, com `#ifrArvore` (`procedimento_visualizar`).
- Unidades abertas: no HTML da árvore, `Nos[0].html = '...'` ("Processo aberto nas unidades:", "Processo aberto somente na unidade X" ou
  "Processo não possui andamentos abertos").
- Histórico: link `procedimento_consultar_historico` na árvore; histórico completo = POST do
  `#frmProcedimentoHistorico` com `hdnTipoHistorico=P`; 100 linhas por página (`hdnInfraPaginaAtual`).
- O filtro do javascript_tool bloqueia saídas com URLs/hashes do SEI: não devolver URLs, só dados.

// Histórico de versões do painel (espelha VERSOES.md). Ao publicar uma versão
// nova, acrescente no topo da lista e troque ?v= no index.html.
import { $, html, render } from './util.js';

export const VERSOES = [
  {
    v: '1.6.1', data: '23/12/2026', itens: [
      'Quadro "AIOs por momento": clicar no total "em tramitação" mostra na lista só esses AIOs (fluxo + desvios); clicar de novo limpa. Dá para tirar um momento clicando na barra dele.',
    ],
  },
  {
    v: '1.6.0', data: '23/12/2026', itens: [
      'Quadro "AIOs por momento": total de AIOs em tramitação (fluxo + desvios) em destaque sobre as barras; acompanha o seletor de modalidades e os outros filtros.',
      'Etiqueta e filtro "Sem processo SEI": mostram os AIOs em andamento que não têm o nº do processo e por isso ficam fora da leitura do SEI. A etiqueta some quando o processo é preenchido. A SNH não entra.',
      'AIO emitida no TransfereGov não conclui mais o AIO sozinha, porque a Caixa às vezes marca como emitida no disparo automático. Os AIOs que chegam por e-mail entram sempre como Solicitado.',
    ],
  },
  {
    v: '1.5.0', data: '23/12/2026', itens: [
      'Quadro "AIOs por momento": seletor de modalidades no canto, agrupado por secretaria. Vem com todas marcadas; desmarcar (por exemplo, a SNH para tirar o FNHIS) vale para o quadro, os indicadores, a lista e a exportação.',
    ],
  },
  {
    v: '1.4.1', data: '28/10/2026', itens: [
      'No topo do painel: horário em que os e-mails da Caixa chegaram ao painel e horário da última carga completa (fica laranja se passar de 24 h). Passe o mouse em "E-mails" para ver quando chegou o último e-mail da GEPAC07.',
      'AIOs da SNH com Vitor Bastos como responsável, inclusive os que chegarem por e-mail daqui em diante.',
    ],
  },
  {
    v: '1.4.0', data: '28/10/2026', itens: [
      'AIOs da SNH entram sozinhos: cada e-mail da Caixa (GEPAC07) vira um AIO no painel. Os que já têm a AIO emitida no TransfereGov entram como Concluído, na data de emissão; os demais, como Solicitado, na data do e-mail.',
      'Quando o TransfereGov mostra a AIO emitida, o AIO criado pelo e-mail passa sozinho para Concluído.',
      'O painel passa a carregar mais de 1.000 AIOs (antes parava em 1.000).',
    ],
  },
  {
    v: '1.3.0', data: '06/10/2026', itens: [
      'Listas fixas no preenchimento: UF, secretaria, modalidade (agrupada por secretaria) e fase do PAC viram seletores; localização e status no SEI também, com a opção "Outro (digitar)…" para casos novos.',
      'Referência da solicitação: caixas de marcar (Global Repasse, SPA Repasse, Licitação Repasse…) em vez de texto livre; o painel monta "Global Repasse = SPA Repasse" sozinho.',
      'Processo SEI e nº do instrumento/operação conferidos no formato; o processo SEI digitado só com números ganha a pontuação sozinho.',
      'Cadastro de AIO novo usa as mesmas listas (e ganhou a fase do PAC); o que vem do SACI ou da Caixa já entra na grafia padrão.',
      'Valores antigos digitados de jeitos diferentes foram unificados (ex.: "Contenção" → "Contenção de Encostas", "SPA Gllobal" → "SPA Global").',
    ],
  },
  {
    v: '1.2.0', data: '30/09/2026', itens: [
      'Cada campo tem uma letra, como no Excel (A = Nº AIO, B = Instrumento…), igual à coluna da planilha exportada.',
      'As letras aparecem no preenchimento do AIO, no cadastro de AIO novo, nos dados do MCID e no cabeçalho da lista.',
      'Botão "Mapa de colunas" com a lista completa (A até AZ). A exportação ganhou fase do PAC, referência da solicitação, saldo, desbloqueio, e-mail GEPAC07 e valor de repasse.',
    ],
  },
  {
    v: '1.1.0', data: '30/09/2026', itens: [
      'Nº sequencial de cada AIO (AIO nº 1, 2, 3…), igual à coluna ID da planilha para os AIOs da carga inicial; os novos recebem o próximo nº.',
      'Busca pelo nº: digite 12 (ou #12) e aperte Enter para abrir o AIO nº 12. Ordenação por nº.',
      'Nº na lista, no detalhe, no quadro, na atividade e na exportação.',
    ],
  },
  {
    v: '1.0.0', data: '29/09/2026', itens: [
      'Primeira versão do Painel AIO com cadastro ao vivo (Supabase).',
      'Momentos do fluxo: Solicitado → Recebido na CGPAC → Em análise → Tramitado ao GAB-SE → Assinado → Concluído, e desvios com observação obrigatória.',
      'Contratos em etapas agrupados pelo instrumento; um AIO por etapa (ou por "2 e 4").',
      'Busca e início do cadastro a partir do SACI/TransfereGov, das listas da Caixa ou de contrato já cadastrado.',
      'Listas da Caixa: importação do .xlsx no próprio painel, presença na lista de convalidação e fila de itens sem cadastro.',
      'Histórico de cada AIO (quem, quando, o quê), aba Atividade, quadro por momento e exportação CSV/Excel.',
    ],
  },
];
export const VERSAO = VERSOES[0].v;

export function abrirVersoes() {
  const raiz = $('#modal-raiz');
  render(raiz, html`<div class="modal" id="modal-versoes"><div class="modal-card" style="max-width:640px">
    <div class="modal-cab"><h2>Versões do Painel AIO</h2><button class="fechar" type="button" data-fechar>×</button></div>
    <div class="modal-corpo">${VERSOES.map((x) => html`<section class="sec" style="margin-bottom:10px"><h4>Versão ${x.v} <span class="muted pequeno">${x.data}</span></h4>
      <ul style="padding-left:18px;font-size:.88rem">${x.itens.map((i) => html`<li style="margin-bottom:4px">${i}</li>`)}</ul></section>`)}</div></div></div>`);
  raiz.querySelector('[data-fechar]').onclick = () => render(raiz, '');
  $('#modal-versoes').onclick = (e) => { if (e.target.id === 'modal-versoes') render(raiz, ''); };
}

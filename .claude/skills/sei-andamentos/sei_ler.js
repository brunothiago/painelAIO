// Leitura dos andamentos do SEI para o painelAIO.
// Colar inteiro (javascript_tool) numa aba do SEI já logada (https://sei.mi.gov.br/sei/).
// Só lê: usa a pesquisa rápida e o "Ver histórico completo" por fetch, sem clicar nem alterar nada.
//
// Define:
//   seiLer(numero)          -> {processo, abertas, andamentos:[[data, unidade, usuario, descricao]], total, erro?}
//   seiBotaoPonte()         -> põe um botão laranja na página; um clique REAL nele abre a ponte
//                              (http://127.0.0.1:8765/ponte). Pop-up sem clique é bloqueado pelo Chrome.
//   ponte(tipo, corpo)      -> conversa com a ponte: 'lista' | 'lote' | 'fim'
//   seiRodar({inicio, fim, pausa}) -> lê a lista da ponte e manda lotes de 5; guarda o progresso em window.seiProgresso
//
// Por que a ponte: a CSP do SEI (default-src 'self') bloqueia fetch para 127.0.0.1.

window.seiLer = async function (numero) {
  const dec = async r => new TextDecoder('iso-8859-1').decode(await r.arrayBuffer());
  const P = s => new DOMParser().parseFromString(s, 'text/html');
  const abs = (u, b) => new URL(u.replace(/&amp;/g, '&'), b).href;
  try {
    const f0 = document.querySelector('#frmProtocoloPesquisaRapida');
    if (!f0) return { processo: numero, erro: 'abra a tela inicial do SEI (sem pesquisa rápida na página)' };
    const fd0 = new URLSearchParams(new FormData(f0));
    fd0.set('txtPesquisaRapida', numero);
    const r1 = await fetch(f0.action, { method: 'POST', body: fd0, credentials: 'include' });
    const t1 = await dec(r1);
    if (/infra_login|acao=sair&|Sessão expirada|login\.php/i.test(r1.url) && !/ifrArvore/.test(t1))
      return { processo: numero, erro: 'sessão do SEI expirou' };
    const d1 = P(t1);
    const ifr = d1.querySelector('#ifrArvore');
    if (!ifr) return { processo: numero, erro: 'processo não encontrado na pesquisa rápida' };
    const ua = abs(ifr.getAttribute('src'), r1.url);
    const ta = await dec(await fetch(ua, { credentials: 'include' }));

    // "Processo aberto nas unidades:" fica em Nos[0].html = '...'
    let abertas = null;
    const mh = ta.match(/Nos\[0\]\.html\s*=\s*'((?:[^'\\]|\\.)*)'/);
    if (mh) {
      const h = mh[1].replace(/\\'/g, "'").replace(/\\\//g, '/');
      if (/não possui andamentos abertos/i.test(h)) abertas = [];
      // "Processo aberto nas unidades:" (várias) ou "Processo aberto somente na unidade X" (uma)
      else if (/aberto (nas unidades|somente na unidade)/i.test(h)) {
        abertas = [...new Set([...P(h).querySelectorAll('a')].map(a => a.textContent.trim())
          .filter(s => /^[A-Z0-9][A-Z0-9-]*-[A-Z]+$/.test(s)))];
      }
    }

    const mt = ta.match(/["']([^"']*acao=procedimento_consultar_historico[^"']*)["']/);
    if (!mt) return { processo: numero, abertas, erro: 'sem link Consultar Andamento' };
    const uh = abs(mt[1], ua);
    const dh = P(await dec(await fetch(uh, { credentials: 'include' })));
    const f = dh.querySelector('#frmProcedimentoHistorico');
    const act = abs(f.getAttribute('action'), uh);
    const andamentos = [];
    let total = null;
    for (let pag = 0; pag < 50; pag++) {       // 100 andamentos por página
      const fd = new URLSearchParams();
      f.querySelectorAll('input').forEach(i => i.name && fd.set(i.name, i.value));
      fd.set('hdnTipoHistorico', 'P');            // P = histórico completo (R = resumido)
      fd.set('hdnInfraPaginaAtual', String(pag));
      const dc = P(await dec(await fetch(act, { method: 'POST', body: fd, credentials: 'include' })));
      const tab = [...dc.querySelectorAll('table')]
        .find(t => /Lista de Andamentos/.test(t.querySelector('caption')?.textContent || ''));
      if (!tab) break;
      total = +(tab.querySelector('caption').textContent.match(/\((\d+) registro/) || [])[1];
      const ls = [...tab.querySelectorAll('tr')]
        .map(tr => [...tr.querySelectorAll('td')].map(td => td.innerText.trim().replace(/\s+/g, ' ')))
        .filter(c => c.length >= 4).map(c => c.slice(0, 4));
      andamentos.push(...ls);
      if (!ls.length || andamentos.length >= total) break;
    }
    const r = { processo: numero, abertas, andamentos, total };
    if (!total || andamentos.length !== total) r.erro = `li ${andamentos.length} de ${total} andamentos`;
    return r;
  } catch (e) {
    return { processo: numero, erro: 'falha: ' + e.message };
  }
};

window.seiBotaoPonte = function () {
  document.getElementById('btnPonteSEI')?.remove();
  const b = document.createElement('button');
  b.id = 'btnPonteSEI';
  b.textContent = 'Abrir ponte painelAIO';
  b.style.cssText = 'position:fixed;top:120px;left:50%;transform:translateX(-50%);z-index:99999;' +
    'padding:14px 24px;font-size:18px;background:#f60;color:#fff;border:0;border-radius:8px';
  b.onclick = () => {
    window._ponte = window.open('http://127.0.0.1:8765/ponte', 'ponteSEI', 'width=420,height=160');
    b.textContent = window._ponte ? 'ponte aberta' : 'bloqueado';
    if (window._ponte) setTimeout(() => b.remove(), 1500);
  };
  document.body.appendChild(b);
  return 'botão criado: clique nele';
};

window.ponte = (tipo, corpo) => new Promise((ok, falha) => {
  if (!window._ponte || window._ponte.closed) return falha(new Error('ponte fechada: rode seiBotaoPonte() e clique'));
  const id = Math.random().toString(36).slice(2);
  const h = e => {
    if (e.origin === 'http://127.0.0.1:8765' && e.data?.id === id) { removeEventListener('message', h); ok(e.data.resp); }
  };
  addEventListener('message', h);
  window._ponte.postMessage({ tipo, id, corpo }, 'http://127.0.0.1:8765');
  setTimeout(() => { removeEventListener('message', h); falha(new Error('ponte sem resposta')); }, 30000);
});

// Roda em segundo plano dentro da página; consultar window.seiProgresso.
window.seiRodar = function ({ inicio = 0, fim = null, pausa = 400, lote = 5 } = {}) {
  const prog = window.seiProgresso = { lidos: 0, erros: [], enviados: 0, total: null, fim: false, falha: null };
  (async () => {
    try {
      const lista = (await ponte('lista')).slice(inicio, fim ?? undefined);
      prog.total = lista.length;
      let buf = [];
      for (const item of lista) {
        const r = await seiLer(item.processo);
        prog.lidos++;
        if (r.erro) prog.erros.push(`${r.processo}: ${r.erro}`);
        if (/sessão do SEI expirou/.test(r.erro || '')) { prog.falha = 'sessão expirou'; break; }
        buf.push(r);
        if (buf.length >= lote) { prog.enviados = (await ponte('lote', buf)).total; buf = []; }
        await new Promise(s => setTimeout(s, pausa));
      }
      if (buf.length) prog.enviados = (await ponte('lote', buf)).total;
    } catch (e) { prog.falha = e.message; }
    prog.fim = true;
  })();
  return 'rodando: veja window.seiProgresso';
};
'sei_ler.js carregado';

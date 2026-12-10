#!/usr/bin/env python3
"""
Andamentos do SEI → painel. Trabalha junto com a skill sei-andamentos
(.claude/skills/sei-andamentos), que lê o SEI no Chrome do usuário já logado.

Passos:
  1) lista      quais processos ler (AIOs com processo SEI; SNH fica de fora por padrão)
  2) receber    servidor local (127.0.0.1) que recebe do Chrome o que foi lido e grava em
                relatorios/sei/leitura_*.json; o Chrome também busca a lista aqui
  3) importar   grava os andamentos no Supabase e corrige momento e datas dos AIOs pelo SEI

Regras (aprendidas com o usuário em 09/12/2026; detalhes em NOTAS_APRENDIZADO.md):
  Nota Técnica da Secretaria  "Gerado documento público N (Nota Técnica ...)" antes da CGPAC
  Recebido na CGPAC            CGPAC-MCID "Processo recebido na unidade" (o último, depois do pedido)
  Em análise (checklist)       CGPAC-MCID gera "Despacho" depois de receber
  Tramitado ao GAB-SE          GAB-SE-MCID "Processo remetido pela unidade CGPAC-MCID"
  Assinado                     "Assinado Documento N (Ofício ...)" de ofício gerado no GAB-SE (qualquer assinante)
  Concluído                    e-mail registrado no processo depois da assinatura ("E-mail dd/mm/aaaa" = data)
                               ou enviado pelo SEI ("Envio de correspondência eletrônica N (E-mail)")
  Localização no SEI           unidades abertas; GAB-SE tem prioridade
O SEI corrige o painel (inclusive datas e AIOs concluídos cedo pelo TGOV). AIOs em desvio
(pendência, devolvido, impedimento, cancelado) e processos com mais de um AIO só têm a
localização atualizada e vão para o relatório.
Etapas (10/12/2026): o mesmo processo pode levar o AIO de várias etapas, um ciclo
CGPAC → GAB-SE por etapa. Em contrato em etapas, se houver mais de um ciclo desde o pedido
(ou na história toda, sem data de pedido), não dá para saber qual é deste AIO: só a localização,
e o caso vai para o relatório.

Uso:
    python3 python/10_sei_andamentos.py lista [--com-snh] [--com-concluidos-email]
    python3 python/10_sei_andamentos.py receber [--porta 8765]
    python3 python/10_sei_andamentos.py importar [ARQUIVO.json] [--commit]
"""

import argparse
import collections
import datetime
import http.server
import json
import re
import sys

from comum import RELATORIOS, ErroSupabase, SupabaseREST, salvar_csv

PASTA = RELATORIOS / "sei"
ORIGEM_SEI = "https://sei.mi.gov.br"
ORDEM = ["SOLICITADO", "NT_SECRETARIA", "RECEBIDO", "EM_ANALISE", "TRAMITADO_GABSE", "ASSINADO", "CONCLUIDO"]
DESVIOS = {"PENDENCIA_CGPAC", "DEVOLVIDO_SF", "IMPEDIMENTO", "CANCELADO"}
NOME = {"NT_SECRETARIA": "Nota Técnica da Secretaria", "RECEBIDO": "Recebido na CGPAC",
        "EM_ANALISE": "Em análise (checklist)", "TRAMITADO_GABSE": "Tramitado ao GAB-SE",
        "ASSINADO": "Assinado", "CONCLUIDO": "Concluído"}

RE_GERADO = re.compile(r"Gerado documento público (\d+) \(([^)]*)\)")
RE_ASSINADO = re.compile(r"Assinado Documento (\d+) \(([^)]*)\)")
# e-mail recebido de fora e registrado no processo, ou enviado pelo próprio SEI (SNSA faz assim)
RE_EMAIL = re.compile(r"(?:Registro de documento externo público|Envio de correspondência eletrônica) \d+ "
                      r"\(E-mail(?: (\d\d/\d\d/\d{4}))?")


# ---------------------------------------------------------------------------
# Regras
# ---------------------------------------------------------------------------

def _dt(s):
    return datetime.datetime.strptime(s, "%d/%m/%Y %H:%M")


def _br(d):
    return d.strftime("%d/%m/%Y") if d else "—"


def localizacao(abertas):
    if abertas is None:
        return None
    if not abertas:
        return "Não possui andamentos abertos"
    if "GAB-SE-MCID" in abertas:
        return "GAB-SE-MCID"
    if "CGPAC-MCID" in abertas:
        return "CGPAC-MCID"
    nomes = []
    for u in abertas:
        sec = next((s for s in ("SNSA", "SNP", "SEMOB", "SNH") if re.search(rf"(^|-){s}(-|$)", u)), None)
        nomes.append(sec or u)
    return ", ".join(dict.fromkeys(nomes))


def derivar(linhas, dt_solicitacao):
    """linhas: [(datetime, unidade, usuario, descricao)] do mais antigo ao mais novo.
    Devolve {etapa: (data, evidência)} só com as etapas encontradas no ciclo atual."""
    lim = dt_solicitacao - datetime.timedelta(days=7) if dt_solicitacao else None
    no_ciclo = [l for l in linhas if lim is None or l[0].date() >= lim]
    achou = {}

    def primeiro(cond, desde=None):
        return next((l for l in no_ciclo if (desde is None or l[0] >= desde) and cond(l)), None)

    receb = [l for l in no_ciclo if l[1] == "CGPAC-MCID" and l[3] == "Processo recebido na unidade"]
    r = receb[-1] if receb else None

    nts = [l for l in no_ciclo if (m := RE_GERADO.search(l[3])) and m.group(2).startswith("Nota Técnica")
           and (r is None or l[0] <= r[0])]
    if nts:
        achou["NT_SECRETARIA"] = nts[-1]
    if r:
        achou["RECEBIDO"] = r
        ea = primeiro(lambda l: l[1] == "CGPAC-MCID" and (m := RE_GERADO.search(l[3])) and m.group(2).startswith("Despacho"), r[0])
        if ea:
            achou["EM_ANALISE"] = ea
        tr = primeiro(lambda l: l[1] == "GAB-SE-MCID" and l[3] == "Processo remetido pela unidade CGPAC-MCID", r[0])
        if tr:
            achou["TRAMITADO_GABSE"] = tr
            oficios = {m.group(1) for l in no_ciclo if l[0] >= tr[0] and l[1] == "GAB-SE-MCID"
                       and (m := RE_GERADO.search(l[3])) and m.group(2).startswith("Ofício")}
            ass = primeiro(lambda l: (m := RE_ASSINADO.search(l[3])) and m.group(1) in oficios, tr[0])
            if ass:
                achou["ASSINADO"] = ass
                em = primeiro(lambda l: RE_EMAIL.search(l[3]), ass[0])
                if em:
                    achou["CONCLUIDO"] = em
    out = {}
    for etapa, l in achou.items():
        data = l[0].date()
        if etapa == "CONCLUIDO" and (m := RE_EMAIL.search(l[3])) and m.group(1):
            d_email = datetime.datetime.strptime(m.group(1), "%d/%m/%Y").date()
            if d_email <= data:
                data = d_email
        out[etapa] = (data, f"{l[0]:%d/%m/%Y %H:%M} {l[1]}: {l[3]}")
    return out


def ciclos(linhas, dt_solicitacao):
    """Quantas vezes a CGPAC mandou o processo ao GAB-SE desde o pedido (7 dias de folga)."""
    lim = dt_solicitacao - datetime.timedelta(days=7) if dt_solicitacao else None
    return sum(1 for l in linhas if (lim is None or l[0].date() >= lim)
               and l[1] == "GAB-SE-MCID" and l[3] == "Processo remetido pela unidade CGPAC-MCID")


def proposta(aio, etapas, loc):
    """O que mudar no AIO (dict para atualizar_pelo_sei) e um texto do motivo."""
    p = {}
    if loc is not None and loc != (aio.get("localizacao_sei") or None):
        p["localizacao_sei"] = loc
    if aio["momento"] in DESVIOS or not etapas:
        return p, None
    alvo = max(etapas, key=ORDEM.index)
    data = min(etapas[alvo][0], datetime.date.today())
    if aio["momento"] != alvo or aio["momento_desde"] != data.isoformat():
        p["momento"], p["momento_desde"] = alvo, data.isoformat()
    marcos = {"dt_entrada_cgpac": "RECEBIDO", "dt_saida_cgpac": "TRAMITADO_GABSE",
              "dt_assinatura": "ASSINADO", "dt_conclusao": "CONCLUIDO"}
    for campo, etapa in marcos.items():
        novo = etapas[etapa][0].isoformat() if etapa in etapas else None
        if novo != aio.get(campo):
            p[campo] = novo
    motivo = f"{NOME[alvo]} em {_br(data)} — SEI: {etapas[alvo][1]}"
    return p, motivo


# ---------------------------------------------------------------------------
# Subcomandos
# ---------------------------------------------------------------------------

COLS = ("id,numero,versao,nr_instrumento,processo_sei,secretaria,municipio,uf,momento,momento_desde,is_final,"
        "created_by,em_etapas,dt_solicitacao_caixa,dt_entrada_cgpac,dt_saida_cgpac,dt_assinatura,dt_conclusao,localizacao_sei")


def cmd_lista(args):
    sb = SupabaseREST()
    aios = sb.select("v_aio_painel", COLS, {"processo_sei": "not.is.null"}, ordem="id")
    procs = collections.OrderedDict()
    for a in aios:
        if a["secretaria"] == "SNH" and not args.com_snh:
            continue
        # só os em andamento; com --com-concluidos-email, também os concluídos pelo e-mail/TGOV
        if a["is_final"] and not (args.com_concluidos_email and a["momento"] == "CONCLUIDO"
                                  and a["created_by"] == "e-mail GEPAC07"):
            continue
        procs.setdefault(a["processo_sei"].strip(), []).append(a["numero"])
    PASTA.mkdir(parents=True, exist_ok=True)
    lista = [{"processo": p, "aios": n} for p, n in procs.items()]
    (PASTA / "lista.json").write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Processos para ler: {len(lista)} ({sum(len(x['aios']) for x in lista)} AIOs)")
    print(f"Lista: {PASTA / 'lista.json'}")


# A CSP do SEI (default-src 'self') impede a página do SEI de chamar 127.0.0.1. Por isso o
# Chrome abre esta página-ponte numa janela (window.open) e lhe passa os dados por postMessage;
# a ponte, que é deste servidor, busca a lista e grava os lotes no mesmo endereço.
PONTE = """<!DOCTYPE html><meta charset="utf-8"><title>Ponte SEI → painelAIO</title>
<body style="font:14px sans-serif;padding:1em"><b>Ponte SEI → painelAIO</b><p id="s">aguardando o SEI…</p>
<script>
const SEI = "https://sei.mi.gov.br", s = document.getElementById("s");
window.addEventListener("message", async e => {
  if (e.origin !== SEI || !e.data || !e.data.tipo) return;
  const { tipo, id, corpo } = e.data;
  let resp;
  try {
    if (tipo === "lista") resp = await (await fetch("/lista")).json();
    else resp = await (await fetch("/" + tipo, { method: "POST", headers: { "Content-Type": "application/json" },
                                                 body: JSON.stringify(corpo ?? {}) })).json();
    if (tipo === "lote") s.textContent = "recebidos: " + resp.total;
    if (tipo === "fim") s.textContent = "fim: " + resp.total + " processos em " + resp.arquivo;
  } catch (err) { resp = { erro: String(err) }; }
  e.source.postMessage({ id, resp }, SEI);
});
if (window.opener) window.opener.postMessage({ ponte: "pronta" }, SEI);
</script>"""


def cmd_receber(args):
    PASTA.mkdir(parents=True, exist_ok=True)
    destino = PASTA / f"leitura_{datetime.datetime.now():%Y-%m-%d_%H%M}.json"
    lidos = []

    class H(http.server.BaseHTTPRequestHandler):
        def _cors(self):
            if self.headers.get("Origin") == ORIGEM_SEI:
                self.send_header("Access-Control-Allow-Origin", ORIGEM_SEI)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Access-Control-Allow-Private-Network", "true")

        def _resp(self, code, corpo):
            dados = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self._cors()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_GET(self):
            if self.headers.get("Origin") not in (None, ORIGEM_SEI):
                return self._resp(403, {"erro": "origem não permitida"})
            if self.path == "/lista":
                arq = PASTA / "lista.json"
                return self._resp(200, json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else [])
            if self.path == "/ponte":
                dados = PONTE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)
                return None
            return self._resp(200, {"ok": True, "recebidos": len(lidos)})

        def do_POST(self):
            if self.headers.get("Origin") not in (ORIGEM_SEI, f"http://127.0.0.1:{args.porta}"):
                return self._resp(403, {"erro": "origem não permitida"})
            corpo = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"null")
            if self.path == "/lote":
                itens = corpo if isinstance(corpo, list) else [corpo]
                lidos.extend(itens)
                destino.write_text(json.dumps(lidos, ensure_ascii=False), encoding="utf-8")
                print(f"  recebidos {len(lidos)}: " + ", ".join(i.get("processo", "?") for i in itens), flush=True)
                return self._resp(200, {"ok": True, "total": len(lidos)})
            if self.path == "/fim":
                self._resp(200, {"ok": True, "arquivo": destino.name, "total": len(lidos)})
                srv.encerrar = True
                return None
            return self._resp(404, {"erro": "caminho desconhecido"})

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", args.porta), H)
    srv.encerrar = False
    srv.timeout = 5
    fim = datetime.datetime.now() + datetime.timedelta(minutes=args.minutos)
    print(f"Recebendo em http://127.0.0.1:{args.porta} (até {fim:%H:%M}); arquivo: {destino}", flush=True)
    while not srv.encerrar and datetime.datetime.now() < fim:
        srv.handle_request()
    print(f"Fim: {len(lidos)} processos em {destino}" if lidos else "Fim: nada recebido.", flush=True)


def cmd_importar(args):
    arq = args.arquivo or max(PASTA.glob("leitura_*.json"), default=None)
    if not arq:
        sys.exit("Nenhum arquivo relatorios/sei/leitura_*.json. Rode a skill sei-andamentos antes.")
    lidos = json.loads(open(arq, encoding="utf-8").read())
    print(f"Arquivo: {arq} ({len(lidos)} processos)")
    sb = SupabaseREST()
    por_proc = collections.defaultdict(list)
    for a in sb.select("v_aio_painel", COLS, {"processo_sei": "not.is.null"}, ordem="id"):
        por_proc[a["processo_sei"].strip()].append(a)

    procs, andamentos, rel, mudar = [], [], [], []
    for item in lidos:
        proc = item.get("processo", "").strip()
        if item.get("erro"):
            rel.append({"processo": proc, "situacao": f"não lido: {item['erro']}"})
            continue
        # o SEI lista do mais novo para o mais antigo: invertendo, seq 1 = o mais antigo
        linhas = [(_dt(d), u, us, ds) for d, u, us, ds in reversed(item["andamentos"])]
        loc = localizacao(item.get("abertas"))
        procs.append({"processo_sei": proc, "unidades_abertas": item.get("abertas"), "localizacao": loc,
                      "n_andamentos": len(linhas), "lido_em": datetime.datetime.now().astimezone().isoformat()})
        andamentos += [{"processo_sei": proc, "seq": i, "em": l[0].isoformat(), "unidade": l[1],
                        "usuario": l[2], "descricao": l[3]} for i, l in enumerate(linhas, 1)]
        aios = por_proc.get(proc, [])
        if not aios:
            rel.append({"processo": proc, "localizacao": loc, "situacao": "nenhum AIO com este processo"})
            continue
        sol = datetime.date.fromisoformat(aios[0]["dt_solicitacao_caixa"]) if aios[0]["dt_solicitacao_caixa"] else None
        etapas = derivar(linhas, sol)
        base = {"processo": proc, "localizacao": loc,
                "etapas_sei": "; ".join(f"{NOME.get(e, e)} {_br(d)}" for e, (d, _) in sorted(etapas.items(), key=lambda x: ORDEM.index(x[0])))}
        for a in aios:
            linha = {**base, "aio": a["numero"], "instrumento": a["nr_instrumento"],
                     "municipio": f"{a['municipio']}/{a['uf']}", "momento_painel": a["momento"],
                     "desde_painel": a["momento_desde"]}
            if len(aios) > 1:
                p, motivo = proposta(a, {}, loc)
                linha["situacao"] = f"processo com {len(aios)} AIOs (etapas): só a localização; revisar"
            elif a["em_etapas"] and (n := ciclos(linhas, sol)) > 1:
                p, motivo = proposta(a, {}, loc)
                linha["situacao"] = (f"contrato em etapas com {n} ciclos CGPAC→GAB-SE no SEI "
                                     f"{'desde o pedido' if sol else '(sem data do pedido)'}: só a localização; revisar")
            else:
                p, motivo = proposta(a, etapas, loc)
                if a["momento"] in DESVIOS:
                    linha["situacao"] = "AIO em desvio: só a localização"
                elif not etapas:
                    linha["situacao"] = "sem andamento do fluxo no SEI: só a localização"
                else:
                    linha["situacao"] = "atualizar" if "momento" in p or any(k.startswith("dt_") for k in p) else "já confere"
            linha["muda"] = ", ".join(f"{k}={v}" for k, v in p.items())
            rel.append(linha)
            if p:
                mudar.append((a, p, motivo))

    cont = collections.Counter(r["situacao"] for r in rel)
    print(f"Andamentos lidos: {len(andamentos)} em {len(procs)} processos")
    for s, n in cont.most_common():
        print(f"  {n:4d}  {s}")
    for a, p, motivo in mudar:
        if "momento" in p:
            print(f"  AIO {a['numero']}: {a['momento']} ({a['momento_desde']}) -> {motivo}")
    cols = ["processo", "aio", "instrumento", "municipio", "momento_painel", "desde_painel", "etapas_sei",
            "localizacao", "situacao", "muda"]
    print(f"Relatório: {salvar_csv('sei_atualizacao', rel, cols)}")

    if not args.commit:
        print("\nSimulação: nada foi gravado. Rode de novo com --commit.")
        return

    sb.upsert("sei_processo", procs, on_conflict="processo_sei")
    sb.upsert("sei_andamento", andamentos, on_conflict="processo_sei,seq", lote=1000)
    for p in procs:  # se o SEI tiver menos andamentos que antes, tira as sobras
        sb._checa(sb._req.delete(f"{sb.base}/sei_andamento", headers=sb.h, timeout=60,
                                 params={"processo_sei": f"eq.{p['processo_sei']}", "seq": f"gt.{p['n_andamentos']}"}))
    feitos, erros = 0, []
    for a, p, motivo in mudar:
        obs = f"Atualizado pela leitura do SEI. {motivo}" if motivo else "Localização atualizada pela leitura do SEI."
        try:
            sb.rpc("atualizar_pelo_sei", {"p_aio": a["id"], "p_versao": a["versao"], "p": p, "p_obs": obs[:500]})
            feitos += 1
        except ErroSupabase as e:
            erros.append((f"AIO {a['numero']}", str(e)))
    print(f"\nGravado: {len(andamentos)} andamentos, {feitos} AIOs atualizados, {len(erros)} erros.")
    for chave, e in erros[:20]:
        print(f"  {chave}: {e}")
    sb.log("10_sei_andamentos", "sei->supabase", feitos, ok=not erros,
           detalhe={"processos": len(procs), "andamentos": len(andamentos), "erros": erros[:50]})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("lista")
    s.add_argument("--com-snh", action="store_true")
    s.add_argument("--com-concluidos-email", action="store_true")
    s = sub.add_parser("receber")
    s.add_argument("--porta", type=int, default=8765)
    s.add_argument("--minutos", type=int, default=120)
    s = sub.add_parser("importar")
    s.add_argument("arquivo", nargs="?")
    s.add_argument("--commit", action="store_true")
    args = ap.parse_args()
    {"lista": cmd_lista, "receber": cmd_receber, "importar": cmd_importar}[args.cmd](args)


if __name__ == "__main__":
    main()

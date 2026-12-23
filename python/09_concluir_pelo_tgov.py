#!/usr/bin/env python3
"""
Dupla checagem da conclusão. A AIO "Emitida" no TransfereGov NÃO prova que a AIO
saiu: a Caixa às vezes marca como emitida no disparo automático (decisão do
usuário, 23/12/2026). Por isso o TGOV sozinho nunca conclui um AIO.

Só pode concluir quando há as duas coisas:
  1) assinatura registrada no painel (dt_assinatura, pela leitura do SEI ou pela equipe); e
  2) AIO emitida no TGOV no dia da assinatura ou depois.
E ainda: tipo EMISSAO, contrato sem etapas, único AIO em andamento do contrato e
processo não lido no SEI (quando foi lido, o SEI decide pelo 10_sei_andamentos.py).

Os outros AIOs emitidos no TGOV vão para relatorios/tgov_revisar_*.csv, e os que já
estão Concluídos sem assinatura nem confirmação, para relatorios/tgov_sem_prova_*.csv.
A sincronização (rodar_sync.py) roda este script sem --commit: só relata.
Não precisa de VPN.

Uso:
    python3 python/09_concluir_pelo_tgov.py            # só relata
    python3 python/09_concluir_pelo_tgov.py --commit   # conclui os que passam nas duas checagens
"""

import argparse
import collections
import datetime
import sys

from comum import ErroSupabase, SupabaseREST, salvar_csv


def _dt(v):
    return datetime.date.fromisoformat(v[:10]) if v else None


def _br(d):
    return d.strftime("%d/%m/%Y") if d else "?"


def motivo_para_revisar(a, abertos_no_contrato, lidos_no_sei):
    if (a["processo_sei"] or "").strip() in lidos_no_sei:
        return "processo lido no SEI: o SEI decide"
    if a["em_etapas"]:
        return "contrato em etapas"
    if a["tipo"] == "CONVALIDACAO":
        return "convalidação"
    if a["tipo"] != "EMISSAO":
        return "sem tipo"
    sol, emi = _dt(a["dt_solicitacao_caixa"]), _dt(a["dt_emissao_aio_tgov"])
    if not sol:
        return "sem data de solicitação à Caixa"
    if emi < sol:
        return "emissão no TGOV anterior à solicitação"
    if abertos_no_contrato > 1:
        return "contrato com mais de um AIO em andamento"
    ass = _dt(a["dt_assinatura"])
    if not ass:
        return "sem assinatura: pode ser o disparo automático da Caixa"
    if emi < ass:
        return "emissão no TGOV anterior à assinatura: pode ser o disparo automático da Caixa"
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--commit", action="store_true", help="grava no Supabase (sem isso é só simulação)")
    args = ap.parse_args()
    hoje = datetime.date.today()

    sb = SupabaseREST()
    aios = sb.select("v_aio_painel",
                     "id,numero,versao,contrato_id,nr_instrumento,municipio,uf,secretaria,tipo,momento,momento_nome,"
                     "is_desvio,is_final,em_etapas,processo_sei,dt_solicitacao_caixa,dt_assinatura,dt_conclusao,"
                     "situacao_aio_tgov,dt_emissao_aio_tgov,created_by,updated_by",
                     ordem="id")
    abertos = collections.Counter(a["contrato_id"] for a in aios if not a["is_final"])
    lidos_no_sei = {p["processo_sei"].strip() for p in sb.select("sei_processo", "processo_sei", ordem="processo_sei")}

    concluir, revisar = [], []
    for a in aios:
        if a["is_final"] or a["is_desvio"]:
            continue
        if a["situacao_aio_tgov"] != "Emitida" or not a["dt_emissao_aio_tgov"]:
            continue
        motivo = motivo_para_revisar(a, abertos[a["contrato_id"]], lidos_no_sei)
        linha = {k: a[k] for k in ("numero", "nr_instrumento", "municipio", "uf", "secretaria", "tipo",
                                   "momento_nome", "dt_solicitacao_caixa", "dt_assinatura", "dt_emissao_aio_tgov")}
        if motivo:
            revisar.append({**linha, "motivo": motivo})
        else:
            concluir.append((a, min(_dt(a["dt_emissao_aio_tgov"]), hoje), linha))

    print(f"AIOs em andamento com AIO emitida no TGOV: {len(concluir) + len(revisar)}")
    print(f"  passam para CONCLUIDO: {len(concluir)}")
    print(f"  para revisar: {len(revisar)}  {dict(collections.Counter(r['motivo'] for r in revisar))}")
    for _, dt, l in concluir[:30]:
        print(f"  AIO {l['numero']} | {l['nr_instrumento']} {l['municipio']}/{l['uf']} | {l['momento_nome']} -> Concluído em {_br(dt)}")
    if revisar:
        cols = ["numero", "nr_instrumento", "municipio", "uf", "secretaria", "tipo", "momento_nome",
                "dt_solicitacao_caixa", "dt_assinatura", "dt_emissao_aio_tgov", "motivo"]
        print(f"Relatório para revisar: {salvar_csv('tgov_revisar', revisar, cols)}")

    # já concluídos pelo e-mail/TGOV sem assinatura e sem ninguém (equipe ou SEI) ter confirmado
    sem_prova = [a for a in aios if a["momento"] == "CONCLUIDO" and not a["dt_assinatura"]
                 and a["created_by"] == "e-mail GEPAC07"
                 and "@" not in (a["updated_by"] or "") and a["updated_by"] != "leitura SEI"]
    if sem_prova:
        cols = ["numero", "nr_instrumento", "municipio", "uf", "secretaria", "dt_solicitacao_caixa",
                "dt_conclusao", "situacao_aio_tgov", "dt_emissao_aio_tgov"]
        cam = salvar_csv("tgov_sem_prova", [{k: a[k] for k in cols} for a in sem_prova], cols)
        print(f"Concluídos só pelo TGOV, sem assinatura registrada: {len(sem_prova)}  "
              f"{dict(collections.Counter(a['secretaria'] for a in sem_prova))}\nRelatório: {cam}")

    if not args.commit:
        print("\nSimulação: nada foi gravado. Rode de novo com --commit.")
        return

    feitos, erros = 0, []
    for a, dt, _ in concluir:
        try:
            sb.rpc("mudar_momento", {"p_aio": a["id"], "p_momento": "CONCLUIDO", "p_data": dt.isoformat(),
                                     "p_obs": f"Assinada em {_br(_dt(a['dt_assinatura']))} e emitida no TransfereGov em {_br(dt)} (dupla checagem).",
                                     "p_versao": a["versao"]})
            feitos += 1
        except ErroSupabase as e:
            erros.append((f"AIO {a['numero']}", str(e)))

    print(f"\nGravado: {feitos} concluídos, {len(erros)} erros.")
    for chave, e in erros[:20]:
        print(f"  {chave}: {e}")
    sb.log("09_concluir_pelo_tgov", "tgov->supabase", feitos, ok=not erros,
           detalhe={"revisar": len(revisar), "erros": erros[:50]})
    if erros:
        sys.exit(1)


if __name__ == "__main__":
    main()

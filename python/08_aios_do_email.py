#!/usr/bin/env python3
"""
Cria no painel os AIOs que chegaram por e-mail da Caixa (GEPAC07) e ainda não
estão cadastrados, para as secretarias escolhidas (padrão: SNH). Não precisa de
VPN: lê a tabela referencia do Supabase, que o 03_sync_referencia.py preenche
com a data do e-mail e a situação da AIO no TransfereGov.

Para cada instrumento com e-mail e sem nenhum AIO no painel (nem excluído):
  - AIO emitida no TGOV no dia do pedido ou depois -> entra como CONCLUIDO, na data de emissão
  - ainda não emitida       -> entra como SOLICITADO, na data do e-mail
Depois, o 09_concluir_pelo_tgov.py passa para CONCLUIDO os AIOs (destes e dos
demais) cuja AIO aparecer emitida no TGOV.
Responsável: RESPONSAVEL_<SECRETARIA> do config.env (ex. RESPONSAVEL_SNH), se houver.

Uso:
    python3 python/08_aios_do_email.py                     # simulação
    python3 python/08_aios_do_email.py --commit
    python3 python/08_aios_do_email.py --secretaria SNH SNSA --commit
"""

import argparse
import collections
import datetime
import sys

from comum import ErroSupabase, SupabaseREST, cfg, salvar_csv

AUTOR = "e-mail GEPAC07"


def _dt(v):
    return datetime.date.fromisoformat(v[:10]) if v else None


def _br(d):
    return d.strftime("%d/%m/%Y") if d else "?"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--secretaria", nargs="+", default=["SNH"])
    ap.add_argument("--commit", action="store_true", help="grava no Supabase (sem isso é só simulação)")
    args = ap.parse_args()
    hoje = datetime.date.today()

    sb = SupabaseREST()
    secs = ",".join(args.secretaria)
    refs = sb.select("referencia", "*", {"dt_aio_recebido_email": "not.is.null", "secretaria": f"in.({secs})"}, ordem="nr_instrumento")
    contratos = {c["nr_instrumento"]: c["id"] for c in sb.select("contrato", "id,nr_instrumento", ordem="id") if c["nr_instrumento"]}
    com_aio = {a["contrato_id"] for a in sb.select("aio", "contrato_id", ordem="id")}   # inclui excluídos: não recria

    novos = []
    for r in refs:
        if contratos.get(r["nr_instrumento"]) in com_aio:
            continue
        dt_email = _dt(r["dt_aio_recebido_email"])
        dt_tgov = _dt(r["dt_emissao_aio_tgov"])
        # emissão anterior ao pedido é a AIO automática do TGOV, que a Caixa cancela antes de pedir ao MCID
        emitida = r["situacao_aio_tgov"] == "Emitida" and bool(dt_tgov) and dt_tgov >= dt_email
        momento = "CONCLUIDO" if emitida else "SOLICITADO"
        desde = min(dt_tgov or dt_email, hoje) if emitida else min(dt_email, hoje)
        obs = f"Criado automaticamente a partir do e-mail da GEPAC07 de {_br(dt_email)}."
        if emitida:
            obs += f" AIO emitida no TransfereGov em {_br(dt_tgov)}."
        novos.append({
            "instrumento": r["nr_instrumento"], "municipio": r["municipio"], "uf": r["uf"],
            "secretaria": r["secretaria"], "modalidade": r["modalidade"], "momento": momento,
            "momento_desde": desde, "dt_email": dt_email, "dt_tgov": dt_tgov,
            "payload": {
                "autor": AUTOR,
                "contrato": {
                    "nr_instrumento": r["nr_instrumento"], "nr_operacao": r["nr_operacao"],
                    "nr_proposta": r["nr_proposta"], "processo_sei": r["processo_sei"],
                    "proponente": r["proponente"], "municipio": r["municipio"], "uf": r["uf"],
                    "descricao": r["objeto"], "secretaria": r["secretaria"], "modalidade": r["modalidade"],
                    "fase_pac": r["fase_pac"], "cod_tci": r["cod_tci"], "tci": r["tci"],
                },
                "aio": {
                    "etapas": [], "tipo": "EMISSAO", "momento": momento, "momento_desde": desde,
                    "responsavel": cfg(f"RESPONSAVEL_{r['secretaria']}"),
                    "dt_solicitacao_caixa": dt_email, "dt_conclusao": desde if emitida else None,
                    "valor_solicitado": r["valor_repasse"], "tgov": r["tgov"], "obs": obs,
                },
            },
        })

    print(f"Secretarias: {secs} — {len(refs)} instrumentos com e-mail da GEPAC07")
    print(f"Novos AIOs: {len(novos)}  {dict(collections.Counter(n['momento'] for n in novos))}")
    if novos:
        print(f"  e-mails de {_br(min(n['dt_email'] for n in novos))} a {_br(max(n['dt_email'] for n in novos))}")
    caminho = salvar_csv("aios_do_email", novos,
                         ["instrumento", "municipio", "uf", "secretaria", "modalidade", "momento",
                          "momento_desde", "dt_email", "dt_tgov"])
    print(f"Relatório: {caminho}")

    if not args.commit:
        print("\nSimulação: nada foi gravado. Rode de novo com --commit.")
        return

    criados, erros = 0, []
    for n in novos:
        try:
            sb.rpc("criar_aio", {"p": n["payload"]})
            criados += 1
        except ErroSupabase as e:
            erros.append((n["instrumento"], str(e)))
    print(f"\nGravado: {criados} AIOs criados, {len(erros)} erros.")
    for chave, e in erros[:20]:
        print(f"  {chave}: {e}")
    sb.log("08_aios_do_email", "email->supabase", criados, ok=not erros,
           detalhe={"secretarias": args.secretaria, "erros": erros[:50]})
    if erros:
        sys.exit(1)


if __name__ == "__main__":
    main()

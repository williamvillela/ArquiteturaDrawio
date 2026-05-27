"""
correlate.py — cruza nós D365 + AWS + C# e gera edges cross-source.

Fase 1: regras determinísticas.
Fase 2: LLM (opcional; quando --llm-prompt-out informado, gera prompt pra revisão externa).
Fase 3: validação.

Uso:
    python scripts/correlate.py \
        --d365 outputs/d365_nodes.json \
        --aws outputs/aws_nodes.json \
        --csharp outputs/csharp_nodes.json \
        --out outputs/edges.json \
        --review outputs/review_queue.json \
        --threshold 0.6 \
        [--llm-prompt-out outputs/llm_prompt.txt] \
        [--llm-result-in outputs/llm_result.json]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ALLOWED_KINDS = {
    "calls", "publishes", "consumes", "reads", "writes",
    "deploys", "triggers", "executes", "uses", "operates_on",
}


def load_json(p: str | None) -> dict:
    if not p:
        return {"nodes": [], "internal_edges": []}
    pp = Path(p)
    if not pp.exists():
        return {"nodes": [], "internal_edges": []}
    return json.loads(pp.read_text())


def rule_edges(d365: dict, aws: dict, cs: dict) -> list[dict]:
    edges: list[dict] = []
    cs_by_fqn = {n["props"].get("fqn"): n for n in cs.get("nodes", []) if n["props"].get("fqn")}
    aws_nodes = aws.get("nodes", [])

    # 1) D365 step.class == C# fqn → executes
    for s in d365.get("nodes", []):
        if s["type"] != "d365.plugin_step":
            continue
        cls = s["props"].get("class")
        if cls and cls in cs_by_fqn:
            edges.append({
                "from": s["id"],
                "to": cs_by_fqn[cls]["id"],
                "kind": "executes",
                "confidence": 1.0,
                "evidence": [f"d365.PluginTypeName={cls} == csharp.fqn"],
            })

    # 2) Custom API → C# class
    for s in d365.get("nodes", []):
        if s["type"] != "d365.custom_api":
            continue
        cls = s["props"].get("class")
        if cls and cls in cs_by_fqn:
            edges.append({
                "from": s["id"],
                "to": cs_by_fqn[cls]["id"],
                "kind": "executes",
                "confidence": 1.0,
                "evidence": [f"CustomApi.PluginTypeName={cls}"],
            })

    # 3) Lambda handler começa com C# fqn
    for a in aws_nodes:
        if a["type"] != "aws.lambda":
            continue
        handler = a["props"].get("handler", "")
        if not handler:
            continue
        prefix = handler.split("::")[0].split(",")[0].strip()
        for fqn, cs_node in cs_by_fqn.items():
            if prefix and (prefix == fqn or fqn.startswith(prefix) or prefix.startswith(fqn)):
                edges.append({
                    "from": a["id"],
                    "to": cs_node["id"],
                    "kind": "deploys",
                    "confidence": 1.0,
                    "evidence": [f"lambda.handler={handler} ~ csharp.fqn={fqn}"],
                })
                break

    # 4) C# external_calls literal == AWS resource literal
    aws_index = _index_aws(aws_nodes)
    for c in cs.get("nodes", []):
        for call in c["props"].get("external_calls", []) or []:
            target = call.get("target") or call.get("url_literal")
            if not target:
                continue
            match = aws_index.get(target.rstrip("/"))
            if match:
                kind = {
                    "sqs": "publishes",
                    "s3": "writes",
                    "dynamodb": "writes",
                    "http": "calls",
                }.get(call["kind"], "calls")
                edges.append({
                    "from": c["id"],
                    "to": match["id"],
                    "kind": kind,
                    "confidence": 1.0,
                    "evidence": [f"csharp.{call['kind']}.target={target} matches {match['id']}"],
                })

    return edges


def _index_aws(aws_nodes: list[dict]) -> dict:
    idx: dict[str, dict] = {}
    for n in aws_nodes:
        props = n.get("props", {})
        for key in ("function_name", "name", "QueueName", "BucketName", "TableName",
                    "domain_name", "function_url"):
            v = props.get(key)
            if isinstance(v, str):
                idx[v.rstrip("/")] = n
        if isinstance(props.get("invoke_url"), str):
            idx[props["invoke_url"].rstrip("/")] = n
    return idx


def build_llm_prompt(d365: dict, aws: dict, cs: dict, existing: list[dict]) -> str:
    summarized = {
        "d365_nodes": [
            {"id": n["id"], "type": n["type"], "label": n["label"],
             "props_resumo": {"class": n["props"].get("class")}}
            for n in d365.get("nodes", [])
        ],
        "aws_nodes": [
            {"id": n["id"], "type": n["type"], "label": n["label"],
             "props_resumo": {
                 "function_name": n["props"].get("function_name") or n["props"].get("name"),
                 "handler": n["props"].get("handler"),
                 "env": n["props"].get("env") or n["props"].get("environment"),
                 "domain_name": n["props"].get("domain_name"),
             }}
            for n in aws.get("nodes", [])
        ],
        "csharp_nodes": [
            {"id": n["id"], "type": n["type"], "label": n["label"],
             "props_resumo": {
                 "fqn": n["props"].get("fqn"),
                 "external_calls": n["props"].get("external_calls"),
             }}
            for n in cs.get("nodes", [])
        ],
        "existing_edges": [{"from": e["from"], "to": e["to"], "kind": e["kind"]} for e in existing],
    }

    prompt = f"""SYSTEM:
Tu é um analisador de arquitetura. Recebe 3 listas de nós (D365, AWS, C#)
e existing_edges (já detectadas por regras). Infere edges CROSS-source ainda não detectados.

REGRAS DURAS:
1. Só usar IDs que existem nas listas. NUNCA inventar nós.
2. Cada edge precisa de evidência textual.
3. Confidence 0-1. <0.6 marca needs_review=true.
4. Tipos permitidos: calls|publishes|consumes|reads|writes|deploys|triggers.
5. Não duplicar edges já em existing_edges.

FOCO:
- csharp.external_calls.url_literal (substring/match) ↔ aws.apigw.domain_name / aws.lambda.function_url
- csharp.external_calls.target ↔ aws.sqs.name / aws.s3.bucket / aws.dynamodb.table
- aws.lambda.env (URLs/queue names) ↔ d365 ou outros aws
- url_dynamic=true em csharp → tentar inferir; baixar confidence

FORMATO SAÍDA (JSON estrito, nada além):
{{"edges":[{{"from":"...","to":"...","kind":"...","confidence":0.x,
            "evidence":["..."],"needs_review":bool}}]}}

DADOS:
{json.dumps(summarized, indent=2, ensure_ascii=False)}
"""
    return prompt


def validate(all_nodes: list[dict], edges: list[dict], threshold: float):
    ids = {n["id"] for n in all_nodes}
    final, review, rejected = [], [], 0
    seen = set()
    for e in edges:
        key = (e["from"], e["to"], e["kind"])
        if key in seen:
            continue
        seen.add(key)
        if e["from"] not in ids or e["to"] not in ids:
            rejected += 1
            continue
        if e["kind"] not in ALLOWED_KINDS:
            rejected += 1
            continue
        if e.get("confidence", 0) < threshold or e.get("needs_review"):
            review.append(e)
        else:
            final.append(e)
    return final, review, rejected


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--d365", default="outputs/d365_nodes.json")
    p.add_argument("--aws", default="outputs/aws_nodes.json")
    p.add_argument("--csharp", default="outputs/csharp_nodes.json")
    p.add_argument("--out", default="outputs/edges.json")
    p.add_argument("--review", default="outputs/review_queue.json")
    p.add_argument("--threshold", type=float, default=0.6)
    p.add_argument("--llm-prompt-out", default=None,
                   help="Se informado, escreve prompt LLM aqui pra revisão externa")
    p.add_argument("--llm-result-in", default=None,
                   help="JSON com edges retornados pelo LLM (formato {edges:[...]})")
    args = p.parse_args()

    d365 = load_json(args.d365)
    aws = load_json(args.aws)
    cs = load_json(args.csharp)

    all_nodes = d365.get("nodes", []) + aws.get("nodes", []) + cs.get("nodes", [])
    internal = d365.get("internal_edges", []) + aws.get("internal_edges", []) + cs.get(
        "internal_edges", []
    )

    deterministic = rule_edges(d365, aws, cs)

    llm_edges: list[dict] = []
    if args.llm_prompt_out:
        Path(args.llm_prompt_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.llm_prompt_out).write_text(
            build_llm_prompt(d365, aws, cs, deterministic), encoding="utf-8"
        )
        print(f"Prompt LLM escrito em {args.llm_prompt_out}", file=sys.stderr)
    if args.llm_result_in:
        try:
            llm_payload = json.loads(Path(args.llm_result_in).read_text())
            llm_edges = llm_payload.get("edges", [])
        except Exception as exc:
            print(f"WARN: não consegui ler --llm-result-in: {exc}", file=sys.stderr)

    all_edges = internal + deterministic + llm_edges
    final, review, rejected = validate(all_nodes, all_edges, args.threshold)

    out = {
        "generated_at": dt.datetime.utcnow().isoformat() + "Z",
        "stats": {
            "deterministic": len(deterministic),
            "llm": len(llm_edges),
            "internal": len(internal),
            "final": len(final),
            "review": len(review),
            "rejected": rejected,
        },
        "edges": final,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False))
    Path(args.review).write_text(json.dumps({"edges": review}, indent=2, ensure_ascii=False))

    print(
        f"Correlate: final={len(final)} review={len(review)} "
        f"rejected={rejected} → {args.out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

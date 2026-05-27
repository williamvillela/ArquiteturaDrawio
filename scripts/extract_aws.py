"""
extract_aws.py — parseia IaC AWS (Terraform / CloudFormation).

Uso:
    python scripts/extract_aws.py --path <dir> [--format auto|terraform|cloudformation] --out <json>
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

TF_REF_RE = re.compile(r"\$\{([a-zA-Z0-9_]+)\.([a-zA-Z0-9_]+)\.([a-zA-Z0-9_]+)\}")

TYPE_MAP_TF = {
    "aws_lambda_function": "aws.lambda",
    "aws_apigatewayv2_api": "aws.apigw",
    "aws_api_gateway_rest_api": "aws.apigw",
    "aws_apigatewayv2_domain_name": "aws.apigw_domain",
    "aws_sqs_queue": "aws.sqs",
    "aws_sns_topic": "aws.sns",
    "aws_s3_bucket": "aws.s3",
    "aws_db_instance": "aws.rds",
    "aws_rds_cluster": "aws.rds",
    "aws_dynamodb_table": "aws.dynamodb",
    "aws_cloudwatch_event_rule": "aws.eventbridge",
    "aws_scheduler_schedule": "aws.scheduler",
    "aws_iam_role": "aws.iam_role",
    "aws_secretsmanager_secret": "aws.secrets",
    "aws_sfn_state_machine": "aws.stepfunctions",
    "aws_cloudwatch_log_group": "aws.cloudwatch",
}

TYPE_MAP_CFN = {
    "AWS::Lambda::Function": "aws.lambda",
    "AWS::ApiGatewayV2::Api": "aws.apigw",
    "AWS::ApiGateway::RestApi": "aws.apigw",
    "AWS::SQS::Queue": "aws.sqs",
    "AWS::SNS::Topic": "aws.sns",
    "AWS::S3::Bucket": "aws.s3",
    "AWS::RDS::DBInstance": "aws.rds",
    "AWS::DynamoDB::Table": "aws.dynamodb",
    "AWS::Events::Rule": "aws.eventbridge",
    "AWS::IAM::Role": "aws.iam_role",
    "AWS::SecretsManager::Secret": "aws.secrets",
    "AWS::StepFunctions::StateMachine": "aws.stepfunctions",
    "AWS::Logs::LogGroup": "aws.cloudwatch",
    "AWS::Serverless::Function": "aws.lambda",
}


def detect_format(path: Path) -> str:
    if any(path.rglob("*.tf")):
        return "terraform"
    for f in list(path.rglob("*.yaml")) + list(path.rglob("*.yml")) + list(path.rglob("*.json")):
        try:
            txt = f.read_text(errors="ignore")[:4000]
        except OSError:
            continue
        if "AWSTemplateFormatVersion" in txt or "Resources:" in txt:
            return "cloudformation"
    return "unknown"


def parse_terraform(root: Path, repo_label: str) -> tuple[list[dict], list[dict]]:
    try:
        import hcl2  # type: ignore
    except ImportError:
        print("Falta python-hcl2: pip install python-hcl2", file=sys.stderr)
        sys.exit(2)
    nodes: list[dict] = []
    edges: list[dict] = []
    for tf in root.rglob("*.tf"):
        try:
            with tf.open() as fh:
                data = hcl2.load(fh)
        except Exception as exc:
            print(f"WARN hcl2 fail {tf}: {exc}", file=sys.stderr)
            continue
        resources = data.get("resource", [])
        for block in resources:
            for rtype, instances in block.items():
                tname = TYPE_MAP_TF.get(rtype, f"aws.{rtype.replace('aws_', '')}")
                for name, props_list in instances.items():
                    props = props_list if isinstance(props_list, dict) else (
                        props_list[0] if isinstance(props_list, list) and props_list else {}
                    )
                    nid = f"{tname}.{name}"
                    rel = f"{repo_label}/{tf.relative_to(tf.anchor)}"
                    flat_props = _flatten(props)
                    nodes.append({
                        "id": nid,
                        "type": tname,
                        "label": flat_props.get("function_name") or flat_props.get("name") or name,
                        "source": "aws",
                        "evidence": f"{rel}",
                        "props": flat_props,
                    })
                    # achar refs
                    for m in TF_REF_RE.finditer(json.dumps(props, default=str)):
                        ref_type, ref_name, _attr = m.groups()
                        target_type = TYPE_MAP_TF.get(ref_type)
                        if target_type:
                            edges.append({
                                "from": nid,
                                "to": f"{target_type}.{ref_name}",
                                "kind": "uses",
                                "confidence": 1.0,
                                "evidence": [f"ref ${{{ref_type}.{ref_name}}}"],
                            })
    return nodes, edges


def _flatten(props: object) -> dict:
    """Reduz lista wrappers comuns no parse hcl2."""
    if isinstance(props, list) and len(props) == 1 and isinstance(props[0], dict):
        return _flatten(props[0])
    if isinstance(props, dict):
        out = {}
        for k, v in props.items():
            if isinstance(v, list) and len(v) == 1 and isinstance(v[0], (str, int, float, bool)):
                out[k] = v[0]
            else:
                out[k] = v
        return out
    return {"value": props}


def parse_cloudformation(root: Path, repo_label: str) -> tuple[list[dict], list[dict]]:
    try:
        import yaml  # type: ignore
    except ImportError:
        print("Falta pyyaml: pip install pyyaml", file=sys.stderr)
        sys.exit(2)

    class _Loader(yaml.SafeLoader):
        pass

    def _construct(loader, node):
        if isinstance(node, yaml.ScalarNode):
            return {node.tag.lstrip("!"): loader.construct_scalar(node)}
        if isinstance(node, yaml.SequenceNode):
            return {node.tag.lstrip("!"): loader.construct_sequence(node)}
        return {node.tag.lstrip("!"): loader.construct_mapping(node)}

    for tag in ("!Ref", "!GetAtt", "!Sub", "!Join", "!ImportValue", "!FindInMap"):
        _Loader.add_constructor(tag, _construct)

    nodes: list[dict] = []
    edges: list[dict] = []
    candidates = list(root.rglob("*.yaml")) + list(root.rglob("*.yml")) + list(root.rglob("*.json"))
    for f in candidates:
        try:
            txt = f.read_text(errors="ignore")
        except OSError:
            continue
        if "Resources" not in txt:
            continue
        try:
            if f.suffix == ".json":
                doc = json.loads(txt)
            else:
                doc = yaml.load(txt, Loader=_Loader)
        except Exception as exc:
            print(f"WARN yaml fail {f}: {exc}", file=sys.stderr)
            continue
        for logical_id, body in (doc.get("Resources") or {}).items():
            if not isinstance(body, dict):
                continue
            rtype = body.get("Type", "")
            tname = TYPE_MAP_CFN.get(rtype, f"aws.{rtype.split('::')[-1].lower()}")
            props = body.get("Properties", {}) or {}
            nid = f"{tname}.{logical_id}"
            nodes.append({
                "id": nid,
                "type": tname,
                "label": props.get("FunctionName") or props.get("QueueName") or logical_id,
                "source": "aws",
                "evidence": f"{repo_label}/{f.relative_to(f.anchor)}",
                "props": _stringify(props),
            })
            for ref in _find_refs(props):
                target_logical = ref
                # tipo do alvo desconhecido aqui; usar best-effort
                edges.append({
                    "from": nid,
                    "to": f"aws.unknown.{target_logical}",
                    "kind": "uses",
                    "confidence": 0.8,
                    "evidence": [f"!Ref {target_logical}"],
                })
    return nodes, edges


def _stringify(o: object) -> dict:
    if isinstance(o, dict):
        return {k: _stringify(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_stringify(x) for x in o]  # type: ignore
    return o  # type: ignore


def _find_refs(o: object) -> list[str]:
    refs: list[str] = []
    if isinstance(o, dict):
        for k, v in o.items():
            if k == "Ref" and isinstance(v, str):
                refs.append(v)
            elif k == "GetAtt":
                if isinstance(v, list) and v:
                    refs.append(v[0])
                elif isinstance(v, str):
                    refs.append(v.split(".")[0])
            else:
                refs.extend(_find_refs(v))
    elif isinstance(o, list):
        for x in o:
            refs.extend(_find_refs(x))
    return refs


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--path", required=True)
    p.add_argument("--format", default="auto", choices=("auto", "terraform", "cloudformation"))
    p.add_argument("--repo-label", default=None)
    p.add_argument("--out", required=True)
    args = p.parse_args()

    root = Path(args.path).resolve()
    label = args.repo_label or root.name
    fmt = args.format if args.format != "auto" else detect_format(root)
    if fmt == "unknown":
        print(f"ERRO: formato IaC não detectado em {root}", file=sys.stderr)
        return 1

    if fmt == "terraform":
        nodes, edges = parse_terraform(root, label)
    else:
        nodes, edges = parse_cloudformation(root, label)

    out = {
        "source": "aws",
        "format": fmt,
        "generated_at": dt.datetime.utcnow().isoformat() + "Z",
        "nodes": nodes,
        "internal_edges": edges,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    print(f"AWS ({fmt}): {len(nodes)} nodes, {len(edges)} edges → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

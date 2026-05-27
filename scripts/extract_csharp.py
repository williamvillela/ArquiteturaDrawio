"""
extract_csharp.py — analisa repos C# (modo regex; fallback se Roslyn indisponível).

Detecta:
- Classes que implementam IPlugin
- Custom APIs (atributo CrmPluginRegistration)
- Workflow activities (CodeActivity)
- Lambda handlers (FunctionHandler / [LambdaFunction])
- Chamadas externas: HttpClient, AWS SDK (SQS/S3/DynamoDB)

Uso:
    python scripts/extract_csharp.py --path <dir> --out <json>
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

NAMESPACE_RE = re.compile(r"^\s*namespace\s+([\w\.]+)", re.MULTILINE)
CLASS_RE = re.compile(
    r"(?P<attrs>(?:\[[^\]]+\]\s*)*)"
    r"(?:public|internal|private|protected|\s)+class\s+(?P<name>\w+)"
    r"(?:\s*:\s*(?P<bases>[^\{]+))?",
    re.MULTILINE,
)
HTTP_RE = re.compile(
    r"\.(?P<method>Get|Post|Put|Delete|Patch)Async\s*\(\s*\"(?P<url>https?://[^\"\s]+)\"",
)
HTTP_VAR_RE = re.compile(r"\.(Get|Post|Put|Delete|Patch)Async\s*\(\s*\$?\w+")
SQS_LITERAL_RE = re.compile(
    r"(?:QueueUrl|QueueName)\s*=\s*\"([^\"]+)\"|SendMessage(?:Async)?\([^,]*?\"([^\"]+)\"",
)
S3_LITERAL_RE = re.compile(r"(?:BucketName|Bucket)\s*=\s*\"([^\"]+)\"")
DDB_LITERAL_RE = re.compile(r"TableName\s*=\s*\"([^\"]+)\"")
ENV_RE = re.compile(r"Environment\.GetEnvironmentVariable\s*\(\s*\"([^\"]+)\"\s*\)")
PLUGIN_REG_RE = re.compile(r"\[CrmPluginRegistration\([^\]]*\)\]", re.DOTALL)
LAMBDA_ATTR_RE = re.compile(r"\[LambdaFunction(?:\([^\)]*\))?\]")


def classify_class(name: str, attrs: str, bases: str) -> str:
    bases_norm = bases or ""
    if "CodeActivity" in bases_norm:
        return "csharp.workflow_activity"
    if LAMBDA_ATTR_RE.search(attrs) or "FunctionHandler" in attrs:
        return "csharp.lambda_handler"
    if PLUGIN_REG_RE.search(attrs):
        return "csharp.custom_api" if "CustomApi" in attrs or "CustomAction" in attrs else "csharp.plugin"
    if "IPlugin" in bases_norm:
        return "csharp.plugin"
    return "csharp.service"


def scan_file(path: Path, repo_label: str) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    ns_match = NAMESPACE_RE.search(text)
    ns = ns_match.group(1) if ns_match else ""
    out: list[dict] = []
    for m in CLASS_RE.finditer(text):
        name = m.group("name")
        attrs = m.group("attrs") or ""
        bases = m.group("bases") or ""
        ctype = classify_class(name, attrs, bases)
        # heurística: pular se for service trivial sem chamada externa
        body = text[m.end():]
        # corta no fim provável da classe (simplificação)
        next_class = CLASS_RE.search(body)
        scope = body[: next_class.start()] if next_class else body

        external = _scan_externals(scope, str(path))
        if ctype == "csharp.service" and not external:
            continue  # não interessa pra arquitetura

        fqn = f"{ns}.{name}" if ns else name
        line = text[: m.start()].count("\n") + 1
        rel = f"{repo_label}/{path.relative_to(path.anchor)}"
        out.append({
            "id": f"csharp.class.{fqn}",
            "type": ctype,
            "label": name,
            "source": "csharp",
            "evidence": f"{rel}:{line}",
            "props": {
                "fqn": fqn,
                "namespace": ns,
                "bases": [b.strip() for b in bases.split(",") if b.strip()],
                "external_calls": external,
                "has_plugin_attr": bool(PLUGIN_REG_RE.search(attrs)),
            },
        })
    return out


def _scan_externals(scope: str, file_path: str) -> list[dict]:
    calls: list[dict] = []
    for m in HTTP_RE.finditer(scope):
        calls.append({
            "kind": "http",
            "method": m.group("method").upper(),
            "url_literal": m.group("url"),
            "url_dynamic": False,
            "evidence": f"{file_path}:literal",
        })
    if HTTP_VAR_RE.search(scope) and not calls:
        calls.append({
            "kind": "http",
            "url_dynamic": True,
            "url_literal": None,
            "evidence": f"{file_path}:dynamic_url",
        })
    for m in SQS_LITERAL_RE.finditer(scope):
        target = m.group(1) or m.group(2)
        calls.append({
            "kind": "sqs",
            "target": target,
            "operation": "SendMessage",
            "evidence": f"{file_path}:sqs",
        })
    for m in S3_LITERAL_RE.finditer(scope):
        calls.append({
            "kind": "s3",
            "target": m.group(1),
            "evidence": f"{file_path}:s3",
        })
    for m in DDB_LITERAL_RE.finditer(scope):
        calls.append({
            "kind": "dynamodb",
            "target": m.group(1),
            "evidence": f"{file_path}:ddb",
        })
    envs = ENV_RE.findall(scope)
    if envs:
        calls.append({"kind": "env_vars", "vars": envs, "evidence": f"{file_path}:env"})
    return calls


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--path", required=True)
    p.add_argument("--repo-label", default=None)
    p.add_argument("--out", required=True)
    p.add_argument("--mode", default="regex", choices=("regex", "roslyn"))
    args = p.parse_args()

    root = Path(args.path).resolve()
    label = args.repo_label or root.name

    if args.mode == "roslyn":
        print("WARN: modo roslyn não implementado neste script; usar tools/CSharpExtractor",
              file=sys.stderr)

    nodes: list[dict] = []
    for cs in root.rglob("*.cs"):
        if "/bin/" in str(cs) or "/obj/" in str(cs):
            continue
        nodes.extend(scan_file(cs, label))

    out = {
        "source": "csharp",
        "mode": args.mode,
        "generated_at": dt.datetime.utcnow().isoformat() + "Z",
        "nodes": nodes,
        "internal_edges": [],
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(f"C#: {len(nodes)} nodes → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

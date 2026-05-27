"""
render.py — gera arquitetura.drawio a partir de nós + edges.

Uso:
    python scripts/render.py \
        --nodes outputs/d365_nodes.json outputs/aws_nodes.json outputs/csharp_nodes.json \
        --edges outputs/edges.json \
        [--overrides config/overrides.yaml] \
        [--template templates/drawio.xml.j2] \
        --out outputs/arquitetura.drawio
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

try:
    from jinja2 import Environment, FileSystemLoader, select_autoescape
except ImportError:
    print("Falta jinja2: pip install jinja2", file=sys.stderr)
    sys.exit(2)

STYLES = {
    "d365.entity": "rounded=1;whiteSpace=wrap;html=1;fillColor=#dae8fc;strokeColor=#6c8ebf;",
    "d365.plugin_step": "rounded=1;whiteSpace=wrap;html=1;fillColor=#cce4f7;strokeColor=#6c8ebf;",
    "d365.custom_api": "rounded=1;whiteSpace=wrap;html=1;fillColor=#b8d6f0;strokeColor=#6c8ebf;",
    "d365.workflow": "rounded=1;whiteSpace=wrap;html=1;fillColor=#e8f1fa;strokeColor=#6c8ebf;",
    "aws.lambda": "rounded=1;whiteSpace=wrap;html=1;fillColor=#ffe6cc;strokeColor=#d79b00;",
    "aws.apigw": "rounded=1;whiteSpace=wrap;html=1;fillColor=#fff2cc;strokeColor=#d6b656;",
    "aws.apigw_domain": "rounded=1;whiteSpace=wrap;html=1;fillColor=#fff8d6;strokeColor=#d6b656;",
    "aws.sqs": "rounded=1;whiteSpace=wrap;html=1;fillColor=#f8cecc;strokeColor=#b85450;",
    "aws.sns": "rounded=1;whiteSpace=wrap;html=1;fillColor=#f4b4b1;strokeColor=#b85450;",
    "aws.s3": "rounded=1;whiteSpace=wrap;html=1;fillColor=#e1d5e7;strokeColor=#9673a6;",
    "aws.rds": "rounded=1;whiteSpace=wrap;html=1;fillColor=#d5d5e0;strokeColor=#9673a6;",
    "aws.dynamodb": "rounded=1;whiteSpace=wrap;html=1;fillColor=#dadae8;strokeColor=#9673a6;",
    "aws.eventbridge": "rounded=1;whiteSpace=wrap;html=1;fillColor=#ffd9a6;strokeColor=#d79b00;",
    "aws.stepfunctions": "rounded=1;whiteSpace=wrap;html=1;fillColor=#ffcc99;strokeColor=#d79b00;",
    "aws.secrets": "rounded=1;whiteSpace=wrap;html=1;fillColor=#f0e0e0;strokeColor=#b85450;",
    "csharp.plugin": "rounded=1;whiteSpace=wrap;html=1;fillColor=#d5e8d4;strokeColor=#82b366;",
    "csharp.custom_api": "rounded=1;whiteSpace=wrap;html=1;fillColor=#bfe0bf;strokeColor=#82b366;",
    "csharp.workflow_activity": "rounded=1;whiteSpace=wrap;html=1;fillColor=#e1f0d6;strokeColor=#82b366;",
    "csharp.lambda_handler": "rounded=1;whiteSpace=wrap;html=1;fillColor=#e6e6cc;strokeColor=#82b366;",
    "csharp.service": "rounded=1;whiteSpace=wrap;html=1;fillColor=#f0f8e8;strokeColor=#82b366;",
}
DEFAULT_STYLE = "rounded=1;whiteSpace=wrap;html=1;fillColor=#ffffff;strokeColor=#888888;"
HIDDEN_DEFAULT = ("aws.iam_role", "aws.cloudwatch")


def load_overrides(path: str | None) -> dict:
    if not path:
        return {"extra_nodes": [], "extra_edges": [], "hide_nodes": list(HIDDEN_DEFAULT)}
    try:
        import yaml  # type: ignore
    except ImportError:
        print("WARN: pyyaml ausente; ignorando overrides", file=sys.stderr)
        return {"extra_nodes": [], "extra_edges": [], "hide_nodes": list(HIDDEN_DEFAULT)}
    p = Path(path)
    if not p.exists():
        return {"extra_nodes": [], "extra_edges": [], "hide_nodes": list(HIDDEN_DEFAULT)}
    data = yaml.safe_load(p.read_text()) or {}
    data.setdefault("extra_nodes", [])
    data.setdefault("extra_edges", [])
    data.setdefault("hide_nodes", list(HIDDEN_DEFAULT))
    return data


def style_for(ntype: str) -> str:
    if ntype in STYLES:
        return STYLES[ntype]
    # prefixo
    for k, v in STYLES.items():
        if ntype.startswith(k.split(".")[0]):
            return v
    return DEFAULT_STYLE


def matches_hide(nid: str, patterns: list[str]) -> bool:
    for p in patterns:
        if p.endswith(".*"):
            if nid.startswith(p[:-2]):
                return True
        elif nid == p:
            return True
    return False


def graphviz_layout(nodes: list[dict], edges: list[dict]) -> dict[str, tuple[float, float]]:
    """Calcula layout via `dot`. Sem networkx pra reduzir deps no caminho rápido."""
    dot_lines = ["digraph G {", "  rankdir=LR;", "  node [shape=box];"]
    safe = lambda s: s.replace('"', '\\"')
    for n in nodes:
        dot_lines.append(f'  "{safe(n["id"])}" [label="{safe(n["label"])}"];')
    for e in edges:
        dot_lines.append(f'  "{safe(e["from"])}" -> "{safe(e["to"])}";')
    dot_lines.append("}")
    dot_src = "\n".join(dot_lines)

    try:
        r = subprocess.run(
            ["dot", "-Tplain"],
            input=dot_src,
            capture_output=True,
            text=True,
            check=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        print(f"WARN: Graphviz indisponível ({exc}); usando grid fallback", file=sys.stderr)
        return _grid_fallback(nodes)

    pos: dict[str, tuple[float, float]] = {}
    for line in r.stdout.splitlines():
        parts = line.split()
        if not parts or parts[0] != "node":
            continue
        nid = parts[1].strip('"')
        x = float(parts[2]) * 120
        y = float(parts[3]) * 120
        pos[nid] = (x, -y)  # drawio: y cresce pra baixo
    # normalizar (mínimo = 40)
    if pos:
        min_x = min(x for x, _ in pos.values())
        min_y = min(y for _, y in pos.values())
        pos = {k: (x - min_x + 40, y - min_y + 80) for k, (x, y) in pos.items()}
    return pos


def _grid_fallback(nodes: list[dict]) -> dict[str, tuple[float, float]]:
    pos = {}
    cols = 5
    for i, n in enumerate(nodes):
        pos[n["id"]] = (40 + (i % cols) * 200, 80 + (i // cols) * 120)
    return pos


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--nodes", nargs="+", required=True)
    p.add_argument("--edges", required=True)
    p.add_argument("--overrides", default="config/overrides.yaml")
    p.add_argument("--template", default="templates/drawio.xml.j2")
    p.add_argument("--out", required=True)
    args = p.parse_args()

    all_nodes: list[dict] = []
    all_internal: list[dict] = []
    for f in args.nodes:
        data = json.loads(Path(f).read_text())
        all_nodes.extend(data.get("nodes", []))
        all_internal.extend(data.get("internal_edges", []))

    edges_payload = json.loads(Path(args.edges).read_text())
    cross_edges = edges_payload.get("edges", [])

    overrides = load_overrides(args.overrides)
    all_nodes.extend(overrides.get("extra_nodes", []))
    cross_edges.extend(overrides.get("extra_edges", []))

    hide = overrides.get("hide_nodes", [])
    visible_nodes = [n for n in all_nodes if not matches_hide(n["id"], hide)]
    visible_ids = {n["id"] for n in visible_nodes}
    visible_edges = [
        e for e in (all_internal + cross_edges)
        if e["from"] in visible_ids and e["to"] in visible_ids
    ]

    pos = graphviz_layout(visible_nodes, visible_edges)

    # IDs seguros pra XML drawio (alfanum + _)
    def safe_id(nid: str) -> str:
        return "n_" + "".join(c if c.isalnum() else "_" for c in nid)

    nodes_view = []
    for n in visible_nodes:
        x, y = pos.get(n["id"], (40, 40))
        nodes_view.append({
            "raw_id": n["id"],
            "id": safe_id(n["id"]),
            "label": n["label"],
            "type": n["type"],
            "style": style_for(n["type"]),
            "x": int(x),
            "y": int(y),
            "tooltip": n.get("evidence", ""),
        })
    edges_view = []
    for i, e in enumerate(visible_edges):
        conf = e.get("confidence", 1.0)
        dashed = "dashed=1;" if conf < 0.85 else ""
        edges_view.append({
            "id": f"e_{i}",
            "src": safe_id(e["from"]),
            "tgt": safe_id(e["to"]),
            "label": f"{e['kind']} ({conf:.2f})" if conf < 1.0 else e["kind"],
            "style": f"endArrow=classic;html=1;{dashed}",
            "tooltip": "; ".join(e.get("evidence", []) or []),
        })

    tpl_path = Path(args.template)
    if tpl_path.exists():
        env = Environment(
            loader=FileSystemLoader(str(tpl_path.parent)),
            autoescape=select_autoescape(["xml"]),
        )
        tpl = env.get_template(tpl_path.name)
    else:
        from jinja2 import Template
        tpl = Template(INLINE_TEMPLATE, autoescape=True)

    xml = tpl.render(nodes=nodes_view, edges=edges_view)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(xml, encoding="utf-8")
    print(f"Render: {len(nodes_view)} nós, {len(edges_view)} edges → {args.out}")
    return 0


INLINE_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<mxfile host="ArquiteturaDrawio">
  <diagram name="Arquitetura">
    <mxGraphModel dx="1422" dy="800" grid="1" gridSize="10" guides="1"
                  tooltips="1" connect="1" arrows="1" fold="1" page="1"
                  pageScale="1" pageWidth="2200" pageHeight="1600" math="0" shadow="0">
      <root>
        <mxCell id="0"/>
        <mxCell id="1" parent="0"/>
        {% for n in nodes %}
        <mxCell id="{{ n.id }}" value="{{ n.label }}" style="{{ n.style }}"
                vertex="1" parent="1">
          <mxGeometry x="{{ n.x }}" y="{{ n.y }}" width="160" height="60" as="geometry"/>
        </mxCell>
        {% endfor %}
        {% for e in edges %}
        <mxCell id="{{ e.id }}" value="{{ e.label }}" style="{{ e.style }}"
                edge="1" source="{{ e.src }}" target="{{ e.tgt }}" parent="1">
          <mxGeometry relative="1" as="geometry"/>
        </mxCell>
        {% endfor %}
      </root>
    </mxGraphModel>
  </diagram>
</mxfile>
"""


if __name__ == "__main__":
    sys.exit(main())

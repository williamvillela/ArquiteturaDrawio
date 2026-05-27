"""
extract_d365.py — parseia customizations.xml de solutions D365.

Uso:
    python scripts/extract_d365.py --repo-path <dir> --solutions-path <subdir> --out <json>
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import zipfile
from pathlib import Path

try:
    from lxml import etree
except ImportError:
    print("Falta lxml: pip install lxml", file=sys.stderr)
    sys.exit(2)


def find_customizations(root: Path) -> list[Path]:
    out: list[Path] = []
    for zf in root.rglob("*.zip"):
        try:
            with zipfile.ZipFile(zf) as z:
                if "customizations.xml" in z.namelist():
                    target = zf.parent / f"_unpacked_{zf.stem}"
                    target.mkdir(exist_ok=True)
                    z.extractall(target)
                    out.append(target / "customizations.xml")
        except zipfile.BadZipFile:
            continue
    for cx in root.rglob("customizations.xml"):
        if cx not in out:
            out.append(cx)
    return out


def parse_one(xml_path: Path, repo_label: str) -> tuple[list[dict], list[dict]]:
    nodes: list[dict] = []
    edges: list[dict] = []
    try:
        tree = etree.parse(str(xml_path), etree.XMLParser(recover=True))
    except etree.XMLSyntaxError as exc:
        print(f"WARN parse fail {xml_path}: {exc}", file=sys.stderr)
        return nodes, edges
    root = tree.getroot()
    rel = f"{repo_label}/{xml_path.relative_to(xml_path.anchor)}"

    # entities
    for ent in root.findall(".//Entity"):
        name_el = ent.find("Name")
        if name_el is None or not name_el.text:
            continue
        name = name_el.text.strip()
        line = ent.sourceline or 0
        nodes.append({
            "id": f"d365.entity.{name}",
            "type": "d365.entity",
            "label": name,
            "source": "d365",
            "evidence": f"{rel}:{line}",
            "props": {"name": name},
        })

    # plugin steps
    for step in root.findall(".//SdkMessageProcessingStep"):
        plugin_type = (step.findtext("PluginTypeName") or "").strip()
        message = (step.findtext("SdkMessageName") or "").strip()
        entity = (step.findtext("PrimaryEntityName") or "").strip()
        stage_num = (step.findtext("Stage") or "").strip()
        mode = (step.findtext("Mode") or "").strip()
        rank = (step.findtext("Rank") or "1").strip()
        stage = {"10": "PreValidation", "20": "PreOperation", "40": "PostOperation"}.get(
            stage_num, stage_num
        )
        if not plugin_type:
            continue
        sid = f"d365.plugin_step.{plugin_type}.{message}.{entity or 'any'}"
        line = step.sourceline or 0
        nodes.append({
            "id": sid,
            "type": "d365.plugin_step",
            "label": f"{plugin_type.rsplit('.', 1)[-1]} ({message} {entity or 'any'} {stage})",
            "source": "d365",
            "evidence": f"{rel}:{line}",
            "props": {
                "class": plugin_type,
                "message": message,
                "entity": entity,
                "stage": stage,
                "mode": mode,
                "rank": rank,
            },
        })
        if entity:
            edges.append({
                "from": sid,
                "to": f"d365.entity.{entity}",
                "kind": "operates_on",
                "confidence": 1.0,
                "evidence": [f"PrimaryEntityName={entity}"],
            })

    # custom apis
    for api in root.findall(".//CustomApi"):
        unique = (api.findtext("UniqueName") or "").strip()
        bound = (api.findtext("BoundEntityLogicalName") or "").strip()
        ptype = (api.findtext("PluginTypeName") or "").strip()
        if not unique:
            continue
        nid = f"d365.custom_api.{unique}"
        nodes.append({
            "id": nid,
            "type": "d365.custom_api",
            "label": unique,
            "source": "d365",
            "evidence": f"{rel}:{api.sourceline or 0}",
            "props": {"uniqueName": unique, "boundEntity": bound, "class": ptype},
        })

    # workflows
    for wf in root.findall(".//Workflow"):
        name = (wf.findtext("Name") or "").strip()
        entity = (wf.findtext("PrimaryEntity") or "").strip()
        wtype = (wf.findtext("Type") or "").strip()
        if not name:
            continue
        nodes.append({
            "id": f"d365.workflow.{name}",
            "type": "d365.workflow",
            "label": name,
            "source": "d365",
            "evidence": f"{rel}:{wf.sourceline or 0}",
            "props": {"name": name, "entity": entity, "wftype": wtype},
        })

    return nodes, edges


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--repo-path", required=True)
    p.add_argument("--solutions-path", default=".")
    p.add_argument("--repo-label", default=None)
    p.add_argument("--out", required=True)
    args = p.parse_args()

    base = Path(args.repo_path).resolve()
    label = args.repo_label or base.name
    search = (base / args.solutions_path).resolve() if args.solutions_path else base

    xmls = find_customizations(search)
    if not xmls:
        print(f"WARN: nenhum customizations.xml em {search}", file=sys.stderr)

    all_nodes, all_edges = [], []
    for x in xmls:
        n, e = parse_one(x, label)
        all_nodes.extend(n)
        all_edges.extend(e)

    out = {
        "source": "d365",
        "generated_at": dt.datetime.utcnow().isoformat() + "Z",
        "nodes": all_nodes,
        "internal_edges": all_edges,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(f"D365: {len(all_nodes)} nodes, {len(all_edges)} edges → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

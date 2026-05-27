"""
discover.py — lista e classifica repos GitHub em d365 / aws / csharp.

Uso:
    python scripts/discover.py --org <org> --out outputs/repos.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path


D365_HINTS = ("dynamics-365", "dataverse", "powerplatform")
AWS_HINTS = ("terraform", "aws", "iac", "cloudformation", "cdk", "sam")
CSHARP_HINTS = ("csharp", "dotnet", "plugins", "netcore")


def gh(*args: str) -> str:
    r = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"gh failed: {' '.join(args)}\n{r.stderr}")
    return r.stdout


def list_repos(org: str, include_archived: bool) -> list[dict]:
    out = gh(
        "repo", "list", org,
        "--limit", "1000",
        "--json", "name,url,description,isArchived,defaultBranchRef,repositoryTopics",
    )
    repos = json.loads(out)
    if not include_archived:
        repos = [r for r in repos if not r.get("isArchived")]
    return repos


def list_contents(org: str, repo: str) -> list[str]:
    try:
        out = gh("api", f"repos/{org}/{repo}/contents/", "--jq", ".[].name")
        return out.splitlines()
    except RuntimeError:
        return []


def classify(org: str, repo: dict) -> list[str]:
    name = repo["name"]
    topics = {t["name"] for t in (repo.get("repositoryTopics") or [])}
    contents = set(list_contents(org, name))
    tags: list[str] = []

    if topics & set(D365_HINTS) or any(
        c in contents for c in ("Solutions", "solutions", "customizations.xml")
    ):
        tags.append("d365")
    if topics & set(AWS_HINTS) or any(
        c in contents for c in ("terraform", "infra", "template.yaml", "cdk.json")
    ) or any(c.endswith(".tf") for c in contents):
        tags.append("aws")
    if topics & set(CSHARP_HINTS) or any(
        c.endswith((".csproj", ".sln")) for c in contents
    ) or "src" in contents:
        tags.append("csharp")
    return tags


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--org", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--include-archived", action="store_true")
    args = p.parse_args()

    repos = list_repos(args.org, args.include_archived)
    out = {
        "org": args.org,
        "generated_at": dt.datetime.utcnow().isoformat() + "Z",
        "d365": [],
        "aws": [],
        "csharp": [],
        "unknown": [],
    }
    for r in repos:
        tags = classify(args.org, r)
        entry = {
            "name": r["name"],
            "url": r["url"],
            "default_branch": (r.get("defaultBranchRef") or {}).get("name", "main"),
        }
        if not tags:
            out["unknown"].append(entry)
        for t in tags:
            out[t].append(entry)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(
        f"Discovered: d365={len(out['d365'])} aws={len(out['aws'])} "
        f"csharp={len(out['csharp'])} unknown={len(out['unknown'])}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

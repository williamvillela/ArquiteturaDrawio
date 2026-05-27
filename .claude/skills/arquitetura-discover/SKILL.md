---
name: arquitetura-discover
description: Descobre repositórios D365, AWS IaC e C# em uma organização GitHub, classifica por tipo e emite repos.json. Use quando o usuário pedir "descobrir repos", "listar repos de arquitetura", "/arquitetura-discover", ou for chamada pela skill orquestradora.
---

# arquitetura-discover

Lista e classifica repos GitHub em 3 buckets: `d365`, `aws`, `csharp`.

## Entrada

- `org=<nome>` — organização GitHub (obrigatório)
- `include_archived=false` (default)
- `topic_filter=arquitetura` (default; vazio = sem filtro)

## Heurística de classificação

Roda em ordem; primeira match vence (um repo pode aparecer em mais de uma categoria se contiver C# + IaC, etc.).

| Tipo | Sinais |
|---|---|
| **d365** | Arquivos `*.zip` contendo `customizations.xml` na raiz; pasta `Solutions/`; presença de `solution.xml`; topic GitHub `dynamics-365` ou `dataverse` |
| **aws** | Arquivos `*.tf`, `terraform/`, `*.yaml` com `AWSTemplateFormatVersion`, `cdk.json`, `template.yaml` (SAM); topic `terraform`, `aws`, `iac` |
| **csharp** | `*.csproj`, `*.sln`, pasta `src/` com `.cs`; topic `csharp`, `dotnet`, `plugins` |

## Passos

1. Listar repos: `gh repo list <org> --limit 1000 --json name,url,topics,defaultBranchRef,isArchived`
2. Para cada repo, fazer **sniff leve** (sem clonar tudo):
   - `gh api repos/<org>/<repo>/contents/` (raiz)
   - Procurar padrões da tabela acima
3. Para casos ambíguos, marcar `unknown: true` e listar pro usuário decidir
4. Emitir `outputs/repos.json`:

```json
{
  "org": "minhaempresa",
  "generated_at": "2026-05-27T...",
  "d365": [
    {"name": "Sales-Solutions", "url": "...", "default_branch": "main",
     "paths": {"solutions": "src/Solutions"}}
  ],
  "aws": [
    {"name": "infra-orders", "url": "...", "default_branch": "main",
     "paths": {"terraform": "infra/terraform"}}
  ],
  "csharp": [
    {"name": "Contoso.Plugins", "url": "...", "default_branch": "main",
     "paths": {"src": "src"}}
  ],
  "unknown": []
}
```

## Saída

`outputs/repos.json`

## Implementação

Script de apoio: `scripts/discover.py`. A skill chama via Bash/PowerShell.

```bash
python scripts/discover.py --org <org> --out outputs/repos.json
```

## Erros

- `gh` não autenticado → mensagem clara + `gh auth login`
- Rate limit → retry exponencial até 3x
- Org inexistente → falhar imediato

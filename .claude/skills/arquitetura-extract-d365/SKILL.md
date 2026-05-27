---
name: arquitetura-extract-d365
description: Extrai metadados de solutions Dynamics 365 (entities, plugin steps, custom APIs, workflows) a partir de .zip ou pasta unpacked. Emite d365_nodes.json no modelo intermediário. Use quando o usuário pedir "extrair D365", "parse solution Dynamics", "/arquitetura-extract-d365".
---

# arquitetura-extract-d365

Lê solutions D365 e emite nós no modelo intermediário.

## Entrada

- `repo=<nome>` — repo a processar (ou `path=<local>` se já clonado)
- `path=<subpasta>` — onde estão as solutions (default: raiz do repo)
- `output=outputs/d365_nodes.json` (default)

## O que extrai

| Tipo de nó | Fonte XML | Campos chave |
|---|---|---|
| `d365.entity` | `<Entities><Entity>` | `name`, `displayName`, `attributes[]` |
| `d365.plugin_step` | `<SdkMessageProcessingSteps>` | `class` (FQN), `message`, `entity`, `stage`, `mode` |
| `d365.custom_api` | `<CustomApis>` | `uniqueName`, `boundEntity`, `pluginType` |
| `d365.workflow` | `<Workflows>` | `name`, `entity`, `type` |
| `d365.webresource` | `<WebResources>` | `name`, `type`, `displayName` |
| `d365.relationship` | `<EntityRelationships>` | `from`, `to`, `type` |

## Passos

1. Se `repo`, clonar: `gh repo clone <org>/<repo> tmp/<repo>` (shallow).
2. Localizar solutions:
   - Procurar `*.zip` em `<path>/`
   - Ou pasta `<path>/Solutions/<SolutionName>/` (unpacked via Spkl/SolutionPackager)
3. Para cada solution:
   - Descompactar `.zip` em `tmp/unpacked/<solution_name>/`
   - Parsear `customizations.xml` com `lxml`
   - Extrair seções acima
4. Emitir JSON unificado:

```json
{
  "source": "d365",
  "generated_at": "...",
  "nodes": [
    {
      "id": "d365.plugin_step.Contoso.Plugins.OrderCreatedHandler",
      "type": "d365.plugin_step",
      "label": "OrderCreatedHandler (Create salesorder Post)",
      "source": "d365",
      "evidence": "Sales-Solutions/Solutions/Sales/customizations.xml:1247",
      "props": {
        "class": "Contoso.Plugins.OrderCreatedHandler",
        "message": "Create",
        "entity": "salesorder",
        "stage": "PostOperation",
        "mode": "Asynchronous",
        "rank": 1
      }
    }
  ],
  "internal_edges": [
    {"from": "d365.plugin_step.X", "to": "d365.entity.salesorder",
     "kind": "operates_on", "confidence": 1.0,
     "evidence": ["PrimaryEntityName=salesorder"]}
  ]
}
```

## Implementação

Script: `scripts/extract_d365.py`.

```bash
python scripts/extract_d365.py --repo-path tmp/Sales-Solutions \
    --solutions-path src/Solutions \
    --out outputs/d365_nodes.json
```

## Notas

- IDs prefixados `d365.<tipo>.<chave>` evitam colisão com outras fontes.
- `props.class` é a **ponte** para o extrator C# (matching por FQN).
- Web resources são marcadas mas não detalhadas (apenas metadata).
- Se a solution for managed-only sem source XML disponível, falhar com mensagem clara.

## Erros

- `customizations.xml` não encontrado → repo provavelmente não é D365; relatar
- XML malformado → tentar `lxml` com `recover=True`; se falhar, registrar no log e pular

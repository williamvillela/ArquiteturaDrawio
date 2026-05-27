---
name: arquitetura-extract-csharp
description: Extrai plugins D365, custom APIs, services e integrações externas de repos C#. Usa Roslyn (AST) ou fallback regex. Detecta HttpClient calls, AWS SDK calls, atributos de plugin. Emite csharp_nodes.json. Use quando o usuário pedir "extrair C#", "analisar plugins C#", "/arquitetura-extract-csharp".
---

# arquitetura-extract-csharp

Analisa código C# pra identificar plugins D365, custom APIs, services AWS, e integrações externas.

## Entrada

- `repo=<nome>` ou `path=<local>`
- `path=<subpasta>` (default: raiz)
- `mode=roslyn | regex` (default: regex; roslyn se .NET SDK disponível)
- `output=outputs/csharp_nodes.json`

## O que extrai

| Tipo de nó | Detecção |
|---|---|
| `csharp.plugin` | Classe implementa `IPlugin` ou `Plugin`/`PluginBase` |
| `csharp.custom_api` | Atributo `[CrmPluginRegistration(...)]` com tipo `CustomAction` ou `CustomApi` |
| `csharp.workflow_activity` | Herda de `CodeActivity` |
| `csharp.service` | Classe normal com chamadas HTTP/AWS SDK relevantes |
| `csharp.lambda_handler` | Classe com método `FunctionHandler` ou atributo `[LambdaFunction]` |

Cada nó captura `external_calls[]` quando detecta:

- `HttpClient.GetAsync/PostAsync/PutAsync/DeleteAsync` com URL literal
- `IOrganizationService.Execute` (D365 SDK)
- `AmazonSQSClient`, `AmazonS3Client`, `AmazonDynamoDBClient`, etc.
- Leitura de env var (`Environment.GetEnvironmentVariable`)

## Passos (modo Roslyn)

1. Clonar repo (shallow) ou usar `path` local.
2. Restore: `dotnet restore` (silencioso).
3. Para cada `.csproj`:
   - Carregar `Microsoft.CodeAnalysis.CSharp`
   - Parsear todos `.cs` em syntax trees
   - Construir semantic model (compilation)
4. Para cada classe:
   - Verificar base list / interfaces implementadas
   - Ler atributos
   - Achar `InvocationExpressionSyntax` relevantes
5. Emitir nó.

## Passos (modo regex — fallback)

Mais rápido, sem `dotnet`. Captura ~60–70% dos casos.

```python
import re
PLUGIN_RE = re.compile(r"class\s+(\w+)\s*:\s*[^\{]*\bIPlugin\b")
HTTP_RE = re.compile(r'HttpClient.*\.(Get|Post|Put|Delete)Async\s*\(\s*["\']([^"\']+)["\']')
SQS_RE = re.compile(r'(AmazonSQSClient|SendMessage(?:Async)?).*?["\']([^"\']+)["\']')
```

## Saída

```json
{
  "source": "csharp",
  "generated_at": "...",
  "nodes": [
    {
      "id": "csharp.class.Contoso.Plugins.OrderCreatedHandler",
      "type": "csharp.plugin",
      "label": "OrderCreatedHandler",
      "source": "csharp",
      "evidence": "Contoso.Plugins/src/Plugins/OrderCreatedHandler.cs:15",
      "props": {
        "fqn": "Contoso.Plugins.OrderCreatedHandler",
        "implements": ["IPlugin"],
        "assembly": "Contoso.Plugins.dll",
        "external_calls": [
          {
            "kind": "http",
            "method": "POST",
            "url_literal": "https://api.orders.prod/sync",
            "url_dynamic": false,
            "evidence": "OrderCreatedHandler.cs:42"
          },
          {
            "kind": "sqs",
            "target": "orders-queue",
            "operation": "SendMessage",
            "evidence": "OrderCreatedHandler.cs:58"
          }
        ]
      }
    }
  ]
}
```

## Implementação

Script: `scripts/extract_csharp.py` (regex mode).
Projeto .NET opcional: `tools/CSharpExtractor/` (Roslyn mode).

```bash
python scripts/extract_csharp.py --path tmp/Contoso.Plugins \
    --mode regex \
    --out outputs/csharp_nodes.json
```

## Notas

- `props.fqn` é a **ponte** principal pro matching com `d365.props.class`.
- `external_calls[].url_literal` é **ponte** pra AWS API Gateway / endpoints.
- `external_calls[].target` (queue/bucket name) é **ponte** pra recursos AWS.
- Quando URL/queue vem de variável (não literal), marcar `url_dynamic: true` → LLM cuida.

## Erros

- `dotnet restore` falha → cair pra modo regex
- Repo sem `.cs` → relatar como "não é C#"; provavelmente classificação errada do discover

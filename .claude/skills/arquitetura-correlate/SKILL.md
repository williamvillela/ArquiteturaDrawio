---
name: arquitetura-correlate
description: Cruza nós de D365 + AWS + C# pra inferir edges entre sistemas. Aplica regras determinísticas primeiro; usa LLM apenas pro resíduo ambíguo. Cada edge carrega confidence + evidência. Use quando o usuário pedir "correlacionar", "ligar fontes", "/arquitetura-correlate".
---

# arquitetura-correlate

Coração híbrido do pipeline. Combina regras + LLM pra produzir edges cross-source.

## Entrada

- Lê automaticamente:
  - `outputs/d365_nodes.json`
  - `outputs/aws_nodes.json`
  - `outputs/csharp_nodes.json`
- `confidence_threshold=0.6` (default)
- `output=outputs/edges.json`
- `review_output=outputs/review_queue.json`

## Fase 1 — Regras determinísticas

Roda primeiro. Confidence sempre `1.0`.

| Regra | Edge gerado |
|---|---|
| `csharp.node.props.fqn == d365.node.props.class` | `d365.step --executes--> csharp.class` |
| `aws.lambda.props.handler` começa com `csharp.fqn` | `aws.lambda --deploys--> csharp.class` |
| `csharp.external_calls.url_literal` igual a `aws.apigw.invoke_url` ou contém `aws.apigw.domain_name` | `csharp.class --calls--> aws.apigw` |
| `csharp.external_calls.target` igual a `aws.sqs.props.name` | `csharp.class --publishes--> aws.sqs` |
| `aws.lambda.props.env.D365_*_URL` aponta pra tenant D365 conhecido | `aws.lambda --calls--> d365.tenant` |

Edges desta fase **não passam pelo LLM**.

## Fase 2 — LLM (resíduo)

Para o que sobrou: URLs dinâmicas, env vars, naming inconsistente.

### Input do prompt

JSON resumido (não código bruto). Para cada nó:

```json
{
  "id": "...",
  "type": "...",
  "label": "...",
  "props_resumo": {
    "fqn": "...",           // só csharp
    "external_calls": [...],// só csharp, sem código
    "env": {...},           // só aws
    "function_name": "...", // só aws
    "class": "..."          // só d365
  }
}
```

### Prompt (system + user)

```
SYSTEM:
Tu é um analisador de arquitetura. Recebe 3 listas de nós (D365, AWS, C#)
e infere edges CROSS-source que ainda não foram detectados por regras.

REGRAS DURAS — NÃO QUEBRAR:
1. Só usar IDs que existem nas listas. NUNCA inventar nós.
2. Cada edge precisa de evidência textual (qual prop justifica).
3. Confidence 0–1. Se < 0.6, marca "needs_review": true.
4. Tipos de edge permitidos: calls | publishes | consumes | reads | writes | deploys | triggers.
5. Não duplicar edges já em "existing_edges" (lista enviada).

FOCO PRINCIPAL:
- csharp.external_calls.url_literal (parcial) ↔ aws.apigw.domain_name / aws.lambda.function_url
- csharp.external_calls.target ↔ aws.sqs.name / aws.s3.bucket
- aws.lambda.env.* (URL D365) ↔ d365.tenant
- d365.webresource refs a APIs externas ↔ aws

FORMATO SAÍDA (JSON estrito):
{"edges":[{"from":"...","to":"...","kind":"...","confidence":0.x,
           "evidence":["..."],"needs_review":bool}]}

USER:
nodes: <lista resumida>
existing_edges: <lista regras>
```

### Resposta esperada

JSON único. Parse com `json.loads`. Se falhar, retry 1x com mensagem "JSON inválido, retry".

## Fase 3 — Validação

Código pós-LLM:

```python
all_ids = {n["id"] for n in all_nodes}
final, review = [], []
for e in llm_edges + rule_edges:
    if e["from"] not in all_ids or e["to"] not in all_ids:
        continue  # rejeita: ID inexistente
    if e["kind"] not in ALLOWED_KINDS:
        continue
    if e["confidence"] < threshold:
        review.append(e)
    else:
        final.append(e)
```

## Saídas

**`outputs/edges.json`**:

```json
{
  "generated_at": "...",
  "stats": {"deterministic": 42, "llm_high_conf": 18, "rejected": 3},
  "edges": [...]
}
```

**`outputs/review_queue.json`**:

```json
{
  "edges": [
    {
      "from": "csharp.class.OrderSync",
      "to": "aws.apigw.OrdersAPI",
      "kind": "calls",
      "confidence": 0.45,
      "evidence": ["URL construída de env var ORDERS_API_URL"],
      "needs_review": true,
      "suggested_action": "Verificar appsettings.Production.json"
    }
  ]
}
```

## Implementação

Script: `scripts/correlate.py`. A skill chama:

```bash
python scripts/correlate.py \
    --d365 outputs/d365_nodes.json \
    --aws outputs/aws_nodes.json \
    --csharp outputs/csharp_nodes.json \
    --threshold 0.6 \
    --out outputs/edges.json \
    --review outputs/review_queue.json
```

Para a fase LLM, o script formata o prompt e a skill faz a chamada ao modelo
(pode ser via SDK Anthropic, Claude Code mesmo, ou subprocess).

## Erros

- LLM JSON malformado → retry 1x; se falhar, registrar e seguir só com edges determinísticos
- LLM sugere ID inexistente → contar e descartar (não-fatal)
- Volume de nós explode contexto → particionar por bounded context (ver `config/partitions.yaml`)

# Arquitetura do Pipeline

Pipeline em **3 camadas** transforma código-fonte heterogêneo (D365 XML, AWS IaC, C#)
em um diagrama draw.io consolidado.

```
┌──────────────────────────────────────────────────────────────┐
│ CAMADA 3 — GERAÇÃO (determinística)                          │
│ grafo unificado → layout Graphviz → template Jinja → .drawio │
└──────────────────────────────────────────────────────────────┘
                              ▲
┌──────────────────────────────────────────────────────────────┐
│ CAMADA 2 — CORRELAÇÃO (híbrida)                              │
│ regras determinísticas + LLM para matching semântico         │
│ cada edge carrega evidência + confidence score               │
└──────────────────────────────────────────────────────────────┘
                              ▲
┌──────────────────────────────────────────────────────────────┐
│ CAMADA 1 — EXTRAÇÃO (determinística)                         │
│ parsers por fonte → modelo intermediário JSON normalizado    │
│ D365 XML │ Terraform/CFN │ Roslyn C#                         │
└──────────────────────────────────────────────────────────────┘
```

---

## Modelo intermediário (formato neutro)

Todas as camadas trocam JSONs no mesmo schema:

```jsonc
// nodes.json
{
  "nodes": [
    {
      "id": "string único, namespaced por fonte",
      "type": "d365.plugin_step | aws.lambda | csharp.class | ...",
      "label": "nome humano",
      "source": "d365 | aws | csharp",
      "evidence": "path/file:line",
      "props": { /* específico do tipo */ }
    }
  ],
  "edges": [
    {
      "from": "node_id",
      "to": "node_id",
      "kind": "triggers | calls | publishes | consumes | reads | writes | deploys | executes",
      "confidence": 0.0-1.0,
      "evidence": ["string explicando match"]
    }
  ]
}
```

`id` namespaced (`d365.plugin_step.X`, `aws.lambda.Y`, `csharp.class.Z`) evita colisão.
`evidence` permite auditoria: cada nó/edge aponta pra fonte original.

---

## CAMADA 1 — Extração

### 1A. D365 (parser XML)

**Entrada**: `.zip` de solution exportado do Dynamics, ou pasta `src/Solutions/`
de uma solution unpacked.

**Processo**:

1. Descompactar `.zip` (se necessário).
2. Parsear `customizations.xml` com `lxml` (XPath).
3. Extrair seções:
   - `<Entities>` → tabelas custom
   - `<SdkMessageProcessingSteps>` → registros de plugin
   - `<CustomApis>` → custom APIs
   - `<Workflows>` → workflows / flows
   - `<WebResources>` → web resources (JS/HTML)
4. Emitir nó por elemento. Campo-ponte: `props.class` (FQN da classe C#).

**Saída**: `outputs/d365_nodes.json`

### 1B. AWS IaC (parser Terraform / CloudFormation)

**Entrada**: pasta com `.tf` ou `.yaml`/`.json` CloudFormation.

**Processo**:

1. Detectar formato (`.tf` → HCL, `.yaml`/`.json` com `AWSTemplateFormatVersion` → CFN).
2. Parsear:
   - Terraform: `python-hcl2`
   - CloudFormation: `cfn-flip` ou YAML direto
3. Para cada recurso, emitir nó com `type = aws.<service>`.
4. Detectar referências `${aws_x.y.z}` ou `!Ref` / `!GetAtt` → edges internos AWS.

**Saída**: `outputs/aws_nodes.json`

Campos-ponte: `props.function_name`, `props.queue_name`, `props.domain_name`,
`props.env` (variáveis de ambiente — frequentemente contêm URLs D365).

### 1C. C# (Roslyn ou regex)

**Entrada**: repositório C# com `.csproj` / `.cs`.

**Processo (Roslyn)**:

1. Carregar todos `.cs` em syntax trees.
2. Achar classes que implementam `IPlugin`, `IPluginExecutionContext`,
   ou herdam de base classes conhecidas.
3. Detectar `[CrmPluginRegistration(...)]` (registro Spkl/EarlyBound).
4. Achar custom APIs (atributo + assinatura).
5. Achar **integrações externas**:
   - `HttpClient.PostAsync/GetAsync` → extrair URL literal ou variável.
   - `AmazonSQSClient`, `AmazonS3Client`, etc. → extrair recurso alvo.
   - `appsettings.json` / `Environment.GetEnvironmentVariable` → ler config.
6. Emitir nó por classe relevante.

**Fallback regex**: se Roslyn for caro de configurar, regex em `.cs`
captura 60–70% dos casos.

**Saída**: `outputs/csharp_nodes.json`

Campos-ponte: `props.fqn` (FQN da classe — bate com `d365.props.class`),
`props.external_calls[]`.

---

## CAMADA 2 — Correlação

### 2A. Regras determinísticas (rodam primeiro)

| Regra | Edge gerado |
|---|---|
| `csharp.fqn == d365.props.class` | `d365.step --executes--> csharp.class` |
| `aws.lambda.handler` contém FQN C# | `aws.lambda --deploys--> csharp.class` |
| Terraform ref `${X.Y.Z}` | `nodeA --uses--> nodeB` |
| `csharp.external_calls.target` literal == `aws.X.url/name` | `csharp.class --calls--> aws.X` |

Tudo com `confidence: 1.0`. Sem LLM.

### 2B. LLM (resíduo ambíguo)

Para o que sobrou — URLs construídas, naming inconsistente, env vars:

**Input**: JSON resumido dos nós (sem código bruto, só `id`, `type`, `props` relevantes).

**Prompt** (resumido):

```
Recebeu nós de 3 sistemas. Inferir edges CROSS-source ainda não detectados.

REGRAS DURAS:
1. Só usar IDs que existem.
2. Cada edge precisa evidência (qual prop justifica).
3. Confidence 0-1. <0.6 marca needs_review.
4. Tipos: calls|publishes|consumes|reads|writes|deploys.

FOCO:
- csharp.external_calls.target ↔ aws_nodes (URL/queue/bucket)
- aws.lambda.handler ↔ csharp.class.fqn
- aws.lambda.env vars ↔ d365 endpoints
```

**Output**: lista de edges com confidence + evidência.

### 2C. Validação

Código pós-LLM:

- Rejeita edges com `from`/`to` que não existem (anti-alucinação).
- `confidence >= 0.6` → `final_edges.json`.
- `confidence < 0.6` → `review_queue.json`.

---

## CAMADA 3 — Geração

### 3A. Montar grafo

```python
import networkx as nx
g = nx.DiGraph()
for n in nodes: g.add_node(n.id, **n)
for e in edges: g.add_edge(e.from_, e.to, **e)
```

### 3B. Layout

Graphviz calcula coordenadas:

```python
pos = nx.nx_agraph.graphviz_layout(g, prog="dot")
```

- `dot`: hierárquico (top-down) — bom pra fluxos
- `neato`/`fdp`: force-directed — bom pra redes densas
- `sfdp`: grande escala

### 3C. Render

Template Jinja (`templates/drawio.xml.j2`) gera XML drawio com:

- **Swimlanes** por source (D365 / AWS / C#)
- **Cores** por tipo (laranja AWS, azul D365, verde C#)
- **Edges** rotulados com `kind` (calls, triggers, etc.)
- **Múltiplas páginas**: C4 nível 2 (visão geral) + zoom por bounded context

**Saída**: `outputs/arquitetura.drawio`

---

## Orquestração via skills

A skill `arquitetura-gerar` chama as outras em ordem:

```
arquitetura-gerar
  ├─ arquitetura-discover           → repos.json
  ├─ (paralelo)
  │   ├─ arquitetura-extract-d365   → d365_nodes.json
  │   ├─ arquitetura-extract-aws    → aws_nodes.json
  │   └─ arquitetura-extract-csharp → csharp_nodes.json
  ├─ arquitetura-correlate          → edges.json + review_queue.json
  └─ arquitetura-render             → arquitetura.drawio
```

Cada skill é independente e pode ser invocada manualmente.

---

## Auditoria

Todo edge no diagrama tem rastreabilidade:

```
edge.evidence → ["csharp:src/Plugins/OrderHandler.cs:42 chama HttpClient.Post(https://api.orders/...)",
                 "aws:infra/apigw.tf:12 domain_name=api.orders"]
```

Permite responder "por que esse Lambda aparece ligado àquele plugin?" sem reabrir código.

---

## Limitações conhecidas

| Problema | Mitigação |
|---|---|
| Plugins late-bound (reflection) | Anotar manual em `config/overrides.yaml` |
| URLs construídas dinamicamente | LLM tenta; fica em `review_queue` se incerto |
| Naming totalmente caótico | Convenção obrigatória ou mapa manual |
| Repos enormes estouram contexto LLM | Particionar por bounded context |
| Drawio gerado fica poluído | Múltiplas páginas + filtros (esconder IAM/logs) |

---

Ver também:
- [`CONCEITOS.md`](CONCEITOS.md) — glossário
- [`USO.md`](USO.md) — como rodar

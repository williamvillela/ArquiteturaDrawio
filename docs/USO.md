# Uso

## Pré-requisitos

- **Python 3.10+**
- **Graphviz** (binário no PATH) — `winget install graphviz` no Windows
- **gh CLI** autenticado (`gh auth login`)
- **.NET SDK 8** (opcional, se for usar extractor Roslyn em vez do regex)
- Claude Code rodando neste diretório

### Dependências Python

```powershell
pip install lxml python-hcl2 cfn-flip jinja2 networkx pygraphviz pyyaml
```

> No Windows, `pygraphviz` exige Graphviz instalado. Alternativa: usar
> `dot` via subprocess (ver `scripts/render.py`).

---

## Modo orquestrado (recomendado)

Dentro do Claude Code:

```
/arquitetura-gerar org=minhaempresa
```

Parâmetros opcionais:

- `org=<nome>` — organização GitHub a varrer
- `repos=<lista,csv>` — força lista de repos (em vez de auto-discover)
- `output=<path>` — pasta de saída (default: `outputs/`)
- `confidence_threshold=0.6` — limiar pra `review_queue`

A skill orquestradora dispara as 6 sub-skills em ordem (extração em paralelo).

---

## Modo passo a passo

Útil pra debug ou re-execução parcial.

### 1. Descobrir repos

```
/arquitetura-discover org=minhaempresa
```

Saída: `outputs/repos.json` com classificação `{d365:[], aws:[], csharp:[]}`.

### 2. Extrair (pode rodar em paralelo)

```
/arquitetura-extract-d365 repo=Sales-Solutions path=src/Solutions
/arquitetura-extract-aws repo=infra-orders path=terraform
/arquitetura-extract-csharp repo=Contoso.Plugins
```

Saídas:
- `outputs/d365_nodes.json`
- `outputs/aws_nodes.json`
- `outputs/csharp_nodes.json`

### 3. Correlacionar

```
/arquitetura-correlate
```

Roda regras determinísticas + LLM. Saídas:
- `outputs/edges.json` (confidence ≥ 0.6)
- `outputs/review_queue.json` (confidence < 0.6, revisar manual)

### 4. Renderizar

```
/arquitetura-render
```

Saída: `outputs/arquitetura.drawio`. Abrir em [app.diagrams.net](https://app.diagrams.net)
ou draw.io desktop.

---

## Revisão de edges incertos

`review_queue.json` lista edges que o LLM não conseguiu confirmar com
confidence ≥ 0.6. Formato:

```json
[
  {
    "from": "csharp.class.OrderSync",
    "to": "aws.lambda.unknown",
    "kind": "calls",
    "confidence": 0.45,
    "evidence": ["HttpClient.Post(url) — url vem de config dinâmica"],
    "suggested_action": "Confirmar URL em appsettings.Production.json"
  }
]
```

Aprovar manualmente (mover pra `edges.json`) ou descartar.
Re-rodar `arquitetura-render` regenera o diagrama.

---

## Overrides manuais

Para casos que parsing/LLM não pega (reflection, plugins late-bound):

`config/overrides.yaml`:

```yaml
extra_nodes:
  - id: csharp.class.HiddenHandler
    type: csharp.plugin
    label: "Hidden Handler"
    source: csharp
    evidence: manual

extra_edges:
  - from: d365.step.SomeStep
    to: csharp.class.HiddenHandler
    kind: executes
    confidence: 1.0
    evidence: ["manual override"]

hide_nodes:
  - aws.iam.*       # esconde todos IAM roles
  - aws.cloudwatch.* # esconde log groups
```

---

## CI/CD

Para manter diagrama atualizado automaticamente, adicionar GitHub Action que
roda `/arquitetura-gerar` em cada PR mergeado em `main`. Exemplo de workflow
em `examples/github-action-arquitetura.yml` (TODO).

---

## Troubleshooting

| Problema | Causa | Fix |
|---|---|---|
| `pygraphviz` install falha | Graphviz não instalado | Instalar Graphviz primeiro |
| LLM sugere ID inexistente | Hallucination | Validação rejeita; ver log |
| Drawio abre vazio | XML malformado | Validar com `xmllint` |
| Contexto LLM estoura | Repos enormes | Particionar por bounded context (ver `config/partitions.yaml`) |
| Extractor C# perde plugins | Reflection / herança complexa | Usar `config/overrides.yaml` |

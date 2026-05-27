---
name: arquitetura-render
description: Gera arquitetura.drawio a partir dos JSONs de nós e edges. Usa networkx + Graphviz pra layout e Jinja2 pra template. Determinístico (sem LLM). Use quando o usuário pedir "renderizar diagrama", "gerar drawio", "/arquitetura-render".
---

# arquitetura-render

Última etapa: grafo unificado → XML draw.io.

## Entrada

- `outputs/d365_nodes.json`
- `outputs/aws_nodes.json`
- `outputs/csharp_nodes.json`
- `outputs/edges.json`
- `config/overrides.yaml` (opcional)
- `output=outputs/arquitetura.drawio`

## Passos

1. Carregar todos os JSONs.
2. Aplicar `overrides.yaml` (se existir): adicionar `extra_nodes`, `extra_edges`, filtrar `hide_nodes`.
3. Construir grafo `networkx.DiGraph`.
4. Calcular layout via Graphviz (`prog="dot"` por padrão).
5. Agrupar nós por `source` em swimlanes verticais.
6. Aplicar estilos por `type` (cores).
7. Renderizar template Jinja `templates/drawio.xml.j2`.
8. Gerar múltiplas páginas no `.drawio`:
   - **Página 1**: visão geral (C4 nível 2) — esconde IAM, log groups.
   - **Página 2+**: zoom por bounded context (agrupado por nome de repo / namespace).
9. Escrever `outputs/arquitetura.drawio`.

## Estilos por tipo

| Type | Fill | Stroke |
|---|---|---|
| `d365.*` | `#dae8fc` | `#6c8ebf` |
| `aws.lambda` | `#ffe6cc` | `#d79b00` |
| `aws.apigw` | `#fff2cc` | `#d6b656` |
| `aws.sqs` / `aws.sns` | `#f8cecc` | `#b85450` |
| `aws.s3` / `aws.rds` / `aws.dynamodb` | `#e1d5e7` | `#9673a6` |
| `csharp.*` | `#d5e8d4` | `#82b366` |

## Filtros padrão (página 1)

- Esconder `aws.iam_role.*`
- Esconder `aws.cloudwatch.*`
- Esconder `d365.webresource.*` (a menos que `--show-webresources`)

## Implementação

Script: `scripts/render.py`.

```bash
python scripts/render.py \
    --nodes outputs/d365_nodes.json outputs/aws_nodes.json outputs/csharp_nodes.json \
    --edges outputs/edges.json \
    --overrides config/overrides.yaml \
    --template templates/drawio.xml.j2 \
    --out outputs/arquitetura.drawio
```

## Saída

`outputs/arquitetura.drawio` — abrir em [app.diagrams.net](https://app.diagrams.net) ou draw.io desktop.

## Notas

- Layout `dot` é hierárquico (top-down). Para grafos densos, tentar `sfdp`.
- Se um nó tem grau muito alto (hub), o render adiciona prefixo visual `[HUB]`.
- Edges com `confidence < 0.85` são desenhados tracejados (visualmente sinalizam incerteza).

## Erros

- Graphviz ausente → mensagem clara; instalar
- Template não encontrado → fallback embutido (template inline mínimo)
- XML inválido na saída → validar com `xmllint --noout` antes de salvar

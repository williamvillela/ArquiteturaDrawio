# ArquiteturaDrawio

Pipeline híbrido (parsers determinísticos + LLM) que gera um diagrama draw.io
legível por humanos a partir de:

- Solutions XML do **Dynamics 365**
- Repositórios IaC **AWS** (Terraform / CloudFormation)
- Repositórios **C#** (plugins D365, custom APIs, services)

## Estrutura

```
ArquiteturaDrawio/
├── README.md
├── docs/
│   ├── ARQUITETURA.md      # como o pipeline funciona (passo a passo)
│   ├── CONCEITOS.md        # glossário técnico
│   └── USO.md              # como rodar
├── diagrams/
│   └── arquitetura-pipeline.drawio   # diagrama do próprio pipeline
├── .claude/skills/
│   ├── arquitetura-gerar/            # orquestrador (entrada principal)
│   ├── arquitetura-discover/         # descobre repos no GitHub
│   ├── arquitetura-extract-d365/     # parser XML D365
│   ├── arquitetura-extract-aws/      # parser Terraform/CFN
│   ├── arquitetura-extract-csharp/   # Roslyn / regex C#
│   ├── arquitetura-correlate/        # LLM cross-source matching
│   └── arquitetura-render/           # JSON → drawio XML
├── scripts/                # python helpers chamados pelas skills
├── templates/              # Jinja drawio template
└── outputs/                # JSONs intermediários + arquitetura.drawio final
```

## Uso rápido

No Claude Code, dentro deste projeto:

```
/arquitetura-gerar org=minhaempresa repos=auto
```

Ou passo a passo:

```
/arquitetura-discover org=minhaempresa
/arquitetura-extract-d365 repo=Sales-Solutions
/arquitetura-extract-aws repo=infra-orders
/arquitetura-extract-csharp repo=Contoso.Plugins
/arquitetura-correlate
/arquitetura-render
```

Saída: `outputs/arquitetura.drawio` — abra em [app.diagrams.net](https://app.diagrams.net) ou no draw.io desktop.

## Filosofia

| Tarefa | Camada | Razão |
|---|---|---|
| Parse XML/HCL/C# | determinística | formato fixo |
| Correlação cross-source | LLM | naming impreciso, semântica |
| Validação de IDs | determinística | LLM alucina |
| Render drawio XML | determinística | precisão |

LLM só onde há ambiguidade real. Cada edge inferido por LLM carrega
**evidência** (arquivo:linha) e **confidence score**. Edges com
confidence < 0.6 vão pra `outputs/review_queue.json` (revisão humana).

## Próximos passos

Ver `docs/ARQUITETURA.md` para detalhes de cada camada.

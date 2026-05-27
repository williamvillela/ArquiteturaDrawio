# Glossário de Conceitos

## Geral

**Grafo direcionado**
Conjunto de nós (vértices) + arestas (edges) com direção. Modelo matemático
de qualquer arquitetura: "X chama Y", "A publica em B".

**Modelo intermediário**
Formato neutro entre extração e geração. Aqui: JSON único com `nodes[]` e
`edges[]`. Permite trocar fonte ou saída sem refazer tudo.

**Determinístico vs probabilístico**
- Determinístico: mesma entrada → mesma saída. Código tradicional.
- Probabilístico: LLM. Saídas variam. Bom pra interpretação, ruim pra estrutura.

**Confidence score**
Número 0–1 anexado a edges inferidos por LLM. Permite filtrar/auditar.
`< 0.6` vai pra revisão humana.

**Evidência**
Apontador `arquivo:linha` ou justificativa textual que sustenta um nó/edge.
Auditabilidade.

---

## D365 (Dynamics 365)

**Solution**
Container de customizações. Exportado como `.zip`. Contém metadata + componentes.

**customizations.xml**
Arquivo central dentro do `.zip`. Descreve tudo: entities, plugins, workflows.

**SdkMessageProcessingStep**
Registro de plugin: associa uma classe C# (`PluginTypeName`) a um evento
(`SdkMessageName`: Create/Update/Delete) sobre uma entidade
(`PrimaryEntityName`), em um estágio (`Stage`: Pre/Post).

**CustomAPI**
Endpoint custom registrado no D365. Substitui actions/workflows pra
operações customizadas. Implementado em C#.

**Plugin**
Classe C# que implementa `IPlugin`. Executa em resposta a eventos D365.

**Web Resource**
Arquivo estático (JS, HTML, imagem) servido pelo D365. Usado em forms.

---

## AWS IaC

**IaC** (Infrastructure as Code)
Infraestrutura descrita em texto versionado.

**Terraform / HCL**
HashiCorp Config Language. Sintaxe `resource "tipo" "nome" { ... }`.
Parseável via `python-hcl2`.

**CloudFormation (CFN)**
Formato AWS nativo. YAML/JSON. Sintaxe `Resources: { LogicalId: { Type: ..., Properties: ... } }`.

**Recurso AWS**
Lambda, API Gateway, SQS, S3, RDS, EventBridge, etc. Cada um vira nó no grafo.

**Referência IaC**
`${aws_sqs_queue.orders.arn}` (TF) ou `!Ref OrdersQueue` (CFN).
Conecta recursos → vira edge no grafo.

**SAM**
Subset CFN pra serverless. Mesma lógica de parsing.

---

## C# / Roslyn

**Roslyn**
Compilador .NET exposto como API. Lê código C# como árvore navegável.

**AST** (Abstract Syntax Tree)
Representação estruturada do código. Cada nó tem tipo (`ClassDeclaration`,
`InvocationExpression`, etc.). Mais robusto que regex.

**Syntax Tree vs Semantic Model**
- Syntax: estrutura sintática (texto → árvore).
- Semantic: resolve tipos, símbolos, referências cross-file. Precisa compilar.

**FQN** (Fully Qualified Name)
`Namespace.Subnamespace.Classe`. Chave universal pra identificar classe.

**IPlugin**
Interface D365 que toda classe-plugin implementa.

**HttpClient / AWS SDK calls**
Indícios de integração externa que o extrator C# detecta.

---

## Drawio / Render

**Draw.io / diagrams.net**
Editor de diagramas. Formato `.drawio` ou `.xml`.

**mxGraphModel**
Schema XML interno do drawio. Estrutura: `<mxCell>` por nó/edge,
`<mxGeometry>` com x/y/width/height.

**Swimlane**
Container retangular agrupando nós. Usado pra separar D365 / AWS / C#.

**Graphviz**
Engine de layout. Calcula posições `(x, y)` automaticamente.
Algoritmos: `dot` (hierárquico), `neato` (force-directed), `sfdp` (grande escala).

**Jinja2**
Template engine Python. Renderiza XML drawio a partir do grafo.

**networkx**
Biblioteca Python pra manipulação de grafos. Integra com Graphviz via
`nx_agraph`.

---

## Skills (Claude Code)

**Skill**
Pasta com `SKILL.md` + assets. Claude carrega quando trigger bate.

**Frontmatter SKILL.md**
Cabeçalho YAML com `name`, `description`, `trigger`.

**Trigger**
Palavras-chave que ativam a skill. Ex: "gerar arquitetura", "extrair D365".

**Orquestrador**
Skill que chama outras skills em sequência. Aqui: `arquitetura-gerar`.

---

## C4 Model (opcional)

Convenção pra diagramas de arquitetura em níveis:

- **Nível 1**: Context — sistema + atores externos.
- **Nível 2**: Container — apps, bancos, filas dentro do sistema.
- **Nível 3**: Component — peças dentro de um container.
- **Nível 4**: Code — classes (raramente desenhado).

O render gera nível 2 + nível 3 (por bounded context).

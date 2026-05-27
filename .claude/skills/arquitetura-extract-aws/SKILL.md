---
name: arquitetura-extract-aws
description: Extrai recursos AWS de IaC (Terraform .tf ou CloudFormation .yaml/.json). Emite aws_nodes.json com Lambdas, APIs Gateway, SQS, S3, RDS, EventBridge, IAM, etc. Use quando o usuário pedir "extrair AWS", "parse Terraform", "parse CloudFormation", "/arquitetura-extract-aws".
---

# arquitetura-extract-aws

Lê IaC AWS e emite nós + edges internos.

## Entrada

- `repo=<nome>` ou `path=<local>`
- `path=<subpasta>` (default: raiz)
- `format=auto | terraform | cloudformation | sam` (default: auto-detect)
- `output=outputs/aws_nodes.json`

## O que extrai

Recursos AWS comuns. Cada um vira `type = aws.<service>`:

| Tipo de nó | Recurso TF | Recurso CFN |
|---|---|---|
| `aws.lambda` | `aws_lambda_function` | `AWS::Lambda::Function` |
| `aws.apigw` | `aws_apigatewayv2_api`, `aws_api_gateway_rest_api` | `AWS::ApiGateway*` |
| `aws.sqs` | `aws_sqs_queue` | `AWS::SQS::Queue` |
| `aws.sns` | `aws_sns_topic` | `AWS::SNS::Topic` |
| `aws.s3` | `aws_s3_bucket` | `AWS::S3::Bucket` |
| `aws.rds` | `aws_db_instance`, `aws_rds_cluster` | `AWS::RDS::*` |
| `aws.dynamodb` | `aws_dynamodb_table` | `AWS::DynamoDB::Table` |
| `aws.eventbridge` | `aws_cloudwatch_event_rule`, `aws_scheduler_schedule` | `AWS::Events::Rule` |
| `aws.iam_role` | `aws_iam_role` | `AWS::IAM::Role` |
| `aws.secrets` | `aws_secretsmanager_secret` | `AWS::SecretsManager::Secret` |
| `aws.stepfunctions` | `aws_sfn_state_machine` | `AWS::StepFunctions::StateMachine` |

## Passos

1. Clonar repo (shallow) ou usar `path` local.
2. Detectar formato:
   - `*.tf` presentes → Terraform
   - `*.yaml`/`*.json` com `AWSTemplateFormatVersion` ou `Resources:` → CloudFormation
   - `template.yaml` com `Transform: AWS::Serverless-*` → SAM (variante CFN)
3. Parse:
   - TF: `python-hcl2` → percorrer `data["resource"]`
   - CFN: `cfn-flip` ou `yaml.safe_load` → percorrer `Resources`
4. Para cada recurso, emitir nó.
5. Detectar referências cross-recurso:
   - TF: regex `${<tipo>.<nome>.<attr>}` → edge
   - CFN: `!Ref`, `!GetAtt`, `!Sub` → edge
6. Emitir JSON:

```json
{
  "source": "aws",
  "generated_at": "...",
  "nodes": [
    {
      "id": "aws.lambda.order_processor",
      "type": "aws.lambda",
      "label": "order-processor",
      "source": "aws",
      "evidence": "infra-orders/terraform/lambda.tf:23",
      "props": {
        "function_name": "prod-order-processor",
        "runtime": "dotnet8",
        "handler": "Contoso.Lambda.Orders::Handler",
        "role": "aws.iam_role.lambda_exec",
        "env": {
          "SQS_URL": "https://sqs.us-east-1.amazonaws.com/.../orders",
          "D365_API_URL": "https://contoso.crm.dynamics.com/api/data/v9.2"
        },
        "memory": 512,
        "timeout": 30
      }
    }
  ],
  "internal_edges": [
    {"from": "aws.lambda.order_processor", "to": "aws.sqs.orders",
     "kind": "consumes", "confidence": 1.0,
     "evidence": ["env.SQS_URL refs aws_sqs_queue.orders"]}
  ]
}
```

## Implementação

Script: `scripts/extract_aws.py`.

```bash
python scripts/extract_aws.py --path tmp/infra-orders/terraform \
    --format terraform \
    --out outputs/aws_nodes.json
```

## Notas

- `props.handler` (Lambda) e `props.env` são **pontes** principais pra correlação.
- IAM roles e log groups poluem o diagrama; o render por padrão filtra (mas extrai).
- CDK não é parseado diretamente; usar `cdk synth` antes pra gerar CFN.

## Erros

- Formato não detectado → pedir `format=` explícito
- HCL com `for_each` dinâmico → registrar como nó "parametrizado"; relatar

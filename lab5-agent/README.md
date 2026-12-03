# Lab 5: Researcher agent on Amazon Bedrock AgentCore

This lab wraps the Lab 1 to Lab 4 operations as tools an agent can call, then
builds and deploys a research agent that runs the whole binder-design pipeline
from a natural-language request.

## Status

Part of the 2026-12 redesign. NOT YET RUN END TO END. The AgentCore CLI flags
and template layout, the Node.js install in Code Editor, the CDK bootstrap, the
Gateway Lambda event/context field names, the SigV4 MCP client, the Strands
MCPClient wiring, and AgentCore Memory enablement all need validation on a real
account before the lab is used.

## Layout

```
lab5-agent/
  setup.sh                     install Node.js, uv, and the AgentCore CLI
  tools/
    common.py                  shared helpers (S3, validation, PDB reader)
    tool_schemas.json          MCP tool schemas, one list per gateway target
    design_binders/handler.py  design_binders_start / design_binders_status
    screen_by_plm/handler.py   screen_by_plm
    predict_complex/handler.py predict_complex_start / predict_complex_status
    score_interaction/handler.py score_interaction
  agent/
    agent.py                   AgentCore Runtime entrypoint (Strands + MCP)
    requirements.txt           extra deps the entrypoint imports
```

The notebook `lab5-agentcore-agent.ipynb` at the repository root packages the
tool Lambdas, creates the gateway, and prints the deploy and invoke commands.

## Tools

Each capability is one gateway target backed by one Lambda function. Long
running work is split into a start call and a status call.

| Target / Lambda | Tools | Service |
| --- | --- | --- |
| `design_binders` / `agent-tool-design-binders` | `design_binders_start`, `design_binders_status` | AWS Batch (Lab 1) |
| `screen_by_plm` / `agent-tool-screen-by-plm` | `screen_by_plm` | SageMaker endpoints (Lab 2) |
| `predict_complex` / `agent-tool-predict-complex` | `predict_complex_start`, `predict_complex_status` | HealthOmics (Lab 3) |
| `score_interaction` / `agent-tool-score-interaction` | `score_interaction` | S3 + ipTM (Lab 4) |

The tool name arrives in the Lambda client context as
`<targetName>___<toolName>`; each handler strips the prefix and dispatches.
Handlers read the gateway tool arguments as the raw Lambda event and return
plain JSON dicts.

## Environment variables

The notebook sets these on the Lambda functions. No value is baked into code.

| Variable | Used by | Example |
| --- | --- | --- |
| `BUCKET` | all | `workshop-data-<account_id>` |
| `JOB_QUEUE` | design-binders | `binder-design-queue` |
| `JOB_DEFINITION` | design-binders | `binder-design-def` |
| `ESM2_ENDPOINT` | screen-by-plm | `esm2-650m-endpoint` |
| `SAPROT_ENDPOINT` | screen-by-plm | `saprot-650m-endpoint` |
| `WORKFLOW_NAME` | predict-complex | `Boltz2-complex` |
| `OMICS_ROLE_ARN` | predict-complex | ARN of OmicsWorkflowRole |

The agent runtime reads `GATEWAY_URL` and `MODEL_ID`.

## IAM roles

The tool Lambdas run as the pre-created `AgentToolsLambdaRole`. The gateway
assumes `AgentCoreGatewayRole`, which can invoke `agent-tool-*` functions. The
notebook looks both up with `IamHelper().find_role_arn_by_pattern(...)`. No IAM
role is created in the notebook.

## External downloads

- `npm install -g @aws/agentcore` (the AgentCore CLI, from npm)
- Node.js via conda-forge, with an nvm fallback (`nvm` install script from
  raw.githubusercontent.com)
- `pip install uv`
- `agentcore deploy` downloads the CDK app dependencies from npm and may run
  `cdk bootstrap`

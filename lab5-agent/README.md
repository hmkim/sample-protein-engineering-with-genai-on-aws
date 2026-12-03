# Lab 5: Researcher agent on Amazon Bedrock AgentCore

This lab wraps the default CPU candidate-generation path and the optional GPU
binder-design path as tools. It deploys a research agent that can run candidate
generation, screening, complex prediction, and interface-score interpretation
from a natural-language request.

The default path uses ProGen2. ProGen2 is not target-conditioned, and model
confidence scores do not prove binding. The RFdiffusion/ProteinMPNN tool is an
advanced CustomerProvided path that requires GPU Batch resources.

## Status

The five Lambda functions and Gateway targets were deployed in a live AWS
account, and the MCP handshake listed all eight tools. The default
`generate_candidates_start`/`status` tools produced two ProGen2 candidates on
CPU Batch, and `screen_by_plm` ranked them through the live CPU endpoints. The
current `agent.py` also connected to the Gateway and answered through Claude
Sonnet while selecting the CPU path and stating the scientific caveats.

The AgentCore runtime deployment and HTTP invoke flow were validated in the
original GPU-path revision. This CPU-first revision tested the current
entrypoint directly against the same live Gateway and Bedrock model; it did not
publish a new runtime version.

## Layout

```
lab5-agent/
  setup.sh                     install Node.js, uv, and the AgentCore CLI
  tools/
    common.py                  shared helpers (S3, validation, PDB reader)
    tool_schemas.json          MCP tool schemas, one list per gateway target
    generate_candidates/handler.py generate_candidates_start / status (CPU default)
    design_binders/handler.py  design_binders_start / status (GPU advanced)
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
| `generate_candidates` / `agent-tool-generate-candidates` | `generate_candidates_start`, `generate_candidates_status` | AWS Batch CPU (Lab 1 default) |
| `design_binders` / `agent-tool-design-binders` | `design_binders_start`, `design_binders_status` | AWS Batch GPU (Lab 1 self-paced) |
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
| `JOB_QUEUE` | generate-candidates | `progen2-cpu-queue` |
| `JOB_DEFINITION` | generate-candidates | `progen2-cpu-def` |
| `OUTPUT_PREFIX` | generate-candidates | `lab1-progen/designs` |
| `SEED_PREFIX` | generate-candidates | `MEVVIVTGMSGAGK` |
| `JOB_QUEUE` | design-binders | `binder-design-queue` |
| `JOB_DEFINITION` | design-binders | `binder-design-def` |
| `ESM2_ENDPOINT` | screen-by-plm | `esm2-650m-endpoint` |
| `SAPROT_ENDPOINT` | screen-by-plm | `saprot-650m-endpoint` |
| `REFERENCE_SEQUENCE` | screen-by-plm | workshop reference protein sequence |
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

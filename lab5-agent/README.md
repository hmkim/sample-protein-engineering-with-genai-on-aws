# Lab 5: Researcher agent on Amazon Bedrock AgentCore

This lab wraps the default CPU candidate-generation path and the optional GPU
binder-design path as tools. A Standard AWS Step Functions workflow runs the
generate, screen, predict, and score steps. The deployed research agent starts
that workflow with one `run_pipeline_start` call and reports progress with
`run_pipeline_status` only when the user asks. The model sees only these two
tools; the step Lambdas are called by the workflow.

The default path uses ProGen2. ProGen2 is not target-conditioned, and model
confidence scores do not prove binding. The RFdiffusion/ProteinMPNN tool is an
advanced CustomerProvided path that requires GPU Batch resources.

## Status

The low-level Lambda handlers were validated previously in a live AWS account:
ProGen2 generated candidates on CPU Batch, `screen_by_plm` called the live CPU
endpoints, and the original Gateway completed an MCP handshake. Nova 2 Lite also
passed a real Converse `ToolUse` probe. The old model-driven polling loop later
failed after 808 seconds with an AgentCore recursion-depth error, which is why
this revision moves all waiting and polling into Step Functions.

The Step Functions workflow, the two `run_pipeline` tools, the model probe, and
the automatic CDK grant patch have passed static and mocked tests only. The
current state machine and runtime have not yet run end to end in a live account.
Validate them before an event.

## Layout

```
lab5-agent/
  setup.sh                     install Node.js 22+, uv, and AgentCore CLI 1.6.0
  cleanup_project.py           remove runtime grant code before project teardown
  statemachine/
    pipeline.asl.json          Step Functions Standard definition (Lambda ARN placeholders)
  tools/
    common.py                  shared helpers (S3, validation, PDB reader)
    tool_schemas.json          MCP tool schemas, one list per gateway target
    generate_candidates/handler.py generate_candidates_start / status (CPU default)
    design_binders/handler.py  design_binders_start / status (GPU advanced)
    screen_by_plm/handler.py   screen_by_plm
    predict_complex/handler.py predict_complex_start / predict_complex_status
    score_interaction/handler.py score_interaction
    run_pipeline/handler.py    run_pipeline_start / run_pipeline_status (Step Functions)
  agent/
    agent.py                   AgentCore Runtime entrypoint (Strands + MCP)
    agent_memory.py            same agent with AgentCore Memory
    requirements.txt           extra deps the entrypoint imports
```

The notebook `lab5-agentcore-agent.ipynb` at the repository root packages the
tool Lambdas, creates the gateway, and prints the deploy and invoke commands.

## Tools

The notebook deploys five capability Lambda functions, then adds one
Gateway-facing pipeline Lambda after the state machine exists. The Gateway keeps
all ten low-level and durable tools available for manual or advanced use. The
base agent filters that list and passes only `run_pipeline_start` and
`run_pipeline_status` to its model, so the model never polls the stage tools.
The GPU tools are usable only in a CustomerProvided account with their Batch
resources prepared.

| Target / Lambda | Tools | Service |
| --- | --- | --- |
| `generate-candidates` / `agent-tool-generate-candidates` | `generate_candidates_start`, `generate_candidates_status` | AWS Batch CPU (Lab 1 default) |
| `design-binders` / `agent-tool-design-binders` | `design_binders_start`, `design_binders_status` | AWS Batch GPU (Lab 1 self-paced) |
| `screen-by-plm` / `agent-tool-screen-by-plm` | `screen_by_plm` | SageMaker endpoints (Lab 2) |
| `predict-complex` / `agent-tool-predict-complex` | `predict_complex_start`, `predict_complex_status` | HealthOmics (Lab 3) |
| `score-interaction` / `agent-tool-score-interaction` | `score_interaction` | S3 + ipTM (Lab 4) |
| `run-pipeline` / `agent-tool-run-pipeline` | `run_pipeline_start`, `run_pipeline_status` | Step Functions workflow over the four CPU-path stage Lambdas |

For Gateway calls, the tool name arrives in the Lambda client context as
`<targetName>___<toolName>`. For direct Step Functions calls there is no client
context, so the state machine passes the tool name in the `_tool` event field.
`common.resolve_tool_name(event, context)` reads the client context first and
falls back to `_tool`.

## Pipeline workflow

Input: `num_candidates` (1 to 20), `top_n` (1 to 20 and no larger than
`num_candidates`), and optional `seed_prefix`.
Steps: `generate_candidates_start`, wait and `generate_candidates_status` until
`all_done`, `screen_by_plm` (source `progen2`, the generated run id),
`predict_complex_start` for the screened ids, wait and `predict_complex_status`
until `COMPLETED`, then `score_interaction`. The screening outputs use
`lab2-plm-screening/runs/<generation-run-id>/`, and the corresponding Boltz
inputs use `lab3-complex/input/runs/<generation-run-id>/`, so durable pipeline
executions do not overwrite one another's handoff files. Status and other
idempotent stages retry transient Lambda service errors. The Batch and
HealthOmics start stages do not retry automatically, which avoids duplicate
submissions if a response is lost. A tool `error` field, a failed HealthOmics
run, or any other error ends the execution as failed. The execution times out
after 4 hours.

Output: `stage_ids` (`generate_run_id`, `generate_job_ids`, `predict_run_id`),
`artifacts` (full S3 URIs for screening and prediction results), `screen` (the
screening result), and `ranked_result` (the `score_interaction` result).
Handlers read the gateway tool arguments as the raw Lambda event and return
plain JSON dicts.

## Environment variables

The notebook sets these values on the capability Lambda functions. No value is
baked into code. The GPU values are only usable when their CustomerProvided
Batch resources exist.

| Variable | Used by | Example |
| --- | --- | --- |
| `BUCKET` | all tool Lambdas | `workshop-data-<account_id>` |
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
| `STATE_MACHINE_ARN` | run-pipeline | ARN of the `protein-candidate-pipeline` state machine |

The agent runtime reads `GATEWAY_URL` and `MODEL_ID`. The notebook probes models
with a real Converse + ToolUse call (`us.amazon.nova-2-lite-v1:0` first) and
writes the first one that passes into `MODEL_ID`; the entrypoints default to the
same model.

## IAM roles

The tool Lambdas run as the pre-created `AgentToolsLambdaRole`. The gateway
assumes `AgentCoreGatewayRole`, which can invoke `agent-tool-*` functions. The
state machine runs as the pre-created `ProteinPipelineStateMachineRole`, which
must be able to invoke the four stage Lambda functions. `AgentToolsLambdaRole` must also
allow `states:StartExecution` and `states:DescribeExecution` on the state
machine. The notebook looks the roles up with
`IamHelper().find_role_arn_by_pattern(...)`. No IAM role is created in the
notebook. It does patch the generated CDK stack so the runtime role can invoke
the probed model and this gateway.

## External downloads

- `npm install -g @aws/agentcore@1.6.0` (the validated AgentCore CLI, from npm)
- Node.js 22 or later via conda-forge, with an nvm fallback (`nvm` install script from
  raw.githubusercontent.com)
- `pip install uv`
- `agentcore deploy` downloads the CDK app dependencies from npm and may run
  `cdk bootstrap`

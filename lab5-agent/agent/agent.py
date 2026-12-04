"""AgentCore Runtime entrypoint for the protein candidate research agent.

The agent starts one AWS Step Functions execution (run_pipeline_start) that runs
ProGen2 candidate generation on CPU, PLM screening, complex prediction, and
interface scoring, and reports progress on request (run_pipeline_status). Only the
run_pipeline tools are exposed to the model. The gateway URL and Bedrock model id
come from environment variables.

Copy this file over the CLI template entrypoint (app/<AgentName>/main.py) as the
Lab 5 notebook describes, then set GATEWAY_URL and MODEL_ID in the project
environment and deploy.

SCAFFOLD: the SigV4 httpx auth adapter and the Strands MCPClient wiring have not
been run against a live gateway. Validate before an event.
"""

import os

import httpx
from botocore.auth import SigV4Auth as BotoSigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.session import Session as BotoSession
from strands import Agent
from strands.models.bedrock import BedrockModel
from strands.tools.mcp import MCPClient
from bedrock_agentcore.runtime import BedrockAgentCoreApp

GATEWAY_URL = os.environ.get("GATEWAY_URL")
# Default model verified with the Lab 5 notebook's Converse + ToolUse probe. The
# notebook writes the probed model into MODEL_ID; override it with that variable.
MODEL_ID = os.environ.get("MODEL_ID", "us.amazon.nova-2-lite-v1:0")

# AgentCore Gateway signs requests for the bedrock-agentcore service.
GATEWAY_SERVICE = "bedrock-agentcore"

SYSTEM_PROMPT = """You are a research assistant for protein candidate generation and interaction-hypothesis evaluation on AWS.

You have two tools. The whole pipeline (ProGen2 generation, PLM screening,
Boltz-2 complex prediction, interface scoring) runs as one workflow that waits
and polls by itself.

1. To run the pipeline, call run_pipeline_start exactly once with num_candidates
   and top_n (and seed_prefix only if the user gives one). Then reply with the
   returned execution_arn and say the run is in progress. Do not poll and do not
   call run_pipeline_status in the same turn.
2. This runtime is stateless until AgentCore Memory is enabled. On a later
   request, call run_pipeline_status only when the user supplies the
   execution_arn returned by step 1. If no execution ARN is present, ask for it
   and stop. Report the status once per request. If it is RUNNING, say so and
   stop.

If run_pipeline_status returns status FAILED, TIMED_OUT or ABORTED, or any tool
returns an error field, report it and stop instead of guessing or restarting.

ProGen2 is not conditioned on the target, PLM similarity is not binding strength,
and a high Boltz-2/ipSAE/ipTM score does not prove binding. Describe results as
ranked hypotheses for follow-up, never as validated binders.

Report candidate ids, scores, and every S3 URI or key from the SUCCEEDED
output. End every SUCCEEDED response with this exact sentence: "These
model-derived scores rank hypotheses and do not prove binding." Never invent
candidate ids, sequences, run ids, execution ARNs, or scores; use only tool
results.
"""

# The agent exposes only the pipeline tools. The step Lambdas are called by the
# Step Functions workflow, not by the model.
ALLOWED_TOOLS = {"run_pipeline_start", "run_pipeline_status"}
TOOL_NAME_DELIMITER = "___"


def pipeline_tools(tools):
    """Keep only the run_pipeline tools; fail closed when they are missing."""
    selected = [
        tool
        for tool in tools
        if tool.tool_name.split(TOOL_NAME_DELIMITER)[-1] in ALLOWED_TOOLS
    ]
    found = {tool.tool_name.split(TOOL_NAME_DELIMITER)[-1] for tool in selected}
    if found != ALLOWED_TOOLS:
        raise RuntimeError(
            "Gateway is missing run_pipeline tools: "
            + ", ".join(sorted(ALLOWED_TOOLS - found))
        )
    return selected


def region():
    return os.environ.get("AWS_REGION") or BotoSession().get_config_variable("region") or "us-east-1"


class SigV4HttpxAuth(httpx.Auth):
    """Sign each outgoing MCP request with SigV4 for the gateway."""

    def __init__(self, service, region_name, session=None):
        self._session = session or BotoSession()
        self._service = service
        self._region = region_name

    def auth_flow(self, request):
        credentials = self._session.get_credentials()
        if credentials is None:
            raise RuntimeError("No AWS credentials available to sign gateway requests")
        frozen = credentials.get_frozen_credentials()
        aws_request = AWSRequest(
            method=request.method,
            url=str(request.url),
            data=request.content,
            headers=dict(request.headers),
        )
        BotoSigV4Auth(frozen, self._service, self._region).add_auth(aws_request)
        request.headers.update(dict(aws_request.headers))
        yield request


def _gateway_client():
    if not GATEWAY_URL:
        raise RuntimeError("GATEWAY_URL environment variable is not set")
    return MCPClient(
        url=GATEWAY_URL,
        auth_provider=SigV4HttpxAuth(GATEWAY_SERVICE, region()),
    )


app = BedrockAgentCoreApp()


@app.entrypoint
async def invoke(request, context=None):
    prompt = request.get("prompt") if isinstance(request, dict) else None
    if not isinstance(prompt, str) or not prompt.strip():
        return {"error": "Request must include a non-empty 'prompt' string."}

    model = BedrockModel(model_id=MODEL_ID)
    with _gateway_client() as client:
        tools = pipeline_tools(client.list_tools_sync())
        agent = Agent(model=model, tools=tools, system_prompt=SYSTEM_PROMPT)
        result = agent(prompt)
        return {"result": str(result)}


if __name__ == "__main__":
    app.run()

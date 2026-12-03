"""AgentCore Runtime entrypoint for the protein candidate research agent.

The default plan runs ProGen2 candidate generation on CPU, PLM screening, complex
prediction, and interface-score interpretation. A separate GPU tool provides
target-conditioned RFdiffusion + ProteinMPNN design in CustomerProvided accounts.
The gateway URL and Bedrock model id come from environment variables.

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
# A documented default; override with the MODEL_ID environment variable. List the
# available Claude inference profiles in the Region with:
#   aws bedrock list-inference-profiles --region $AWS_REGION \
#     --query "inferenceProfileSummaries[?contains(inferenceProfileId,'sonnet')].inferenceProfileId"
MODEL_ID = os.environ.get("MODEL_ID", "global.anthropic.claude-sonnet-4-6")

# AgentCore Gateway signs requests for the bedrock-agentcore service.
GATEWAY_SERVICE = "bedrock-agentcore"

SYSTEM_PROMPT = """You are a research assistant for protein candidate generation and interaction-hypothesis evaluation on AWS.

Use the Workshop Studio CPU path by default:

1. Call generate_candidates_start, then poll generate_candidates_status until
   all_done is true. Keep the returned run_id. Do not poll faster than every 30 seconds.
2. Call screen_by_plm with source=progen2 and that run_id. Keep the requested top candidates.
3. Call predict_complex_start, then poll predict_complex_status until the run
   status is COMPLETED. Do not poll faster than every 30 seconds.
4. Call score_interaction to rank the predicted interfaces.

If a status tool returns any_failed=true or an error field, stop the pipeline and
report the failed jobs rather than continuing with partial output.

ProGen2 is not conditioned on the target, PLM similarity is not binding strength,
and a high Boltz-2/ipSAE/ipTM score does not prove binding. Describe results as
ranked hypotheses for follow-up, never as validated binders.

The design_binders tools are an advanced CustomerProvided GPU path. Use them only
when the user explicitly says the RFdiffusion GPU Batch resources are prepared.
Otherwise use generate_candidates.

Report candidate ids, scores, scientific caveats, and S3 locations. If a tool
returns an error field, stop and report it instead of guessing. Never invent
candidate ids, sequences, run ids, or scores; use only tool results.
"""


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
        tools = client.list_tools_sync()
        agent = Agent(model=model, tools=tools, system_prompt=SYSTEM_PROMPT)
        result = agent(prompt)
        return {"result": str(result)}


if __name__ == "__main__":
    app.run()

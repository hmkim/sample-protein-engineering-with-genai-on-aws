"""AgentCore Runtime entrypoint for the protein binder research agent, WITH memory.

This is the same agent as agent.py, with one addition: it attaches an AgentCore
Memory session manager so the agent keeps context across a conversation. The
runtime gives every call a session_id (set it with `agentcore invoke --session-id`)
and every caller an actor_id, so the agent recalls what was said earlier in the
same session and the facts it has learned about the target and the candidates.

If no memory resource is deployed, MEMORY_AGENTMEMORY_ID is unset,
get_memory_session_manager returns None, and this agent behaves exactly like
agent.py (one stateless turn). Deploy the memory resource to turn memory on.

Copy this file over the CLI template entrypoint (app/agent/main.py) when you
enable AgentCore Memory, as the Lab 5 memory page describes, then set GATEWAY_URL
and MODEL_ID and deploy.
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

# Scaffolded by `agentcore create`; returns a session manager when a memory
# resource is deployed, or None when it is not.
from memory.session import get_memory_session_manager

GATEWAY_URL = os.environ.get("GATEWAY_URL")
# Default model verified with the Lab 5 notebook's Converse + ToolUse probe.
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
2. Call run_pipeline_status with that execution_arn only when the user asks for
   progress or the result. Report the status once per request. If the status is
   RUNNING, say so and stop.

If run_pipeline_status returns status FAILED, TIMED_OUT or ABORTED, or any tool
returns an error field, report it and stop instead of guessing or restarting.
Never invent candidate ids, sequences, run ids, execution ARNs, or scores; use
only what the tools return. When status is SUCCEEDED, report candidate ids,
scores, and every S3 URI or key in the tool output. End every SUCCEEDED response
with this exact sentence: "These model-derived scores rank hypotheses and do not
prove binding."

You keep memory across the conversation. Reuse the execution ARNs, run ids and
rankings from earlier turns instead of asking for them again or starting a new
pipeline run when one already exists for the same request.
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
    if not isinstance(request, dict):
        return {"error": "Request must be a JSON object with a 'prompt' string."}
    prompt = request.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return {"error": "Request must include a non-empty 'prompt' string."}

    # The runtime sets session_id (one per --session-id); actor_id identifies the
    # caller. The session manager keys the stored context on both.
    actor_id = request.get("actorId") or "default"
    session_id = getattr(context, "session_id", None) or "default-session"
    session_manager = get_memory_session_manager(session_id, actor_id)

    model = BedrockModel(model_id=MODEL_ID)
    with _gateway_client() as client:
        tools = pipeline_tools(client.list_tools_sync())
        agent = Agent(
            model=model,
            tools=tools,
            system_prompt=SYSTEM_PROMPT,
            session_manager=session_manager,
        )
        result = agent(prompt)
        return {"result": str(result)}


if __name__ == "__main__":
    app.run()

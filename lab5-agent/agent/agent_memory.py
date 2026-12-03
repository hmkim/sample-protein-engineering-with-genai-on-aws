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
MODEL_ID = os.environ.get("MODEL_ID", "global.anthropic.claude-sonnet-4-6")

# AgentCore Gateway signs requests for the bedrock-agentcore service.
GATEWAY_SERVICE = "bedrock-agentcore"

SYSTEM_PROMPT = """You are a research assistant for protein binder design on AWS.

You design binders against a prepared target, screen them, predict the complexes,
and rank them. Use the tools in this order and respect that some steps are long
running:

1. design_binders_start to submit the design jobs, then poll design_binders_status
   until all_done is true. Do not poll faster than every 30 seconds.
2. screen_by_plm to rank the designs and keep the top candidates.
3. predict_complex_start to start the complex prediction, then poll
   predict_complex_status until the run status is COMPLETED. Do not poll faster
   than every 30 seconds.
4. score_interaction to rank the candidates.

Report the ranked candidates with their scores and the S3 locations. If a tool
returns an error field, stop and report it instead of guessing. Never invent
design ids, sequences, run ids, or scores; use only what the tools return.

You keep memory across the conversation. Reuse the target, design ids, run ids
and rankings from earlier turns instead of asking for them again or re-running a
step that already finished.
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
        tools = client.list_tools_sync()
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

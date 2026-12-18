"""Every span attribute name the library writes, and the names of the kinds of step.

The GenAI names are OpenTelemetry's semantic conventions for generative AI.
"""

# The kind of step a span records, as the value of STEP.
STEP = "llm_observability.step"
REQUEST_STEP = "request"
MODEL_CALL_STEP = "model_call"
RETRIEVAL_STEP = "retrieval"
TOOL_CALL_STEP = "tool_call"
WAIT_STEP = "wait_on_person"

# Model calls and tool calls.
OPERATION_NAME = "gen_ai.operation.name"
CHAT_OPERATION = "chat"
EXECUTE_TOOL_OPERATION = "execute_tool"
PROVIDER_NAME = "gen_ai.provider.name"
REQUEST_MODEL = "gen_ai.request.model"
TOOL_NAME = "gen_ai.tool.name"

# The event on the span a wait on a person was begun in.
WAIT_STARTED_EVENT = "wait started"
WAIT_NAME = "wait.name"

# A failed step.
ERROR_TYPE = "error.type"

# The resource of every span.
SERVICE_NAME = "service.name"

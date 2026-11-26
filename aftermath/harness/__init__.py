"""Agent harness: a short loop over any OpenAI-compatible chat API, with a fixed prefix
for the provider's cache, tools filtered by the canon, validated outputs and costs."""

from .batch import BatchOutcome, RoundAborted, run_batch
from .client import ChatClient, ChatResponse, ProviderError, ToolCall
from .config import Settings, load_settings
from .loop import (
    AgentFailed,
    AgentResult,
    CapReached,
    Caps,
    CostMeter,
    parse_output,
    run_agent,
    summarize,
)
from .pricing import Rates, Usage, load_rates
from .prompt import Prefix, build_messages, output_instructions
from .tools import Tool, agent_tools

__all__ = [
    "AgentFailed",
    "AgentResult",
    "BatchOutcome",
    "CapReached",
    "Caps",
    "ChatClient",
    "ChatResponse",
    "CostMeter",
    "Prefix",
    "ProviderError",
    "Rates",
    "RoundAborted",
    "Settings",
    "Tool",
    "ToolCall",
    "Usage",
    "agent_tools",
    "build_messages",
    "load_rates",
    "load_settings",
    "output_instructions",
    "parse_output",
    "run_agent",
    "run_batch",
    "summarize",
]

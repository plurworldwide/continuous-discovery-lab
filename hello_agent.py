"""Milestone 0: the smallest possible agent.

Run:  .\\.venv\\Scripts\\python.exe hello_agent.py
"""

import asyncio

from dotenv import load_dotenv
from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ResultMessage,
    TextBlock,
    query,
)

from cda.config import MAX_BUDGET_USD, MODEL

# 1. Read ANTHROPIC_API_KEY from the local .env file into the environment.
load_dotenv()

# 2. Configure the agent. Every option here is a deliberate restriction.
options = ClaudeAgentOptions(
    model=MODEL,
    system_prompt=(
        "You are a blunt product-discovery coach. "
        "Answer in at most three sentences."
    ),
    tools=[],               # no built-in tools: this agent can only talk
    setting_sources=[],     # ignore ~/.claude settings, hooks and CLAUDE.md
    max_turns=1,            # one answer, then stop
    max_budget_usd=MAX_BUDGET_USD,
)

PROMPT = "Why is 'build a dashboard' a bad answer to 'why are users churning?'"


async def main() -> None:
    # 3. query() is an async stream of messages. We react to each type.
    async for message in query(prompt=PROMPT, options=options):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    print(f"\nAGENT: {block.text}\n")
        elif isinstance(message, ResultMessage):
            print(f"[done: {message.num_turns} turns, cost ${message.total_cost_usd or 0:.4f}]")


if __name__ == "__main__":
    asyncio.run(main())

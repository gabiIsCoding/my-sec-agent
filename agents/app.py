"""
Chainlit web UI for the SEC Analyst agent.

Usage:
    chainlit run agents/app.py
"""

import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import anthropic
import chainlit as cl
import yaml
from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

load_dotenv(Path(__file__).parent.parent / ".env")

ROOT = Path(__file__).parent.parent
YAML_PATH = Path(__file__).parent / "sec_analyst.agent.yaml"

anthropic_client = anthropic.Anthropic()

MODEL_SIMPLE   = "claude-haiku-4-5-20251001"
MODEL_STANDARD = "claude-sonnet-4-6"
MODEL_COMPLEX  = "claude-opus-4-8"

CLASSIFY_PROMPT = """\
Classify the user's financial question into one of three complexity tiers:

simple   — No analysis needed. Pure lookups: list filings, get CIK/SIC, check if a
           company exists. Single tool call expected, no interpretation required.

standard — Standard financial questions: retrieve a specific metric (revenue, net income,
           EPS, cash flow) for a named quarter or year, read one section of a filing
           (MD&A, risk factors). One or two tool calls, straightforward interpretation.

complex  — Multi-step reasoning required: compare metrics across companies or multiple
           years, synthesize narrative sections with numbers, identify trends, explain
           changes, or answer questions that require reading and integrating several
           parts of a filing.

Reply with exactly one word: simple, standard, or complex."""

TIER_MODEL = {
    "simple":   MODEL_SIMPLE,
    "standard": MODEL_STANDARD,
    "complex":  MODEL_COMPLEX,
}

TIER_NAME = {
    "simple":   "Haiku",
    "standard": "Sonnet",
    "complex":  "Opus",
}


def load_config() -> tuple[str, str]:
    with open(YAML_PATH) as f:
        config = yaml.safe_load(f)
    return config["model"], config["system"]


def mcp_tool_to_anthropic(tool) -> dict:
    return {
        "name": tool.name,
        "description": tool.description or "",
        "input_schema": tool.inputSchema,
    }


def classify_question(question: str) -> str:
    response = anthropic_client.messages.create(
        model=MODEL_SIMPLE,
        max_tokens=10,
        messages=[{"role": "user", "content": f"{CLASSIFY_PROMPT}\n\nQuestion: {question}"}],
    )
    tier = response.content[0].text.strip().lower()
    return tier if tier in ("simple", "standard", "complex") else "standard"


@cl.on_chat_start
async def on_chat_start():
    _, system = load_config()

    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "server.py")],
        env=dict(os.environ),
    )

    # Start MCP server and keep connection open for the session
    read_write = stdio_client(server_params)
    read, write = await read_write.__aenter__()

    session = ClientSession(read, write)
    await session.__aenter__()
    await session.initialize()

    tools = (await session.list_tools()).tools
    anthropic_tools = [mcp_tool_to_anthropic(t) for t in tools]

    cl.user_session.set("mcp_read_write", read_write)
    cl.user_session.set("mcp_session", session)
    cl.user_session.set("anthropic_tools", anthropic_tools)
    cl.user_session.set("system", system)
    cl.user_session.set("messages", [])

    await cl.Message(
        content=(
            "🧑‍💼 I'm your **SEC EDGAR financial analyst**. "
            "I answer questions about public companies using live data from their SEC filings — "
            "10-K annual reports and 10-Q quarterly reports.\n\n"
            "✅ **What I can help with**\n"
            "- 📊 Financial figures: revenue, net income, EPS, cash flow, balance sheet\n"
            "- 📋 Notes to financial statements: debt, segments, taxes, leases, stock comp\n"
            "- 💬 Management commentary: MD&A, business description, outlook\n"
            "- ⚠️ Risk factors and governance disclosures\n"
            "- 📈 Multi-year or multi-quarter comparisons\n"
            "- 🔗 Source traceability: every figure links back to the original SEC filing\n\n"
            "❌ **What I cannot help with**\n"
            "- Real-time stock prices or market data\n"
            "- Analyst ratings or consensus estimates\n"
            "- News, earnings call transcripts, or private company data\n\n"
            "🙋 **Try asking:**\n"
            "- *What was NVDA's revenue in FY2025 Q3?*\n"
            "- *Summarize Apple's risk factors from the latest 10-K*\n"
            "- *What is MSFT's debt maturity schedule?*"
        ),
        author="SEC Analyst",
    ).send()


@cl.on_message
async def on_message(message: cl.Message):
    session: ClientSession = cl.user_session.get("mcp_session")
    anthropic_tools: list = cl.user_session.get("anthropic_tools")
    system: str = cl.user_session.get("system")
    messages: list = cl.user_session.get("messages")

    question = message.content

    # Classify and route
    tier = classify_question(question)
    model = TIER_MODEL[tier]
    model_name = TIER_NAME[tier]

    await cl.Message(
        content=f"*Routing to {model_name}*",
        author="router",
        type="assistant_message",
    ).send()

    messages.append({"role": "user", "content": question})

    # Agent loop
    while True:
        response = anthropic_client.messages.create(
            model=model,
            max_tokens=4096,
            system=system,
            tools=anthropic_tools,
            messages=messages,
        )

        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason != "tool_use":
            full_text = "".join(b.text for b in response.content if b.type == "text")
            if full_text:
                await cl.Message(content=full_text, author="SEC Analyst").send()
            break

        tool_results = []
        for block in response.content:
            if block.type != "tool_use":
                continue

            args_preview = ", ".join(f"{k}={v!r}" for k, v in block.input.items())

            async with cl.Step(name=f"{block.name}({args_preview})", type="tool") as step:
                try:
                    call_result = await session.call_tool(block.name, block.input)
                    content = call_result.content[0].text if call_result.content else ""
                    step.output = content[:500] + "..." if len(content) > 500 else content
                except Exception as e:
                    content = json.dumps({"error": str(e)})
                    step.output = content

            tool_results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": content,
            })

        messages.append({"role": "user", "content": tool_results})

    cl.user_session.set("messages", messages)


@cl.on_chat_end
async def on_chat_end():
    session = cl.user_session.get("mcp_session")
    read_write = cl.user_session.get("mcp_read_write")
    if session:
        try:
            await session.__aexit__(None, None, None)
        except Exception:
            pass
    if read_write:
        try:
            await read_write.__aexit__(None, None, None)
        except Exception:
            pass

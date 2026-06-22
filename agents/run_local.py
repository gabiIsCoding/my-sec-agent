"""
Local runner — connects to the stdio MCP server directly, no public URL needed.

Usage:
    python agents/run_local.py "Apple Q1 FY2025 revenue?"
    python agents/run_local.py          # interactive REPL
"""

import asyncio
import json
import os
import sys
from pathlib import Path

import anthropic
import yaml
from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from rich.console import Console
from rich.markdown import Markdown
from rich.prompt import Prompt

load_dotenv(Path(__file__).parent.parent / ".env")

ROOT = Path(__file__).parent.parent
YAML_PATH = Path(__file__).parent / "sec_analyst.agent.yaml"

client = anthropic.Anthropic()
console = Console()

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


def classify_question(question: str) -> str:
    response = client.messages.create(
        model=MODEL_SIMPLE,
        max_tokens=10,
        messages=[
            {"role": "user", "content": f"{CLASSIFY_PROMPT}\n\nQuestion: {question}"},
        ],
    )
    tier = response.content[0].text.strip().lower()
    if tier not in ("simple", "standard", "complex"):
        tier = "standard"
    return tier


TIER_MODEL = {
    "simple":   MODEL_SIMPLE,
    "standard": MODEL_STANDARD,
    "complex":  MODEL_COMPLEX,
}

TIER_LABEL = {
    "simple":   "[dim]haiku[/dim]",
    "standard": "[dim]sonnet[/dim]",
    "complex":  "[dim]opus[/dim]",
}


def load_system_prompt() -> tuple[str, str]:
    with open(YAML_PATH) as f:
        config = yaml.safe_load(f)
    return config["model"], config["system"]


def mcp_tool_to_anthropic(tool) -> dict:
    return {
        "name": tool.name,
        "description": tool.description or "",
        "input_schema": tool.inputSchema,
    }


async def run_query(question: str, session: ClientSession, anthropic_tools: list, model: str, system: str, messages: list):
    messages.append({"role": "user", "content": question})

    while True:
        response = client.messages.create(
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
                console.print(Markdown(full_text))
            break

        tool_results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            args_preview = ", ".join(f"{k}={v!r}" for k, v in block.input.items())
            console.print(f"[dim]⚙ {block.name}({args_preview})[/dim]")
            try:
                call_result = await session.call_tool(block.name, block.input)
                content = call_result.content[0].text if call_result.content else ""
            except Exception as e:
                content = json.dumps({"error": str(e)})
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": content,
            })

        messages.append({"role": "user", "content": tool_results})


INTRO = """\
I'm your SEC EDGAR financial analyst🧑‍💼. I can answer questions about public companies
using live data pulled directly from their SEC filings — 10-K annual reports and
10-Q quarterly reports.

**✅What I can help with**
- Financial figures: revenue, net income, EPS, cash flow, balance sheet items
- Management commentary: MD&A, business description, outlook
- Risk factors and governance disclosures
- Multi-year or multi-quarter comparisons
- Source traceability: every figure I cite links back to the original SEC filing

**❌What I cannot help with**
- Real-time stock prices or market data
- Analyst ratings or consensus estimates
- News, earnings call transcripts, or private company data

**🙋Ask me anything about a public company's filings. For example:**
- *"What was NVDA's revenue in FY2025 Q3?"*
- *"Summarize Apple's risk factors from the latest 10-K"*
- *"Compare MSFT and GOOGL operating income for 2023"*
"""


async def repl(session: ClientSession, tools: list, default_model: str, system: str):
    console.rule(f"[bold green]SEC Analyst[/bold green] [dim]auto-routing enabled[/dim]")
    console.print(Markdown(INTRO))
    console.print("[dim]Ctrl-C to quit[/dim]\n")
    anthropic_tools = [mcp_tool_to_anthropic(t) for t in tools]
    messages = []
    while True:
        try:
            q = Prompt.ask("[bold cyan]You[/bold cyan]")
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]Bye.[/dim]")
            break
        if not q.strip():
            continue
        console.print()
        tier = classify_question(q)
        model = TIER_MODEL[tier]
        console.print(f"[dim]routing → {tier} ({TIER_LABEL[tier]})[/dim]\n")
        await run_query(q, session, anthropic_tools, model, system, messages)
        console.rule(style="dim")
        console.print()


async def main():
    default_model, system = load_system_prompt()

    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "server.py")],
        env=dict(os.environ),
    )

    question = " ".join(sys.argv[1:]).strip() if len(sys.argv) > 1 else None

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            console.print(f"[dim]Connected — {len(tools)} tools available[/dim]\n")
            if question:
                anthropic_tools = [mcp_tool_to_anthropic(t) for t in tools]
                tier = classify_question(question)
                model = TIER_MODEL[tier]
                console.print(f"[dim]routing → {tier} ({TIER_LABEL[tier]})[/dim]\n")
                await run_query(question, session, anthropic_tools, model, system, [])
            else:
                await repl(session, tools, default_model, system)


if __name__ == "__main__":
    asyncio.run(main())

# SEC EDGAR MCP

An MCP server that gives AI assistants live access to SEC EDGAR filings — 10-K annual reports, 10-Q quarterly reports, and financial statement notes.

Teams auth smoke test after Claude login.

This repo has two independent parts:

- **MCP server** — a standalone tool server. Connect it to any MCP-compatible client (Claude Desktop, Claude Code, Cursor, etc.) and ask questions directly through the client's interface.
- **Agent** — a Chainlit web UI and terminal REPL that embed the MCP server and add automatic model routing (Haiku / Sonnet / Opus based on question complexity). Requires an Anthropic API key.

## MCP Tools

| Tool | Description |
|---|---|
| `get_company_info` | Company name, CIK, SIC code, SEC EDGAR link |
| `get_recent_filings` | List recent 10-K / 10-Q / 8-K filings |
| `get_annual_sheets` | Full-year financial statements (income, balance sheet, cash flow) |
| `get_annual_section` | 10-K sections — MD&A, risk factors, business description |
| `get_annual_notes` | Notes to 10-K financials — debt, segments, taxes, leases, EPS |
| `get_quarterly_sheets` | Quarterly financial statements (XBRL structured data) |
| `get_quarterly_section` | 10-Q sections — MD&A, quarterly risk factors |
| `get_quarterly_notes` | Notes to 10-Q financials |

---

## Part 1 — MCP Server

### Setup

**Requirements:** Python 3.11+, [uv](https://docs.astral.sh/uv/)

```bash
git clone https://github.com/YOUR_USERNAME/my-sec-mcp
cd my-sec-mcp
uv sync
```

Set the SEC EDGAR User-Agent (required by SEC for all EDGAR API requests):

```bash
cp .env.example .env
# edit .env and set SEC_EDGAR_USER_AGENT="Your Name (your@email.com)"
```

### Connect to Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "sec-mcp": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/my-sec-mcp", "python", "server.py"],
      "env": {
        "SEC_EDGAR_USER_AGENT": "Your Name (your@email.com)"
      }
    }
  }
}
```

### Connect to Claude Code

```bash
claude mcp add sec-mcp \
  -e SEC_EDGAR_USER_AGENT="Your Name (your@email.com)" \
  -- uv run --directory /path/to/my-sec-mcp python server.py
```

### HTTP mode (remote / shared access)

```bash
python server.py --http   # listens on 0.0.0.0:8000
```

```bash
claude mcp add sec-mcp --transport http http://localhost:8000/mcp
```

---

## Part 2 — Agent

The agent wraps the MCP server with a conversational interface and automatic model routing. It does not require a separate running MCP server — it spawns one internally.

### Setup

```bash
# Chainlit web UI
uv sync --extra ui

# Terminal REPL only (no Chainlit)
uv sync --extra agents
```

Add your Anthropic API key to `.env`:

```
ANTHROPIC_API_KEY=sk-ant-...
```

### Chainlit web UI

```bash
chainlit run agents/app.py
```

Opens at `http://localhost:8000`. Questions are automatically routed to the appropriate model:

| Tier | Model | Example |
|---|---|---|
| Simple | Haiku | "List AAPL's recent 10-K filings" |
| Standard | Sonnet | "What was MSFT's revenue in Q2 FY2024?" |
| Complex | Opus | "Compare NVDA and AMD operating margins over 3 years" |

### Terminal REPL

```bash
# interactive
python agents/run_local.py

# single question
python agents/run_local.py "What was NVDA's revenue in FY2025 Q3?"
```

---

## Project structure

```
server.py                    # MCP server entry point (Part 1)
tools/
  annual.py                  # 10-K tools
  quarterly.py               # 10-Q tools
  notes.py                   # financial statement notes
  base.py                    # shared helpers
agents/                      # Agent (Part 2)
  app.py                     # Chainlit web UI
  run_local.py               # terminal REPL
  sec_analyst.agent.yaml     # system prompt and agent config
pyproject.toml
.env.example
```

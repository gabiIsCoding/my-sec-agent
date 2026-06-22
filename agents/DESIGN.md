# SEC Analyst Agent — Design Notes

## Overview

This agent is a SEC EDGAR-based financial analyst focused on 10-K annual reports and 10-Q quarterly filings. Every answer it provides must come from live company filings retrieved in real time — never from the model's training-data memory.

**What it can do**
- Answer questions about any US public company's financials — revenue, net income, EPS, margins, cash flow, balance sheet
- Retrieve management commentary, risk factors, and business descriptions from 10-K and 10-Q filings
- Pull structured footnote detail: debt schedules, segment breakdowns, lease tables, tax rate reconciliations, stock compensation
- Derive metrics like free cash flow from XBRL data, or retrieve non-GAAP figures (e.g. adjusted EBITDA) from filing HTML sections
- Compare figures across multiple years from a single filing
- Cite every answer with a direct link to the original SEC filing

**What it cannot do**
- Real-time stock prices, analyst ratings, or consensus estimates — these are not in SEC filings
- Earnings call transcripts or news — outside the scope of EDGAR
- Non-US companies — foreign issuers use a different filing format not currently supported

---

## Why edgartools

The agent's data layer is built on [edgartools](https://github.com/dgunning/edgartools), an open-source Python library that wraps the SEC EDGAR public API.

**Library credibility**: edgartools has been accepted into the **Claude for Open Source Program** by Anthropic, with 2.32 million PyPI downloads and 803 organisational private forks indicating broad enterprise adoption. It does not interpret or estimate any numbers — it is a parser and HTTP client that returns data byte-for-byte as submitted to the SEC.

**How it parses 10-K and 10-Q filings**: edgartools retrieves the filing index from EDGAR, then locates and downloads the relevant documents. For financial statements, it parses the inline XBRL file where every figure is machine-tagged with a standardized concept, unit, and period — returning structured DataFrames with no OCR involved. For notes, it uses `FilingSummary.xml` to identify note structure and XBRL `TextBlock` tags to extract the narrative content. For sections like MD&A and Risk Factors, it extracts text from the filing HTML using heading boundaries. All of this is exposed through clean Python objects (`TenK`, `TenQ`, `Note`) so the agent never handles raw HTTP or XML directly.

---

## Why the Tools Return Precise Data

### XBRL: Machine-Readable Financial Numbers

Every 10-K and 10-Q must include a companion XBRL file where each figure is tagged with a standardized concept (`us-gaap:Revenues`, etc.), unit, and period — validated by the SEC on submission. `get_annual_sheets` and `get_quarterly_sheets` parse this file and return up to six statements with no OCR or LLM inference involved.

### HTML Text: Boundary-Based Extraction

`get_annual_section` and `get_quarterly_section` extract narrative sections (MD&A, Risk Factors, etc.) from the filing HTML. 10-K items are globally unique (Item 1–16), so the tool slices by heading boundary directly. 10-Q item numbers repeat across Part I and Part II, so the tool requires a `(part, item)` pair to disambiguate. Both tools cap output at `max_chars` and return `truncated: true` when cut.

### Notes: A Third Data Pipeline

`get_annual_notes` and `get_quarterly_notes` expose the numbered footnotes in Item 8 — US GAAP disclosures containing detail the main statements omit: revenue by geography, debt maturity schedules, segment profit, deferred tax, stock compensation, and lease tables. Each note's narrative and sub-tables are concatenated from XBRL into a single result. If a note is an XBRL stub with no inline text, the tool returns `has_content: false` so the agent can surface this to the user rather than returning an empty answer.

| Need | Tool |
|------|------|
| Revenue, net income, EPS | `get_*_sheets` |
| Management's explanation | `get_*_section` (MD&A) |
| Accounting detail | `get_*_notes` |

---

## Architecture

```
User question
      │
      ▼
Haiku 4.5 — classifier (~300ms, no tools)
      │  Rates question complexity: simple / standard / complex
      │
      ├── simple   → Haiku 4.5    (list filings, get CIK, single lookup)
      ├── standard → Sonnet 4.6   (specific metric, one section, one filing)
      └── complex  → Opus 4.8     (multi-year comparison, cross-section synthesis)
                          │
                          │  Agent thinking chain (three checks in order):
                          │
                          ├─ Check 1: Feasibility
                          │    Can this be answered from SEC filings?
                          │    No → tell the user directly, call no tools
                          │    Yes → Check 2
                          │
                          ├─ Check 2: Clarity
                          │    Can I map the question to a specific tool and period?
                          │    No → ask the user to rephrase in standard filing terms
                          │    Yes → Check 3
                          │
                          ├─ Check 3: Intent statement
                          │    Write one line before first tool call:
                          │    "Understanding: [question restated] → [tool]([params])"
                          │    User can correct the interpretation in next message
                          │
                          └─ Tool call(s)
                                 │
                                 ├── get_annual_sheets       ← XBRL annual statements (up to 5 tables)
                                 ├── get_annual_section      ← 10-K narrative sections (Item 1–16)
                                 ├── get_annual_notes        ← 10-K notes to financial statements
                                 ├── get_quarterly_sheets    ← XBRL quarterly statements (up to 5 tables)
                                 ├── get_quarterly_section   ← 10-Q narrative sections (Part I / II)
                                 ├── get_quarterly_notes     ← 10-Q notes to financial statements
                                 ├── get_recent_filings      ← list of recent filings for a ticker
                                 └── get_company_info        ← company CIK, SIC, SEC page link
                                         │
                                         ▼
                                 If tool returns empty or has_content: false:
                                   Tell user what was returned
                                   State best guess about where the data might be
                                   Ask user to confirm before retrying
```

Every tool returns a `sec_url` pointing to the original filing on SEC EDGAR. The agent is required to include this link whenever it cites a figure.

---

## Agent Framework

The agent is built on the **Claude ADK** (Anthropic Python SDK + MCP Python SDK). Using the ADK directly rather than a higher-level framework gives three advantages:

- **Full control over the agent loop** — model selection, tool routing, and error handling are explicit and inspectable, not hidden inside a framework abstraction
- **Native MCP integration** — tools are served over the MCP protocol, so the same `server.py` can be connected to any MCP-compatible client without code changes
- **Native multi-turn memory** — conversation history is maintained in the messages array across turns, so the agent can reference earlier questions and answers within the same session without any additional state management
- **Configuration over code** — the system prompt and default model live in `sec_analyst.agent.yaml`, keeping agent behavior separate from runner logic and easy to iterate without touching Python

---

## Interface

The web UI is built with [Chainlit](https://chainlit.io) — a Python-native framework for LLM applications that requires no frontend code. Tool calls are displayed as collapsible steps showing the tool name, parameters, and result preview, giving users full visibility into what data was retrieved and from which filing. Each browser session maintains its own conversation history and MCP connection independently.

---

## What It Can Do

| Question type | Example |
|---------------|---------|
| Annual financial figures | "What was AAPL's full-year revenue in 2024?" |
| Quarterly financial figures | "NVDA net income for FY2025 Q3?" |
| Multi-period comparison | "GOOGL revenue 2021 vs 2022" |
| Management commentary | "What did MSFT's 2023 10-K MD&A say about cloud growth?" |
| Risk factors | "What are the main risks in TSLA's latest 10-K?" |
| Notes to financials | "Apple's debt maturity schedule" / "NVDA segment breakdown" |

---

## What It Cannot Do

| Question type | Reason |
|---------------|---------|
| Real-time stock price or market data | Not disclosed in SEC filings |
| Analyst ratings, price targets, or consensus estimates | Third-party data, not filed with the SEC |
| News, earnings call transcripts, or sentiment | SEC filings are not a real-time news source |
| Private company financials | Private companies do not file with the SEC |
| Non-US companies | Foreign private issuers use a different filing format (20-F); not currently supported |

---

## Key Design Decisions

### 1. Three-check thinking chain before any tool call
The agent runs three checks in sequence before calling a tool: feasibility (can SEC filings answer this?), clarity (can I map the question to a specific tool and period?), and intent statement (write one line declaring the interpretation). Before the first tool call, the agent writes `Understanding: [question restated] → [tool]([params])` so the user can correct a misinterpretation in their next message. This prevents the two most common failure modes: calling tools for out-of-scope questions, and silently misunderstanding what the user asked.

### 2. Empty tool results surface the problem, not a hallucination
When any tool returns empty content or `has_content: false`, the agent tells the user plainly, shares a reasoned guess about where the data might be, and asks for confirmation before retrying. The agent does not fill the gap with training-data estimates or silently move on.

### 3. XBRL sheets and text sections are separate tools
The two data sources are fundamentally different in nature. Keeping them as separate tools lets the agent make an explicit choice: sheets for numbers, sections for narrative. When both are needed (e.g. verify a figure against the original filing table), the agent calls them in sequence.

### 4. Mandatory citation on every claim
Every factual figure must be accompanied by a source block: company name, form type, section, reporting period, and `sec_url`. This prevents the model from silently substituting stale training-data memory for live filing data, and lets the user independently verify any number.

### 5. Multi-year comparison is built into XBRL
edgartools preserves all reporting period columns when parsing XBRL (e.g. 2022, 2023, 2024), so the agent can answer multi-year comparison questions from a single tool call without fetching multiple filings.

### 6. Adaptive truncation handling
Narrative sections are capped at `max_chars`. When a tool returns `truncated: true`, the agent flags this to the user and can retry with a larger limit (escalation path: 20 000 → 50 000 → 300 000 chars), preventing incomplete context from producing a wrong or partial answer.

### 7. Fiscal year calendar and period-based lookup
Different companies end their fiscal years in different months. The system prompt embeds a fiscal calendar for major tech companies, and quarterly filings are located by matching `period_of_report` directly (e.g. `period="2024-10"`) rather than guessing from a month-range table. This makes the lookup company-agnostic and unambiguous.

### 8. Model routing by question complexity
A lightweight Haiku classifier runs before every query (~300ms overhead) and assigns one of three tiers:

| Tier | Model | Typical questions |
|------|-------|------------------|
| simple | Haiku 4.5 | List filings, look up CIK/SIC, check company existence |
| standard | Sonnet 4.6 | Single metric for a named quarter/year, one filing section |
| complex | Opus 4.8 | Multi-year comparison, cross-company analysis, synthesizing narrative with numbers |

If classification fails, the system defaults to `standard`. This keeps costs low for routine lookups while preserving full capability for analytical questions.

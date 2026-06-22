"""My SEC EDGAR MCP Server."""

import logging
import os
from mcp.server.fastmcp import FastMCP
from edgar import Company, set_identity

from tools.annual import _get_annual_sheets, _get_annual_section
from tools.quarterly import _get_quarterly_sheets, _get_quarterly_section
from tools.notes import _get_annual_notes, _get_quarterly_notes
from tools.base import build_filing_url

logging.getLogger("edgar").setLevel(logging.WARNING)
set_identity(os.environ["SEC_EDGAR_USER_AGENT"])

mcp = FastMCP("My SEC MCP")


# =============================================================================
# Company
# =============================================================================

@mcp.tool()
def get_company_info(ticker: str) -> dict:
    """
    Get basic company information from SEC records.

    Args:
        ticker: Stock ticker symbol (e.g., "AAPL", "NVDA")

    Returns:
        Company name, CIK, SIC code, and link to SEC EDGAR page.
    """
    company = Company(ticker)
    cik = company.cik
    return {
        "name": company.name,
        "cik": cik,
        "sic": getattr(company, "sic", None),
        "ticker": ticker.upper(),
        "sec_url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=&owner=include&count=40",
    }


@mcp.tool()
def get_recent_filings(ticker: str, form_type: str = "10-K", limit: int = 5) -> dict:
    """
    Get recent SEC filings for a company.

    Args:
        ticker: Stock ticker symbol (e.g., "AAPL")
        form_type: Form type to filter by (e.g., "10-K", "10-Q", "8-K")
        limit: Maximum number of filings to return (default: 5)

    Returns:
        List of recent filings with dates, accession numbers, and SEC URLs.
    """
    company = Company(ticker)
    filings = company.get_filings(form=form_type)
    results = []
    for i, filing in enumerate(filings):
        if i >= limit:
            break
        results.append({
            "accession_number": filing.accession_number,
            "form_type": filing.form,
            "filing_date": str(filing.filing_date),
            "sec_url": build_filing_url(company.cik, filing.accession_number),
        })
    return {"ticker": ticker.upper(), "form_type": form_type, "filings": results}


# =============================================================================
# Annual (10-K)
# =============================================================================

@mcp.tool()
def get_annual_sheets(ticker: str, year: int = None, statement: str = None) -> dict:
    """
    Get financial statements from a 10-K annual filing.

    <when-to-use>
    Use for annual revenue, net income, total assets, annual cash flow,
    or any question about full-year performance.
    </when-to-use>

    Args:
        ticker: Stock ticker symbol (e.g., "AAPL")
        year: Filing year to retrieve (e.g., 2022). Omit for the latest filing.
        statement: Specific statement to return. Omit for all five.
            Options: "income_statement", "balance_sheet", "cash_flow",
                     "statement_of_equity", "comprehensive_income", "cover"

    Returns:
        Requested financial statement(s) with multi-year data.
    """
    return _get_annual_sheets(ticker, year, statement)


@mcp.tool()
def get_annual_section(ticker: str, item: str, year: int = None, max_chars: int = 10000) -> dict:
    """
    Extract a specific section from a 10-K annual filing.

    <when-to-use>
    Use when users ask about management commentary, risk factors, business description,
    or need to verify where a financial figure comes from (traceability).
    </when-to-use>

    Args:
        ticker: Stock ticker symbol (e.g., "AAPL")
        item: Item number (e.g., "Item 1", "Item 1A", "Item 7", "Item 7A")
        year: Filing year to retrieve (e.g., 2022). Omit for the latest filing.
        max_chars: Maximum characters to return (default: 10000)

    Returns:
        Section text with part, item, filing date, and SEC URL for traceability.
        If 'truncated' is True and the content is insufficient to answer the question,
        retry with a larger max_chars. Suggested escalation: 20000 → 50000 → 300000.
        max_chars=300000 returns the full section regardless of length.

    Available items:
        Part I   — Item 1 (Business), Item 1A (Risk Factors), Item 1C (Cybersecurity)
        Part II  — Item 7 (MD&A), Item 7A (Market Risk), Item 8 (Financial Statements)
        Part III — Item 10 (Directors), Item 11 (Exec Compensation), Item 14 (Accountant Fees)
        Part IV  — Item 15 (Exhibits)
    """
    return _get_annual_section(ticker, item, year, max_chars)


# =============================================================================
# Quarterly (10-Q)
# =============================================================================

@mcp.tool()
def get_quarterly_sheets(ticker: str, quarter: int = 1, period: str = None, statement: str = None) -> dict:
    """
    Get financial statements from a 10-Q quarterly filing.

    <when-to-use>
    Use for quarterly revenue, net income, EPS, gross margin, cash flow,
    or any specific financial metric for a quarter. Returns structured XBRL
    data with exact numbers — Q (single quarter) and YTD (year-to-date) columns.
    quarter=1 is the most recent filing.

    For traceability, pair with get_quarterly_section(part="Part I", item="Item 1")
    to show the user the original filing table as source verification.
    </when-to-use>

    <workflow>
    Step 1 — call this tool to get exact numbers from XBRL.
    Step 2 — If the user needs to verify a specific figure, also call
              get_quarterly_section(part="Part I", item="Item 1") to retrieve
              the original filing table as source verification.
    </workflow>

    <how-to-find-the-right-quarter>
    Different companies end their fiscal quarters in different months. To avoid
    guessing the ordinal (quarter=N), use get_recent_filings first to see all
    available period_of_report dates, then pass the exact period to this tool.

    Examples of period_of_report by company and fiscal quarter:
    - Apple Q3 FY2024  → period="2024-06"  (FY ends Sep, Q3=Apr-Jun)
    - NVIDIA Q3 FY2025 → period="2024-10"  (FY ends Jan, Q3=Aug-Oct)
    - Microsoft Q2 FY2024 → period="2023-12" (FY ends Jun, Q2=Oct-Dec)
    - Amazon Q3 2024   → period="2024-09"  (FY ends Dec, matches calendar)
    </how-to-find-the-right-quarter>

    Args:
        ticker: Stock ticker symbol (e.g., "AAPL")
        quarter: Ordinal index — 1=most recent, 2=second most recent (default: 1).
            Use only when you want the latest filing; prefer period= for specific quarters.
        period: period_of_report to match, in "YYYY-MM" or "YYYY-MM-DD" format.
            Use get_recent_filings first if unsure of the exact period.
        statement: Specific statement to return. Omit for all.
            Options: "income_statement", "balance_sheet", "cash_flow",
                     "statement_of_equity", "comprehensive_income", "cover"

    Returns:
        Requested financial statement(s) with current and prior year comparisons.
        Each statement is a list of rows with label and period columns.
    """
    return _get_quarterly_sheets(ticker, quarter, period, statement)


@mcp.tool()
def get_quarterly_section(ticker: str, part: str, item: str, quarter: int = 1, period: str = None, max_chars: int = 10000) -> dict:
    """
    Extract a specific section from a 10-Q quarterly filing.

    <when-to-use>
    Primary uses:
    1. Management commentary — use part="Part I", item="Item 2" for MD&A,
       where management explains revenue changes, margin pressure, and outlook.
    2. Risk factors — use part="Part II", item="Item 1A" for updated quarterly risks.
    3. Source traceability — use part="Part I", item="Item 1" to show the original
       financial statements table, verifying numbers from get_quarterly_sheets.

    For financial figures (revenue, net income, EPS), prefer get_quarterly_sheets
    for exact structured values, then use this tool for source verification.
    </when-to-use>

    Args:
        ticker: Stock ticker symbol (e.g., "AAPL")
        part: "Part I" or "Part II"
        item: Item number (e.g., "Item 1", "Item 2", "Item 1A")
        quarter: Ordinal index — 1=most recent, 2=second most recent (default: 1).
            Use only when you want the latest filing; prefer period= for specific quarters.
        period: period_of_report to match, in "YYYY-MM" or "YYYY-MM-DD" format.
            Use get_recent_filings first if unsure of the exact period.
        max_chars: Maximum characters to return (default: 10000)

    Returns:
        Section text with period, part, item, filing date, and SEC URL for traceability.
        If 'truncated' is True and the content is insufficient to answer the question,
        retry with a larger max_chars. Suggested escalation: 20000 → 50000 → 300000.
        max_chars=300000 returns the full section regardless of length.

    Available sections:
        Part I  — Item 1 (Financial Statements), Item 2 (MD&A),
                  Item 3 (Market Risk), Item 4 (Controls and Procedures)
        Part II — Item 1 (Legal Proceedings), Item 1A (Risk Factors),
                  Item 2 (Equity Sales), Item 5 (Other Info), Item 6 (Exhibits)
    """
    return _get_quarterly_section(ticker, part, item, quarter, period, max_chars)


# =============================================================================
# Notes to Financial Statements
# =============================================================================

## 1. when users mention "footnote" means "notes" in the filings


@mcp.tool()
def get_annual_notes(ticker: str, year: int = None, note_number: int = None, note_name: str = None) -> dict:
    """
    Get notes to financial statements from a 10-K annual filing.

    <when-to-use>
    Use when the user asks about any of the following — these live in Notes, not in
    the main financial statements or MD&A:
    - How revenue is broken down by product line or geography (Revenue Note)
    - How EPS is calculated, diluted share count (Earnings Per Share Note)
    - Debt structure, maturity schedule, interest rates (Debt Note)
    - Lease obligations by year (Leases Note)
    - Depreciation method, revenue recognition policy (Accounting Policies Note)
    - Effective tax rate vs statutory rate, deferred tax assets (Income Taxes Note)
    - Stock options, RSU grants, vesting schedule (Stock Compensation Note)
    - Segment revenue and profit by business unit (Segment Information Note)
    - Foreign exchange or interest rate risk exposure (Financial Instruments Note)

    Prefer this over get_annual_section("Item 8") — Notes returns structured XBRL
    content per individual note, while Item 8 is raw HTML of the entire section.

    Workflow: call with no note_number/note_name first to get the table of contents,
    then call again with the relevant note_number or note_name.
    </when-to-use>

    Args:
        ticker: Stock ticker symbol (e.g., "AAPL")
        year: Filing year (e.g., 2023). Omit for the latest filing.
        note_number: Retrieve a specific note by number (e.g., 5 for "Note 5").
            Omit to get the full table of contents.
        note_name: Retrieve a specific note by name keyword (e.g., "Debt", "Revenue",
            "Income Taxes"). Case-insensitive partial match.

    Returns:
        If note_number or note_name is given: the note's title and full text content.
        Otherwise: table of contents listing all available notes with their numbers and titles.
    """
    return _get_annual_notes(ticker, year, note_number, note_name)


@mcp.tool()
def get_quarterly_notes(ticker: str, quarter: int = 1, period: str = None, note_number: int = None, note_name: str = None) -> dict:
    """
    Get notes to financial statements from a 10-Q quarterly filing.

    <when-to-use>
    Use when the user asks about any of the following for a specific quarter:
    - Revenue breakdown by product or geography (Revenue Note)
    - Segment revenue and profit by business unit (Segment Information Note)
    - Debt changes or new borrowings during the quarter (Debt Note)
    - Updated lease obligations (Leases Note)
    - Stock compensation expense or new grants (Stock Compensation Note)
    - Tax rate changes or discrete tax items (Income Taxes Note)
    - Fair value of financial instruments (Financial Instruments Note)

    Prefer this over get_quarterly_section(part="Part I", item="Item 1") when
    targeting a specific note — it returns structured XBRL content per note,
    not the entire raw HTML of the financial statements section.

    Workflow: call with no note_number/note_name first to get the table of contents,
    then call again with the relevant note_number or note_name.
    </when-to-use>

    Args:
        ticker: Stock ticker symbol (e.g., "AAPL")
        quarter: Ordinal index — 1=most recent (default). Prefer period= for specific quarters.
        period: period_of_report in "YYYY-MM" format (e.g., "2024-10" for NVDA Q3 FY2025).
        note_number: Retrieve a specific note by number. Omit for table of contents.
        note_name: Retrieve a specific note by name keyword (e.g., "Debt", "Segments").

    Returns:
        If note_number or note_name is given: the note's title and full text content.
        Otherwise: table of contents listing all available notes with their numbers and titles.
    """
    return _get_quarterly_notes(ticker, quarter, period, note_number, note_name)


if __name__ == "__main__":
    import sys
    if "--http" in sys.argv:
        mcp.run(transport="streamable-http", host="0.0.0.0", port=8000)
    else:
        mcp.run(transport="stdio")

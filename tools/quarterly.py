"""10-Q quarterly filing tools."""

from .base import get_company, stmt_to_records, build_filing_url

# 10-Q: Item 编号在 Part I 和 Part II 会重复，必须用 (part, item) 二元组
TENQ_ITEMS = {
    ("Part I",  "Item 1"):  "Financial Statements",
    ("Part I",  "Item 2"):  "Management's Discussion and Analysis",
    ("Part I",  "Item 3"):  "Quantitative and Qualitative Disclosures About Market Risk",
    ("Part I",  "Item 4"):  "Controls and Procedures",
    ("Part II", "Item 1"):  "Legal Proceedings",
    ("Part II", "Item 1A"): "Risk Factors",
    ("Part II", "Item 2"):  "Unregistered Sales of Equity Securities",
    ("Part II", "Item 3"):  "Defaults Upon Senior Securities",
    ("Part II", "Item 4"):  "Mine Safety Disclosures",
    ("Part II", "Item 5"):  "Other Information",
    ("Part II", "Item 6"):  "Exhibits",
}


def _get_tenq_filing(ticker: str, quarter: int = 1, period: str = None):
    """
    Locate a 10-Q filing.
    - period: "YYYY-MM" or "YYYY-MM-DD" — matches against period_of_report (most precise)
    - quarter: ordinal index, 1 = most recent (fallback when period is not given)
    """
    company = get_company(ticker)
    filings = list(company.get_filings(form="10-Q"))

    if period is not None:
        matched = [
            f for f in filings
            if f.period_of_report and str(f.period_of_report).startswith(period)
        ]
        if not matched:
            available = [str(f.period_of_report) for f in filings[:8]]
            return company, None, (
                f"No 10-Q found with period_of_report starting '{period}'. "
                f"Recent periods: {available}"
            )
        return company, matched[0], None

    if quarter < 1 or quarter > len(filings):
        return company, None, f"quarter={quarter} out of range, {len(filings)} filings available"
    return company, filings[quarter - 1], None


def _get_quarterly_sheets(ticker: str, quarter: int = 1, period: str = None, statement: str = None) -> dict:
    company, filing, err = _get_tenq_filing(ticker, quarter, period)
    if err:
        return {"error": err}

    tenq = filing.obj()
    fin = tenq.financials
    if not fin:
        return {"error": "No financial data found"}

    all_statements = {
        "income_statement": fin.income_statement,
        "balance_sheet": fin.balance_sheet,
        "cash_flow": fin.cash_flow_statement,
        "statement_of_equity": fin.statement_of_equity,
        "comprehensive_income": fin.comprehensive_income,
        "cover": fin.cover,
    }

    if statement is not None:
        key = statement.lower().replace(" ", "_")
        if key not in all_statements:
            return {"error": f"Unknown statement '{statement}'. Available: {list(all_statements.keys())}"}
        selected = {key: all_statements[key]}
    else:
        selected = all_statements

    period_val = str(filing.period_of_report)
    filing_date = str(filing.filing_date)
    result = {
        "ticker": ticker.upper(),
        "period_of_report": period_val,
        "filing_date": filing_date,
        "form_type": "10-Q",
        "filing_reference": f"{ticker.upper()} 10-Q filed {filing_date}, period ending {period_val}",
        "sec_url": build_filing_url(company.cik, filing.accession_number),
    }
    for key, method in selected.items():
        try:
            stmt = method()
            if stmt is not None:
                result[key] = stmt_to_records(stmt)
        except Exception as e:
            result[f"{key}_error"] = str(e)

    return result


def _get_quarterly_section(ticker: str, part: str, item: str, quarter: int = 1, period: str = None, max_chars: int = 10000) -> dict:
    key = next(
        ((p, i) for p, i in TENQ_ITEMS if p.upper() == part.strip().upper() and i.upper() == item.strip().upper()),
        None,
    )
    if key is None:
        available = [f"{p} / {i}" for p, i in TENQ_ITEMS]
        return {"error": f"Unknown '{part} / {item}'. Available: {available}"}
    part_normalized, item_normalized = key

    company, filing, err = _get_tenq_filing(ticker, quarter, period)
    if err:
        return {"error": err}

    tenq = filing.obj()
    content = tenq.get_item_with_part(part_normalized, item_normalized)
    if not content:
        return {"error": f"{part_normalized} / {item_normalized} not found in this filing"}

    text = str(content)[:max_chars]
    return {
        "ticker": ticker.upper(),
        "period": str(filing.period_of_report),
        "filing_date": str(filing.filing_date),
        "part": part_normalized,
        "section": item_normalized,
        "section_title": TENQ_ITEMS[key],
        "truncated": len(str(content)) > max_chars,
        "content": text,
        "sec_url": build_filing_url(company.cik, filing.accession_number),
    }

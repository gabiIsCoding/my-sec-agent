"""10-K annual filing tools."""

from .base import get_company, stmt_to_records, build_filing_url

# 10-K: Item 编号全局唯一，part 仅作参考
ITEM_TO_PART = {
    "Item 1": "Part I",  "Item 1A": "Part I",  "Item 1B": "Part I", "Item 1C": "Part I",
    "Item 2": "Part I",  "Item 3": "Part I",   "Item 4": "Part I",
    "Item 5": "Part II", "Item 6": "Part II",  "Item 7": "Part II", "Item 7A": "Part II",
    "Item 8": "Part II", "Item 9": "Part II",  "Item 9A": "Part II", "Item 9B": "Part II", "Item 9C": "Part II",
    "Item 10": "Part III", "Item 11": "Part III", "Item 12": "Part III",
    "Item 13": "Part III", "Item 14": "Part III",
    "Item 15": "Part IV",  "Item 16": "Part IV",
}


def _filing_year(val) -> int | None:
    if val is None:
        return None
    return int(str(val)[:4])


def _get_tenk_filing(ticker: str, year: int | None):
    company = get_company(ticker)
    filings = company.get_filings(form="10-K")
    if year is None:
        return company, next(iter(filings))
    filing = next(
        (f for f in filings
         if _filing_year(f.filing_date) == year
         or _filing_year(getattr(f, "period_of_report", None)) == year),
        None,
    )
    return company, filing


def _get_annual_sheets(ticker: str, year: int = None, statement: str = None) -> dict:
    company, filing = _get_tenk_filing(ticker, year)
    if filing is None:
        return {"error": f"No 10-K filing found for {ticker.upper()} in year {year}"}
    tenk = filing.obj()
    fin = tenk.financials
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

    result = {
        "ticker": ticker.upper(),
        "filing_date": str(filing.filing_date),
        "period": "annual",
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


def _get_annual_section(ticker: str, item: str, year: int = None, max_chars: int = 10000) -> dict:
    item_normalized = item.strip().title()
    if item_normalized not in ITEM_TO_PART:
        return {"error": f"Unknown item '{item}'. Available: {list(ITEM_TO_PART.keys())}"}

    company, filing = _get_tenk_filing(ticker, year)
    if filing is None:
        return {"error": f"No 10-K filing found for {ticker.upper()} in year {year}"}
    tenk = filing.obj()

    content = tenk[item_normalized]
    if not content:
        return {"error": f"{item_normalized} not found in this filing"}

    text = str(content)[:max_chars]
    return {
        "ticker": ticker.upper(),
        "filing_date": str(filing.filing_date),
        "part": ITEM_TO_PART[item_normalized],
        "section": item_normalized,
        "truncated": len(str(content)) > max_chars,
        "content": text,
        "sec_url": build_filing_url(company.cik, filing.accession_number),
    }

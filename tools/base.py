"""Shared utilities for all tools."""

import os
import re
from edgar import Company, set_identity


def init_edgar():
    set_identity(os.environ["SEC_EDGAR_USER_AGENT"])


def get_company(ticker: str) -> Company:
    return Company(ticker)


def build_filing_url(cik, accession_number: str) -> str:
    clean = accession_number.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{clean}/{accession_number}-index.htm"


def stmt_to_records(stmt) -> list:
    df = stmt.to_dataframe()
    if df.empty:
        return []
    period_cols = [c for c in df.columns if re.match(r"\d{4}-\d{2}-\d{2}", c)]
    keep = df[(df["dimension"] == False) | (df["abstract"] == False)][["label"] + period_cols].dropna(how="all", subset=period_cols)
    return keep.drop_duplicates(subset=["label"]).to_dict(orient="records")

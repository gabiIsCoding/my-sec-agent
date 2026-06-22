"""Financial statement notes tools — works for both 10-K and 10-Q."""

from .base import get_company, build_filing_url
from .annual import _get_tenk_filing
from .quarterly import _get_tenq_filing


def _note_to_dict(note) -> dict:
    parts = []
    if note.text:
        parts.append(note.text)
    for child in note.children:
        try:
            t = child.text() if callable(getattr(child, "text", None)) else None
            if t:
                parts.append(t)
        except Exception:
            pass
    full_text = "\n\n".join(parts) if parts else None

    result = {
        "number": note.number,
        "title": note.title,
        "short_name": note.short_name,
        "has_content": bool(full_text),
    }
    if full_text:
        result["text"] = full_text
        result["text_length"] = len(full_text)
    else:
        result["warning"] = (
            "This note has no XBRL text content. The disclosure may appear in a "
            "dedicated filing section rather than in the financial statement notes."
        )
    return result


def _get_notes(filing, company, form_type: str, note_number: int = None, note_name: str = None) -> dict:
    report = filing.obj()
    notes = report.notes
    if not notes or not notes._notes:
        return {"error": f"No notes found in this {form_type} filing"}

    if note_number is not None:
        note = notes[note_number]
        if note is None:
            available = [f"Note {n.number}: {n.title}" for n in notes._notes]
            return {"error": f"Note {note_number} not found. Available: {available}"}
        return {
            "ticker": company.name,
            "form_type": form_type,
            "filing_date": str(filing.filing_date),
            "sec_url": build_filing_url(company.cik, filing.accession_number),
            "note": _note_to_dict(note),
        }

    if note_name is not None:
        note = notes[note_name]
        if note is None:
            available = [f"Note {n.number}: {n.title}" for n in notes._notes]
            return {"error": f"Note '{note_name}' not found. Available: {available}"}
        return {
            "ticker": company.name,
            "form_type": form_type,
            "filing_date": str(filing.filing_date),
            "sec_url": build_filing_url(company.cik, filing.accession_number),
            "note": _note_to_dict(note),
        }

    # Return table of contents
    toc = [{"number": n.number, "title": n.title, "has_tables": n.has_tables} for n in notes._notes]
    return {
        "ticker": company.name,
        "form_type": form_type,
        "filing_date": str(filing.filing_date),
        "sec_url": build_filing_url(company.cik, filing.accession_number),
        "notes_count": len(toc),
        "notes": toc,
    }


def _get_annual_notes(ticker: str, year: int = None, note_number: int = None, note_name: str = None) -> dict:
    company, filing = _get_tenk_filing(ticker, year)
    if filing is None:
        return {"error": f"No 10-K filing found for {ticker.upper()} in year {year}"}
    return _get_notes(filing, company, "10-K", note_number, note_name)


def _get_quarterly_notes(ticker: str, quarter: int = 1, period: str = None, note_number: int = None, note_name: str = None) -> dict:
    company, filing, err = _get_tenq_filing(ticker, quarter, period)
    if err:
        return {"error": err}
    return _get_notes(filing, company, "10-Q", note_number, note_name)

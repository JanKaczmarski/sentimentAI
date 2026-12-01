"""Source-format parsing into provider-neutral contiguous structural blocks."""

import re
import unicodedata
from collections import Counter
from dataclasses import replace

from bs4 import BeautifulSoup
from bs4.element import Tag

from sentiment_system.application.use_cases.reviewed_chunking import StructuralBlock
from sentiment_system.application.use_cases.sec_content import _parts, sec_html_to_text, select_sec_content
from sentiment_system.domain.chunking import SourceReference
from sentiment_system.domain.documents import SourceDocument

_ROLE = re.compile(
    r"Chief|Officer|Analyst|President|Director|Executive|Investor Relations|\bCEO\b|\bCFO\b|\bVP\b", re.I
)
_NAME = re.compile(r"[A-Z][A-Za-z'’-]+(?:[ .]+[A-Z][A-Za-z'’.-]*){1,5}(?:,? (?:Jr|Sr)\.?)?")
_QA = re.compile(r"^(?:QUESTION[S]?\s*(?:AND|&|[-–])\s*ANSWER[S]?(?: SECTION)?|Q\s*&\s*A):?$", re.I)


def _amount_cells(row: Tag) -> list[str]:
    values = [
        re.sub(r"\s+", "", cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"], recursive=False)
    ]
    return [v for v in values if re.fullmatch(r"[$€£(−-]*\d[\d,.]*[)%]*", v)]


def _reference(text: str, start: int, end: int, role: str) -> SourceReference:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return SourceReference(start, end, role, text[start:end])


def _person(name: str) -> bool:
    return bool(
        _NAME.fullmatch(name)
        and not name.isupper()
        and not any(
            len(part.rstrip(".,")) > 1 and part.rstrip(".,").isupper() and part.rstrip(".,") not in {"II", "III", "IV"}
            for part in name.split()
        )
        and not _ROLE.search(name)
        and not re.search(r"\bInc\b|\bCorp\b|\bBank\b|PARTICIPANTS", name)
    )


def _speaker(label: str, following: str) -> str:
    if re.match(r"^Operator(?:\s*[:^]|$)", label):
        return "Operator"
    if "^" in label:
        name = label.split("^", 1)[0].strip()
        return name if name == "Operator" or _person(name) else ""
    for separator in (" – ", " — ", " - ", ", ", ": "):
        if separator in label:
            name, role = label.split(separator, 1)
            if _person(name) and _ROLE.search(role):
                return name
    if _person(label) and len(following) < 180 and _ROLE.search(following):
        return label
    return ""


def source_structure(document: SourceDocument) -> tuple[StructuralBlock, ...]:
    """Parse existing cleaned text without rewriting it or guessing missing source geometry."""
    text = document.cleaned_content
    tables = _source_tables(document) if document.source == "sec" else ()
    cuts = {0, len(text), *(t.start for t in tables), *(t.end for t in tables)}
    position = 0
    for line in text.splitlines(keepends=True):
        position += len(line)
        cuts.add(position)
    ordered = sorted(cuts)
    lines = [(a, b, text[a:b].strip()) for a, b in zip(ordered, ordered[1:])]
    counts = Counter(label for _, _, label in lines if label)
    transcript = document.document_type == "earnings_call_transcript"
    result: list[StructuralBlock] = []
    current = StructuralBlock(0, 0)
    heading_ref: tuple[SourceReference, ...] = ()
    speaker_ref: tuple[SourceReference, ...] = ()
    qna, question = False, ""
    roster = False
    analysts = {label.lstrip("•* ").split(";", 1)[0] for _, _, label in lines if ";" in label and "Analyst" in label}
    table_index = 0

    def flush(end: int) -> None:
        nonlocal current
        if end > current.start:
            result.append(replace(current, end=end))
        current = replace(current, start=end, end=end)

    for index, (start, end, label) in enumerate(lines):
        if start < current.start:
            continue
        if table_index < len(tables) and start >= tables[table_index].start:
            table = tables[table_index]
            flush(table.start)
            result.append(table)
            current = replace(current, start=table.end, end=table.end)
            table_index += 1
            if start < table.end:
                continue
        if not label:
            continue
        reason = ""
        if re.fullmatch(r"(?:Page\s+\d+(?:\s+of\s+\d+)?|\d+\s+of\s+\d+)", label, re.I) or (
            transcript and re.fullmatch(r"\d{1,3}", label)
        ):
            reason = "page_number"
        elif (
            len(label) < 180
            and re.match(r"^Copyright\s*(?:©|\(c\))?", label, re.I)
            and re.search(r"FactSet|CallStreet|All Rights Reserved", label, re.I)
        ):
            reason = "copyright"
        elif transcript and re.match(r"^(?:©\d{4}\s+Refinitiv\.|consent of Refinitiv\.)", label):
            reason = "publisher_copyright"
        elif transcript and label.startswith("REFINITIV STREETEVENTS |"):
            reason = "publisher_page_header"
        elif (
            counts[label] >= 3
            and len(label) < 180
            and re.search(
                r"earnings (?:call|conference)|corrected transcript|www\.callstreet|1-877-FACTSET", label, re.I
            )
        ):
            reason = "repeated_page_header"
        if reason:
            flush(start)
            result.append(StructuralBlock(start, end, "furniture", omission=reason))
            current = replace(current, start=end, end=end)
            continue
        following = next((v for _, _, v in lines[index + 1 : index + 4] if v), "")
        speaker = _speaker(label, following) if transcript and not roster else ""
        if speaker:
            flush(start)
            name_start = text.index(speaker, start, end)
            speaker_ref = (_reference(text, name_start, name_start + len(speaker), "speaker"),)
            if qna and (speaker in analysts or re.search(r"Analyst", label + " " + following, re.I)):
                question = f"question:{start}"
            current = replace(
                current,
                references=heading_ref + speaker_ref,
                speaker=speaker,
                turn_id=f"turn:{start}",
                qa_id=question,
            )
        elif (
            _QA.fullmatch(label)
            or label.rstrip(":").upper() in {"PRESENTATION", "MANAGEMENT DISCUSSION SECTION"}
            or label.rstrip(":").casefold() in {"corporate speakers", "participants", "disney speakers"}
            or re.match(r"^Item\s+\d+[A-Z]?[.: ]", label, re.I)
            or (
                label.isupper()
                and 4 <= sum(c.isalpha() for c in label)
                and len(label) < 120
                and not label.endswith((".", "?", "!"))
            )
        ):
            flush(start)
            heading_ref = (_reference(text, start, end, "section"),)
            if "PARTICIPANTS" in label or label.rstrip(":").casefold() in {
                "corporate speakers",
                "participants",
                "disney speakers",
            }:
                roster = True
            elif label.rstrip(":").upper() in {"PRESENTATION", "MANAGEMENT DISCUSSION SECTION"} or _QA.fullmatch(label):
                roster = False
                speaker_ref = ()
                current = replace(current, speaker="", turn_id="", qa_id="")
            if _QA.fullmatch(label):
                qna, question, speaker_ref = True, "", ()
                current = replace(current, speaker="", turn_id="", qa_id="")
            current = replace(current, heading=label, references=heading_ref + speaker_ref)
        elif not tables and not transcript and "\t" in text[start:end]:
            # Plain-text tables have row relationships, but no invented column geometry.
            flush(start)
            stop = index + 1
            while stop < len(lines) and ("\t" in text[lines[stop][0] : lines[stop][1]] or not lines[stop][2]):
                stop += 1
            table_end = lines[stop - 1][1]
            header = _reference(text, start, end, "table_header")
            boundaries = [start] + [a for a, _, value in lines[index + 1 : stop] if value] + [table_end]
            result.append(
                StructuralBlock(
                    start,
                    table_end,
                    "financial_table",
                    heading_ref + (header,),
                    current.heading,
                    table_id=f"table:{start}",
                    rows=tuple(zip(boundaries, boundaries[1:])),
                )
            )
            current = replace(current, start=table_end, end=table_end)
    # A mapped table may begin within a line (common with normalized SEC text).
    while table_index < len(tables):
        table = tables[table_index]
        flush(table.start)
        result.append(table)
        current = replace(current, start=table.end, end=table.end)
        table_index += 1
    flush(len(text))
    return tuple(result)


def _source_tables(document: SourceDocument) -> tuple[StructuralBlock, ...]:
    text = document.cleaned_content
    normalized: list[str] = []
    offsets: list[int] = []
    for index, character in enumerate(text):
        for char in unicodedata.normalize("NFKC", character):
            if char.isspace():
                if normalized and normalized[-1] != " ":
                    normalized.append(" ")
                    offsets.append(index)
            else:
                normalized.append(char)
                offsets.append(index)
    flat = "".join(normalized)
    form = (
        document.provenance.form
        if document.provenance
        else (
            document.artifact.form
            if document.artifact
            else (document.document_type if document.document_type in {"10-K", "10-Q", "8-K"} else None)
        )
    )
    raw = document.raw_content
    if document.cleaning_version == "sec-main-disclosure-v1":
        parts = [part for part in _parts(raw) if part.document_type == "8-K"]
        if len(parts) != 1:
            raise ValueError("ambiguous SEC main disclosure")
        raw = parts[0].content
    else:
        raw = select_sec_content(raw, form=form).content
    soup = BeautifulSoup(raw, "html.parser")
    output = []
    cursor = 0
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if table.find("table") or len(rows) < 2:
            continue
        numeric = sum(len(re.findall(r"\d[\d,.]*", row.get_text(" ", strip=True))) >= 2 for row in rows)
        if numeric < len(rows) / 2:
            continue
        value = " ".join(unicodedata.normalize("NFKC", sec_html_to_text(str(table))).split())
        if not value:
            continue
        left = flat.find(value, cursor)
        if left < 0:
            raise ValueError("unmapped_source_table")
        right = left + len(value)
        start, end = offsets[left], offsets[right - 1] + 1
        nonempty_rows = [row for row in rows if row.get_text(" ", strip=True)]
        financial_rows = sum(
            bool(_amount_cells(row))
            and max(
                (len(cell.get_text(" ", strip=True)) for cell in row.find_all(["td", "th"], recursive=False)), default=0
            )
            <= 200
            for row in nonempty_rows
        )
        layout = financial_rows < max(1, len(nonempty_rows) / 3)
        row_starts = [start]
        header_end = start
        header_open = True
        row_groups: list[SourceReference] = []
        row_cursor = left
        for row in rows:
            row_value = " ".join(unicodedata.normalize("NFKC", sec_html_to_text(str(row))).split())
            if not row_value:
                continue  # Empty HTML layout rows have no cleaned text; surrounding spans retain separators.
            found = flat.find(row_value, row_cursor, right) if row_value else -1
            if found < 0:
                raise ValueError("unmapped_source_table_row")
            row_start, row_end = offsets[found], offsets[found + len(row_value) - 1] + 1
            if row_start > row_starts[-1]:
                row_starts.append(row_start)
            # Leading TH/date/period/unit rows are contextual headers, never a 320-char truncation.
            category = bool(
                re.fullmatch(
                    r"(?:Assets|Liabilities|Current assets|Current liabilities|Revenues?|Operating Expenses):?",
                    row_value,
                    re.I,
                )
            )
            amounts = _amount_cells(row)
            date_row = bool(
                re.search(
                    r"January|February|March|April|May|June|July|August|September|October|November|December",
                    row_value,
                    re.I,
                )
            ) and all(re.fullmatch(r"(?:19|20)\d{2}", v) or (v.isdigit() and int(v) <= 31) for v in amounts)
            has_amount = any(not re.fullmatch(r"(?:19|20)\d{2}", v) for v in amounts) and not date_row
            data_row = not row.find("th") and (category or has_amount or len(row_value) > 250)
            if not data_row and header_open:
                header_end = row_end
            else:
                header_open = False
                if not re.search(r"\d", row_value) and len(row_value) < 200:
                    row_groups.append(_reference(text, row_start, row_end, "preceding_table_label"))
            row_cursor = found + len(row_value)
        refs: list[SourceReference] = []
        # Captions/units often sit outside TABLE. Keep nearby verified lines, not fabricated labels.
        preceding = list(re.finditer(r"[^\n]+", text[max(0, start - 500) : start]))[-3:]
        for match in preceding:
            a, b = max(0, start - 500) + match.start(), max(0, start - 500) + match.end()
            if a > 0 and text[a - 1] != "\n":
                continue  # Do not manufacture a caption from a clipped source line.
            line = text[a:b].strip()
            unit_label = re.match(
                r"^\(?(?:unaudited[; ,]+)?(?:\$?\s*in|Dollars in)\s+(?:millions|thousands|billions)\b", line, re.I
            )
            caption_label = (
                len(line) < 180
                and not line.endswith(".")
                and re.search(
                    r"^(?:KEY RESULTS|SUMMARIZED FINANCIAL RESULTS)|Consolidated.*(?:statements|balance sheets)|^The following table\b",
                    line,
                    re.I,
                )
            )
            if unit_label or caption_label:
                refs.append(_reference(text, a, b, "table_caption"))
        if header_end > start and not layout:
            refs.append(_reference(text, start, header_end, "table_header"))
        role = "contents_table" if re.search(r"\bItem\s+\d|PART\s+I", value[:500], re.I) else "financial_table"
        if layout:
            role = "layout_table"
        elif re.search(r"\bName\b.*\b(?:Age|Office|Title|Position)\b", value[:200], re.I):
            role = "reference_table"
            refs = [ref for ref in refs if ref.role == "table_header"]
        row_starts.append(end)
        output.append(
            StructuralBlock(
                start,
                end,
                role,
                tuple(refs),
                table_id=f"table:{start}",
                rows=() if layout else tuple(zip(row_starts, row_starts[1:])),
                row_groups=() if layout else tuple(row_groups),
            )
        )
        cursor = right
    return tuple(output)

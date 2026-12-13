"""Small .xlsx reader and writer (standard library only: the servers have no pip packages).

Reading: text, numbers, booleans, cached formula results, rich text, hyperlinks and hidden rows. Files come from
partners, so size is bounded and document type declarations are refused (entity expansion).
Writing: plain text cells only. Text is never written as a formula, so a title starting with « = » stays text.
"""
from __future__ import annotations

import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

MAX_ENTRIES = 2_000
MAX_PART = 30_000_000          # bytes, one part once unpacked
MAX_TOTAL = 80_000_000         # bytes, the whole file once unpacked
MAX_ROWS = 50_000
MAX_COLUMNS = 500

_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL_STRICT = "{http://purl.oclc.org/ooxml/officeDocument/relationships}"
_HYPERLINK = re.compile(r'^\s*HYPERLINK\(\s*"([^"]+)"', re.I)
_REF = re.compile(r"^([A-Z]{1,3})([0-9]+)$")


class XlsxError(ValueError):
    """The file cannot be read as a workbook."""


@dataclass
class Row:
    number: int
    cells: dict[int, str] = field(default_factory=dict)     # column index (0 = A) → text
    links: dict[int, str] = field(default_factory=dict)     # column index → link target
    hidden: bool = False


@dataclass
class Sheet:
    name: str
    rows: list[Row]
    hidden: bool = False


def column_index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def column_letters(index: int) -> str:
    out = ""
    index += 1
    while index:
        index, r = divmod(index - 1, 26)
        out = chr(65 + r) + out
    return out


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(node, name: str):
    return [c for c in node if _local(c.tag) == name]


def _rich_text(node) -> str:
    """Text of <si>/<is>: direct <t>, or the runs; phonetic guides (<rPh>) are not part of the text."""
    out = []
    for c in node:
        if _local(c.tag) == "t":
            out.append(c.text or "")
        elif _local(c.tag) == "r":
            out += [t.text or "" for t in _children(c, "t")]
    return "".join(out)


def _number(v: str) -> str:
    """« 12.0 » → « 12 »: Excel stores every number as a float."""
    try:
        f = float(v)
    except ValueError:
        return v
    return str(int(f)) if f == f and abs(f) < 1e15 and f == int(f) else v


class _Package:
    def __init__(self, path: Path):
        try:
            self.zip = zipfile.ZipFile(path)
        except (OSError, zipfile.BadZipFile) as exc:
            raise XlsxError(f"{path.name}: not a readable .xlsx file ({exc})") from exc
        infos = self.zip.infolist()
        if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_TOTAL:
            self.zip.close()
            raise XlsxError(f"{path.name}: file too large")
        self.name, self.names = path.name, {i.filename for i in infos}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.zip.close()

    def xml(self, part: str):
        try:
            with self.zip.open(part) as f:
                data = f.read(MAX_PART + 1)
        except (KeyError, RuntimeError, NotImplementedError, OSError, zipfile.BadZipFile) as exc:
            raise XlsxError(f"{self.name}: part {part} unreadable ({exc})") from exc
        if len(data) > MAX_PART:
            raise XlsxError(f"{self.name}: part {part} too large")
        # OOXML is UTF-8 or UTF-16; a declaration hidden in UTF-16 is caught by dropping the null bytes
        if b"<!DOCTYPE" in data.replace(b"\x00", b"").upper():
            raise XlsxError(f"{self.name}: part {part} contains a document type declaration")
        try:
            return ET.fromstring(data)
        except ET.ParseError as exc:
            raise XlsxError(f"{self.name}: part {part} is not valid XML ({exc})") from exc

    def relations(self, part: str) -> dict[str, str]:
        """id → target (external links as they are, internal ones as part names)."""
        folder, base = posixpath.split(part)
        rels = posixpath.join(folder, "_rels", base + ".rels")
        if rels not in self.names:
            return {}
        out = {}
        for r in self.xml(rels):
            target = r.get("Target") or ""
            if r.get("TargetMode") != "External":
                target = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
            out[r.get("Id") or ""] = target
        return out


def read(path: str | Path) -> list[Sheet]:
    path = Path(path)
    with _Package(path) as pkg:
        if "xl/workbook.xml" not in pkg.names:
            raise XlsxError(f"{path.name}: no workbook inside (is it an .xls or a password-protected file?)")
        strings = []
        if "xl/sharedStrings.xml" in pkg.names:
            strings = [_rich_text(si) for si in _children(pkg.xml("xl/sharedStrings.xml"), "si")]
        rels = pkg.relations("xl/workbook.xml")
        sheets = []
        for group in _children(pkg.xml("xl/workbook.xml"), "sheets"):
            for s in group:
                target = rels.get(s.get(_REL + "id") or s.get(_REL_STRICT + "id") or "")
                if target in pkg.names and "/chartsheets/" not in target:
                    sheets.append(Sheet(s.get("name") or "", _rows(pkg, target, strings),
                                        (s.get("state") or "visible") != "visible"))
        return sheets


def _rows(pkg: _Package, part: str, strings: list[str]) -> list[Row]:
    root = pkg.xml(part)
    rows: dict[int, Row] = {}
    previous = 0
    for data in _children(root, "sheetData"):
        for r in data:
            try:
                number = int(r.get("r") or previous + 1)
            except ValueError as exc:
                raise XlsxError(f"{pkg.name}: row without a valid number") from exc
            previous = number
            row = Row(number, hidden=r.get("hidden") in ("1", "true"))
            next_col = 0
            for c in _children(r, "c"):
                m = _REF.match(c.get("r") or "")
                col = column_index(m.group(1)) if m else next_col
                next_col = col + 1
                if col >= MAX_COLUMNS:
                    continue
                text, link = _cell(pkg, c, strings)
                if text:
                    row.cells[col] = text
                if link:
                    row.links[col] = link
            if row.cells or row.links:
                rows[number] = row
                if len(rows) > MAX_ROWS:
                    raise XlsxError(f"{pkg.name}: more than {MAX_ROWS} rows")
    rels = pkg.relations(part)
    for group in _children(root, "hyperlinks"):
        for h in group:
            target = rels.get(h.get(_REL + "id") or h.get(_REL_STRICT + "id") or "")
            m = _REF.match((h.get("ref") or "").split(":")[0])
            if target and m and int(m.group(2)) in rows:
                rows[int(m.group(2))].links[column_index(m.group(1))] = target
    return [rows[n] for n in sorted(rows)]


def _cell(pkg: _Package, c, strings: list[str]) -> tuple[str, str]:
    kind = c.get("t") or "n"
    formula = "".join(f.text or "" for f in _children(c, "f"))
    m = _HYPERLINK.match(formula)
    link = m.group(1) if m else ""
    if kind == "inlineStr":
        return " ".join("".join(_rich_text(i) for i in _children(c, "is")).split()), link
    v = next((x.text or "" for x in _children(c, "v")), "")
    if kind == "s":
        try:
            v = strings[int(v)] if v else ""
        except (ValueError, IndexError) as exc:
            raise XlsxError(f"{pkg.name}: cell {c.get('r')} points to a missing text") from exc
    elif kind == "b":
        v = "TRUE" if v == "1" else "FALSE"
    elif kind == "e":                      # #REF!, #N/A… : an error is not a value
        v = ""
    elif kind == "n":
        v = _number(v)
    return " ".join(v.split()), link


# ------------------------------------------------------------------------------------------------ writing

_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")
_SHEET_NAME = re.compile(r"[\[\]:*?/\\]")
CELL_LIMIT = 32_767


def _safe(value: object) -> str:
    return escape(_ILLEGAL.sub(" ", "" if value is None else str(value))[:CELL_LIMIT])


def write(path: str | Path | BinaryIO, sheets: list[dict]) -> None:
    """Each sheet: {"name", "header": [...], "rows": [[...]], "widths": [...]?, "choices": {column: [values]}?}."""
    if not sheets:
        raise ValueError("a workbook needs at least one sheet")
    names = []
    for s in sheets:
        base = (_SHEET_NAME.sub(" ", s["name"]).strip(" '") or "Sheet")[:31]
        name, k = base, 2
        while name.lower() in (n.lower() for n in names):
            name, k = f"{base[:27]} ({k})", k + 1
        names.append(name)
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    ctype = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    parts = {
        "[Content_Types].xml": head + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{ctype}.sheet.main+xml"/>'
        f'<Override PartName="/xl/styles.xml" ContentType="{ctype}.styles+xml"/>'
        + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{ctype}.worksheet+xml"/>'
                  for i in range(1, len(sheets) + 1)) + "</Types>",
        "_rels/.rels": head + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{office}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": head + f'<workbook {ns} xmlns:r="{office}"><sheets>'
        + "".join(f'<sheet name={quoteattr(n)} sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(names, 1))
        + "</sheets></workbook>",
        "xl/_rels/workbook.xml.rels": head + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(f'<Relationship Id="rId{i}" Type="{office}/worksheet" Target="worksheets/sheet{i}.xml"/>'
                  for i in range(1, len(sheets) + 1))
        + f'<Relationship Id="rId{len(sheets) + 1}" Type="{office}/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": head + f'<styleSheet {ns}><fonts count="2"><font/><font><b/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
        '<cellXfs count="2"><xf xfId="0"/><xf xfId="0" fontId="1" applyFont="1"/></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>',
    }
    for i, s in enumerate(sheets, 1):
        parts[f"xl/worksheets/sheet{i}.xml"] = head + _sheet_xml(s, ns)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, xml in parts.items():
            z.writestr(name, xml)


def _sheet_xml(s: dict, ns: str) -> str:
    header, rows = list(s["header"]), list(s["rows"])
    table = [header] + rows
    body = []
    for n, values in enumerate(table, 1):
        cells = "".join(
            f'<c r="{column_letters(k)}{n}" t="inlineStr"{" s=" + chr(34) + "1" + chr(34) if n == 1 else ""}>'
            f'<is><t xml:space="preserve">{_safe(v)}</t></is></c>'
            for k, v in enumerate(values) if v is not None and v != "")
        body.append(f'<row r="{n}">{cells}</row>')
    widths = "".join(f'<col min="{k}" max="{k}" width="{w}" customWidth="1"/>' for k, w in enumerate(s.get("widths") or [], 1))
    checks = [f'<dataValidation type="list" allowBlank="1" showErrorMessage="1" '
              f'sqref="{column_letters(col)}2:{column_letters(col)}{max(len(table), 2)}">'
              f'<formula1>{escape(chr(34) + ",".join(values) + chr(34))}</formula1></dataValidation>'
              for col, values in (s.get("choices") or {}).items()]
    last = f"{column_letters(max(len(header), 1) - 1)}{len(table)}"
    return (f'<worksheet {ns}><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
            'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
            + (f"<cols>{widths}</cols>" if widths else "") + f"<sheetData>{''.join(body)}</sheetData>"
            + f'<autoFilter ref="A1:{last}"/>'
            + (f'<dataValidations count="{len(checks)}">{"".join(checks)}</dataValidations>' if checks else "")
            + "</worksheet>")

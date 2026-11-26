"""Small dependency-free XLSX writer for Pandas report sheets.

Pandas supplies the report DataFrames. This module writes the minimal Office
Open XML package with the Python standard library so no Excel engine is needed.
"""

from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
import math
import numbers
import re
from typing import Mapping
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import pandas as pd


_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_CONTENT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
ET.register_namespace("", _MAIN_NS)
ET.register_namespace("r", _REL_NS)


def _column_name(number: int) -> str:
    """Convert a one-based column number to its Excel letter name."""
    letters = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _xml_bytes(element: ET.Element) -> bytes:
    return ET.tostring(element, encoding="utf-8", xml_declaration=True)


def _cell_value(cell: ET.Element, value: object) -> None:
    """Append a numeric, boolean, or inline-string cell without formulas."""
    if value is None or value is pd.NA or value is pd.NaT:
        return
    try:
        if pd.isna(value):
            return
    except (TypeError, ValueError):
        pass

    if isinstance(value, (bool, np.bool_)):
        cell.set("t", "b")
        ET.SubElement(cell, f"{{{_MAIN_NS}}}v").text = "1" if value else "0"
    elif isinstance(value, (datetime, pd.Timestamp, np.datetime64)):
        text = pd.Timestamp(value).isoformat(sep=" ")
        cell.set("t", "inlineStr")
        inline = ET.SubElement(cell, f"{{{_MAIN_NS}}}is")
        ET.SubElement(inline, f"{{{_MAIN_NS}}}t").text = text
    elif isinstance(value, date):
        text = value.isoformat()
        cell.set("t", "inlineStr")
        inline = ET.SubElement(cell, f"{{{_MAIN_NS}}}is")
        ET.SubElement(inline, f"{{{_MAIN_NS}}}t").text = text
    elif isinstance(value, (numbers.Number, Decimal)):
        numeric = str(value)
        if isinstance(value, (float, np.floating)) and not math.isfinite(float(value)):
            return
        ET.SubElement(cell, f"{{{_MAIN_NS}}}v").text = numeric
    else:
        cell.set("t", "inlineStr")
        inline = ET.SubElement(cell, f"{{{_MAIN_NS}}}is")
        text_node = ET.SubElement(inline, f"{{{_MAIN_NS}}}t")
        text_node.text = str(value)
        if text_node.text[:1].isspace() or text_node.text[-1:].isspace():
            text_node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def _sheet_xml(frame: pd.DataFrame) -> bytes:
    worksheet = ET.Element(f"{{{_MAIN_NS}}}worksheet")
    sheet_data = ET.SubElement(worksheet, f"{{{_MAIN_NS}}}sheetData")
    for row_number, values in enumerate([list(frame.columns), *frame.itertuples(index=False, name=None)], start=1):
        row = ET.SubElement(sheet_data, f"{{{_MAIN_NS}}}row", r=str(row_number))
        for column_number, value in enumerate(values, start=1):
            cell = ET.SubElement(
                row,
                f"{{{_MAIN_NS}}}c",
                r=f"{_column_name(column_number)}{row_number}",
            )
            _cell_value(cell, value)
    return _xml_bytes(worksheet)


def build_excel_workbook(sheets: Mapping[str, pd.DataFrame]) -> bytes:
    """Return a valid minimal XLSX workbook from named Pandas DataFrames."""
    if not sheets:
        raise ValueError("At least one worksheet is required.")
    safe_sheets: list[tuple[str, pd.DataFrame]] = []
    used_names: set[str] = set()
    for raw_name, frame in sheets.items():
        if not isinstance(frame, pd.DataFrame):
            raise TypeError("Every worksheet value must be a Pandas DataFrame.")
        name = re.sub(r"[\\/*?:\[\]]", "_", str(raw_name)).strip("'")[:31] or "Sheet"
        candidate = name
        suffix = 1
        while candidate.casefold() in used_names:
            ending = f"_{suffix}"
            candidate = f"{name[:31 - len(ending)]}{ending}"
            suffix += 1
        used_names.add(candidate.casefold())
        safe_sheets.append((candidate, frame))

    content_types = ET.Element(f"{{{_CONTENT_NS}}}Types")
    ET.SubElement(content_types, f"{{{_CONTENT_NS}}}Default", Extension="rels", ContentType="application/vnd.openxmlformats-package.relationships+xml")
    ET.SubElement(content_types, f"{{{_CONTENT_NS}}}Default", Extension="xml", ContentType="application/xml")
    ET.SubElement(content_types, f"{{{_CONTENT_NS}}}Override", PartName="/xl/workbook.xml", ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml")
    for index, _ in enumerate(safe_sheets, start=1):
        ET.SubElement(content_types, f"{{{_CONTENT_NS}}}Override", PartName=f"/xl/worksheets/sheet{index}.xml", ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")

    root_rels = ET.Element(f"{{{_PKG_REL_NS}}}Relationships")
    ET.SubElement(root_rels, f"{{{_PKG_REL_NS}}}Relationship", Id="rId1", Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument", Target="xl/workbook.xml")

    workbook = ET.Element(f"{{{_MAIN_NS}}}workbook")
    book_sheets = ET.SubElement(workbook, f"{{{_MAIN_NS}}}sheets")
    workbook_rels = ET.Element(f"{{{_PKG_REL_NS}}}Relationships")
    for index, (name, _) in enumerate(safe_sheets, start=1):
        ET.SubElement(book_sheets, f"{{{_MAIN_NS}}}sheet", name=name, sheetId=str(index), **{f"{{{_REL_NS}}}id": f"rId{index}"})
        ET.SubElement(workbook_rels, f"{{{_PKG_REL_NS}}}Relationship", Id=f"rId{index}", Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet", Target=f"worksheets/sheet{index}.xml")

    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _xml_bytes(content_types))
        archive.writestr("_rels/.rels", _xml_bytes(root_rels))
        archive.writestr("xl/workbook.xml", _xml_bytes(workbook))
        archive.writestr("xl/_rels/workbook.xml.rels", _xml_bytes(workbook_rels))
        for index, (_, frame) in enumerate(safe_sheets, start=1):
            archive.writestr(f"xl/worksheets/sheet{index}.xml", _sheet_xml(frame))
    return output.getvalue()

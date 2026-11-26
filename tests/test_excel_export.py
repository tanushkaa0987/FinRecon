"""Tests for the dependency-free Pandas-to-XLSX report writer."""

from datetime import date
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET

import pandas as pd
import pytest

from finrecon.excel_export import build_excel_workbook


MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def test_workbook_contains_named_sheets_headers_and_values() -> None:
    workbook = build_excel_workbook(
        {
            "Transaction Details": pd.DataFrame(
                [{"reference": "REF-1", "amount_inr": 125.5, "date": date(2025, 1, 2)}]
            ),
            "Summary": pd.DataFrame([{"metric": "matched", "value": 1}]),
        }
    )

    with ZipFile(BytesIO(workbook)) as archive:
        names = ET.fromstring(archive.read("xl/workbook.xml"))
        sheets = [node.attrib["name"] for node in names.findall(f".//{{{MAIN_NS}}}sheet")]
        assert sheets == ["Transaction Details", "Summary"]
        assert "xl/worksheets/sheet1.xml" in archive.namelist()
        sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        text_values = [node.text for node in sheet.findall(f".//{{{MAIN_NS}}}t")]
        numeric_values = [node.text for node in sheet.findall(f".//{{{MAIN_NS}}}v")]

    assert text_values[:3] == ["reference", "amount_inr", "date"]
    assert "REF-1" in text_values
    assert "2025-01-02" in text_values
    assert "125.5" in numeric_values


def test_workbook_treats_formula_like_values_as_plain_text() -> None:
    workbook = build_excel_workbook({"Sheet": pd.DataFrame({"value": ["=1+1"]})})

    with ZipFile(BytesIO(workbook)) as archive:
        sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))

    assert sheet.find(f".//{{{MAIN_NS}}}f") is None
    assert [node.text for node in sheet.findall(f".//{{{MAIN_NS}}}t")] == ["value", "=1+1"]


def test_workbook_rejects_no_sheets_and_non_dataframe_values() -> None:
    with pytest.raises(ValueError):
        build_excel_workbook({})
    with pytest.raises(TypeError):
        build_excel_workbook({"Transactions": "not a dataframe"})

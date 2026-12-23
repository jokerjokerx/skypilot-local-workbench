"""Independent comparison oracle: stdlib ZIP/XML + Decimal, not the .NET engine."""
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
from sys import argv
from zipfile import ZipFile
import json
import posixpath
import xml.etree.ElementTree as ET

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
D = lambda name: f"{{{NS}}}{name}"

root = Path(argv[1])
before_path, after_path = [root / f"{label}.xlsx" for label in ("before", "after")]
observed = json.loads((root / "comparison.json").read_text())
with localcontext() as context:
    context.prec = 96

    def rows(source):
        with ZipFile(source) as zip_file:
            book = ET.fromstring(zip_file.read("xl/workbook.xml"))
            sheet, = tuple(book.find(D("sheets")))
            relationships = ET.fromstring(zip_file.read("xl/_rels/workbook.xml.rels"))
            id = sheet.get(f"{{{REL}}}id")
            path, = [rel.get("Target") for rel in relationships.findall(f"{{{PKG}}}Relationship") if rel.get("Id") == id]
            target = path.lstrip("/") if path.startswith("/") else posixpath.normpath(posixpath.join("xl", path))
            ws = ET.fromstring(zip_file.read(target))
            records = defaultdict(list)
            hidden = 0
            for row in ws.find(D("sheetData")):
                index = int(row.get("r"))
                if index == 1:
                    continue
                cells = {c.get("r")[0]: c for c in row}
                key = tuple(cells[letter].findtext(f"{D('is')}/{D('t')}") for letter in "ABC")
                amount = cells.get("D")
                value, state = None, "Missing"
                if amount is not None:
                    if amount.find(D("f")) is not None:
                        state = "FormulaUnknown"
                    else:
                        state, value = "Known", Decimal(amount.findtext(D("v")))
                records[key].append((index, value, state))
                hidden += row.get("hidden", "0") in ("1", "true")
            return records, sheet.get("name"), hidden

    def text(value):
        if value is None:
            return None
        if value == 0:
            return "0"
        s = format(value, "f")
        return s.rstrip("0").rstrip(".") if "." in s else s

    def verify_side(calc, result):
        payload = [(row["sourceRow"], row["exactQuantity"], row["quantityState"]) for row in result]
        assert payload == [(index, text(value), state) for index, value, state in calc]

    def digest(p):
        return sha256(p.read_bytes()).hexdigest().upper()

    expected_before, before_sheet, before_hidden = rows(before_path)
    expected_after, after_sheet, after_hidden = rows(after_path)
    assert observed["before"]["sourceSha256"] == digest(before_path) == argv[2].upper()
    assert observed["after"]["sourceSha256"] == digest(after_path) == argv[3].upper()
    counts = Counter()
    want = sorted(expected_before.keys() | expected_after.keys(), key=lambda k: tuple(c.encode("utf-16-be") for c in k))
    actual = [tuple(x["key"][k] for k in ("warehouse", "product", "unit")) for x in observed["items"]]
    assert want == actual
    assert observed["before"]["sheetName"] == before_sheet and observed["after"]["sheetName"] == after_sheet
    assert observed["before"]["hiddenRows"] == before_hidden and observed["after"]["hiddenRows"] == after_hidden
    for key, result in zip(want, observed["items"]):
        left, right = expected_before[key], expected_after[key]
        presence = "Both" if left and right else "Removed" if left else "Added"
        reasons = []
        for side, label in ((left, "Before"), (right, "After")):
            if len(side) > 1:
                reasons.append("Duplicate" + label)
        for side, label in ((left, "Before"), (right, "After")):
            if any(r[1] is None for r in side):
                reasons.append("Unknown" + label)
        quantity_delta = None
        if reasons:
            outcome = "NeedsReview"
        elif presence == "Both":
            quantity_delta = right[0][1] - left[0][1]
            outcome = "Unchanged" if quantity_delta == 0 else "Changed"
        else:
            outcome = presence
        assert result["presence"] == presence and result["outcome"] == outcome, (key, result)
        assert result["exactDelta"] == text(quantity_delta), (key, result, quantity_delta)
        assert result["reasons"] == reasons, (key, result, reasons)
        verify_side(left, result["before"])
        verify_side(right, result["after"])
        counts[outcome[0].lower() + outcome[1:]] += 1
        if presence != "Both":
            counts["structurally" + presence] += 1
    assert observed["counts"].pop("keys") == len(want)
    assert all(v == counts[k] for k, v in observed["counts"].items())
    print(f"PASS independent XML/Decimal oracle verified all {len(want)} exact keys and both SHA256 inputs")
    print("Counts:", dict(sorted(counts.items())))
    large = next(x for x in observed["items"] if x["key"]["product"] == "极小差")
    print("Extreme exact delta:", large["exactDelta"])

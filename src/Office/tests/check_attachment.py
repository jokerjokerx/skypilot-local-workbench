"""Independent synthetic check, using openpyxl and stdlib ZIP/XML (not producer SDK)."""
import hashlib
import pathlib
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile
from openpyxl import load_workbook

root = pathlib.Path(sys.argv[1])
expected_sha = sys.argv[2].lower()
src, output = root / "input.xlsx", root / "exported.xlsx"
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
assert sha(src) == expected_sha
source = load_workbook(src, read_only=False, data_only=False)
assert source["隐藏库存"].sheet_state == "hidden"
assert source["非常隐藏库存"].sheet_state == "veryHidden"
main = source["库存 主表"]
assert main["D5"].value == "=1+1" and main["D5"].data_type == "f"
assert main.row_dimensions[7].hidden is True
source.close()
with_cache = load_workbook(src, read_only=True, data_only=True)
assert with_cache["库存 主表"]["D5"].value == 999.9
with_cache.close()
w = load_workbook(output, read_only=True, data_only=False)
assert w.sheetnames == ["筛选结果"]
rows = list(w.active.iter_rows())
assert [cell.value for cell in rows[0]] == ["仓库","商品","单位","数量","来源行","异常"]
assert [row[4].value for row in rows[1:]] == [2,3,5,7,8]
assert [row[3].value if row[3].value is not None else "" for row in rows[1:]] == [12.5,-2,"",3,""]
assert [row[2].value for row in rows[1:]] == ["盒","斤","盒","盒","斤"]
assert [row[0].value for row in rows[1:]] == ["深圳"] * 5
assert rows[2][1].value == "=1+1" and rows[2][1].data_type == "s"
assert all(cell.data_type != "f" for row in rows for cell in row)
assert rows[3][5].value == "公式未计算（缓存未采信）"
assert rows[5][5].value == "数量缺失"
w.close()
with ZipFile(output) as archive:
    assert not any("vba" in name.lower() or "external" in name.lower() for name in archive.namelist())
    for member in archive.namelist():
        if member.endswith((".xml", ".rels")): ET.fromstring(archive.read(member))
assert sha(src) == expected_sha
print("PASS independent OpenPyXL and ZIP/XML reopen: 5 filtered rows; hidden row included, hidden sheets excluded; no formula values or formulas emitted; mixed units separate; immutable input")
print("Source SHA256", sha(src))
print("Attachment SHA256", sha(output))

"""Optional interoperability test with installed python-docx; creates one synthetic office document.
No installed desktop app, real user document, remote link resolution or external font is used."""
from pathlib import Path
import argparse
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT

def main(out):
    d=Document()
    d.core_properties.author='Synthetic tester'
    d.core_properties.title='Fictional DOCX regression only'
    d.add_heading('周五交接 📌', 1)
    p=d.add_paragraph('请核对');p.style='Body Text'
    # Adds relationship metadata, never dereferences it.
    rid=p.part.relate_to('https://example.invalid/fictional-meeting',RT.HYPERLINK,is_external=True)
    link=OxmlElement('w:hyperlink');link.set(qn('r:id'),rid);r=OxmlElement('w:r');s=OxmlElement('w:t')
    s.text='演示说明';r.append(s);link.append(r);p._p.append(link)
    t=d.add_table(rows=2,cols=2);t.style='Table Grid'
    for i,row in enumerate([('项目','截止'),('封面','09:45')]):
        for j,text in enumerate(row):t.cell(i,j).text=text
    d.sections[0].header.paragraphs[0].text='OMIT FICTIONAL HEADER'
    d.sections[0].footer.paragraphs[0].text='OMIT FICTIONAL FOOTER'
    with (out/'python-docx-synthetic.docx').open('xb') as f:d.save(f)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('new_or_existing_test_output',type=Path);main(ap.parse_args().new_or_existing_test_output)

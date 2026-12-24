"""Build one fictional PPTX with installed python-pptx; no network/real data/Office app."""
import argparse
from pathlib import Path
from pptx import Presentation
from pptx.util import Inches

def main(folder):
    d=Presentation()
    d.core_properties.author='Synthetic tester'
    d.core_properties.title='Personal work assistant: fictional weekly review'
    plain=d.slides.add_slide(d.slide_layouts[1])
    plain.shapes.title.text='周会简报 📌';plain.placeholders[1].text='不要把备注当正文'
    plain.notes_slide.notes_text_frame.text='Never include speaker notes'
    action=d.slides.add_slide(d.slide_layouts[1])
    action.shapes.title.text='决定与待办';tf=action.placeholders[1].text_frame
    tf.paragraphs[0].text='下周五核对封面';r=tf.add_paragraph().add_run();r.text='查阅排期'
    r.hyperlink.address='https://example.invalid/fictional-schedule'
    hidden=action.shapes.add_textbox(Inches(1),Inches(1), Inches(2), Inches(1))
    hidden.text='Never include hidden shape';hidden._element.nvSpPr.cNvPr.set('hidden','1')
    alt=d.slides.add_slide(d.slide_layouts[1]);alt.shapes.title.text='Never include hidden slide';alt._element.set('show','0')
    order=d.slides._sldIdLst
    second=order[1];order.remove(second);order.insert(0,second)
    with (folder/'python-pptx-synthetic.pptx').open('xb') as f:d.save(f)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('test_output',type=Path);main(p.parse_args().test_output)

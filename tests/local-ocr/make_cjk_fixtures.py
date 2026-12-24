#!/usr/bin/env python3
"""Create five entirely synthetic sample PNGs in a new directory; requires Pillow and Noto Sans CJK.
Test helper only. No network, model downloads, installation, or user screenshots."""
from pathlib import Path
import argparse, hashlib, io
from PIL import Image,ImageDraw,ImageFont

CASES={'sim_card':('chi_sim',['会议交接','周五核对封面','负责人尚未确定','发布时间待定','复核时间 09:45']),
       'sim_holdout':('chi_sim',['设计复核','美术组核对新封面','修改意见写入周报','样稿共有 12 页','下周二整理记录']),
       'tra_card':('chi_tra',['會議交接','週五核對封面','負責人尚未確定','發布時間待定','複核時間 09:45'])}
def make(folder):
    folder.mkdir(parents=True,exist_ok=False)
    for name in [*CASES,'sim_tiny','sim_rotated']:
        lang,lines=CASES.get(name,CASES['sim_card'])
        im=Image.new('RGB',(760,395),'#ffffff')
        f=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',34,index=2 if lang=='chi_sim' else 3)
        pen=ImageDraw.Draw(im)
        for i,line in enumerate(lines):
            pen.text((32,17+68*i),line,fill='#152727',font=f,language='zh-CN' if lang=='chi_sim' else 'zh-TW')
        if name=='sim_rotated':im=im.rotate(90,expand=True)
        if name=='sim_tiny':im=im.resize((165,86),Image.Resampling.LANCZOS)
        buf=io.BytesIO();im.save(buf,'PNG');raw=buf.getvalue()
        (folder/(name+'.png')).write_bytes(raw);print(name,hashlib.sha256(raw).hexdigest())
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('empty_new_directory',type=Path);make(p.parse_args().empty_new_directory)

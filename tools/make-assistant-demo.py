#!/usr/bin/env python3
"""Generate entirely fictional PNG/WAV tutorial inputs; no network, model, microphone or desktop.
For contributors only (Pillow, DejaVu Sans, ffmpeg built with flite). End users use shipped fixtures.
Do not overwrite the provided examples: pass a fresh empty output directory as the only argument.
"""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import argparse, subprocess, wave

def build(out):
    out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()): raise ValueError('choose an empty output directory')
    image=Image.new('RGB',(750,450),'#edf3f3')
    d=ImageDraw.Draw(image);d.rounded_rectangle((24,24,726,426),radius=24,fill='#ffffff')
    face='/usr/share/fonts/truetype/dejavu/DejaVuSans'
    def label(x,y,txt,size,color='#1c3236',bold=False):
        d.text((x,y),txt,font=ImageFont.truetype(face+('-Bold.ttf' if bold else '.ttf'),size),fill=color)
    d.rounded_rectangle((51,51,240,89),radius=15,fill='#d9efe8')
    label(65,58,'FICTIONAL  /  DEMO',17,'#13584a',True)
    label(52,113,'Friday cover review',41,bold=True)
    label(53,186,'Review the cover draft on Friday.',26)
    label(53,245,'Owner: not assigned',25)
    label(53,293,'Release date: not confirmed',25)
    d.line((53,362,694,362),fill='#d5e4e3',width=2)
    label(53,376,'SkyPilot  /  synthetic handoff card',19,'#47636a')
    image.save(out/'cover-handoff.png','PNG',optimize=False)
    speech='Please review the cover draft on Friday. The owner and release date are not confirmed.'
    pcm=subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-f','lavfi','-i',
                       'flite=voice=slt:text='+speech,'-ac','1','-ar','16000','-t','14','-f','s16le','pipe:1'],
                       capture_output=True,check=True).stdout
    if not (16000 < len(pcm) <= 16000*2*15): raise ValueError('invalid synthetic audio')
    with wave.open(str(out/'voice-note.wav'),'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(pcm)
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('out',type=Path);build(a.parse_args().out)

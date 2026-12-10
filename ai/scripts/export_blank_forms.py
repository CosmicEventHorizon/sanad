#!/usr/bin/env python3
"""Clear specimen answers while preserving original vector artwork and pink paper."""
import argparse
from pathlib import Path
import re

import fitz

ROOT=Path(__file__).resolve().parents[2]
NAMES=['01-pregnancy-postpartum-monitoring','02-identification-and-history','03-current-pregnancy','04-labor-and-delivery','05-early-postpartum-mother','06-early-postnatal-newborn','07-late-postpartum-mother','08-late-postnatal-newborn']
PINK=(.97,.74,.8)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,default=Path('/home/anon/Documents/Projects/DayOne-Challenge-PolyAIHackathon/data/organizer/data/Paper Registry/dossiers_specimen_10_patientes.pdf'))
    args=parser.parse_args();output=ROOT/'forms';output.mkdir(exist_ok=True)
    combined=fitz.open()
    for index,name in enumerate(NAMES):
        document=fitz.open(args.source);document.select([index]);page=document[0]
        footer=next(line for line in page.get_text().splitlines() if line.startswith('Document synthétique'))
        stream=page.read_contents().decode('latin1')
        # Each source handwriting glyph explicitly selects the embedded F3 font.
        # Keep its surrounding q/Q transformations balanced.
        stream=re.sub(r'BT\b.*?\bET',lambda m:'' if '/F3' in m[0] else m[0],stream,flags=re.S)
        lines=[];blue=False
        for line in stream.splitlines():
            if line.endswith(' RG'):
                color=list(map(float,line.split()[:3]));blue=color[2]>color[0]+.2
            if blue and line.startswith('n ') and line.endswith(' S'):continue
            lines.append(line)
        contents=page.get_contents();document.update_stream(contents[0],'\n'.join(lines).encode('latin1'))
        for extra in contents[1:]:document.update_stream(extra,b'')
        # Clear only the variable specimen identities, keeping their printed labels.
        for block in page.get_text('rawdict')['blocks']:
            for line in block.get('lines',[]):
                for span in line['spans']:
                    characters=span['chars'];text=''.join(c['c'] for c in characters)
                    for prefix in ('MÈRE — ','Patiente fictive n°'):
                        if text.startswith(prefix):
                            tail=characters[len(prefix):]
                            if tail:
                                box=fitz.Rect(tail[0]['bbox'])
                                for character in tail[1:]:box|=fitz.Rect(character['bbox'])
                                page.add_redact_annot(box,fill=PINK)
        page.apply_redactions(images=0,graphics=0,text=0)
        spans=[s for b in page.get_text('dict')['blocks'] for l in b.get('lines',[]) for s in l['spans']]
        assert all(s['font'].startswith('Helvetica') for s in spans),name
        assert footer in page.get_text(),(name,'Original footer changed')
        assert not any(d.get('color') and d['color'][2]>d['color'][0]+.2 for d in page.get_drawings()),name
        pixel=page.get_pixmap(clip=fitz.Rect(5,5,6,6),colorspace=fitz.csRGB,alpha=False).samples[:3]
        assert pixel[0]>230 and 175<pixel[1]<205 and 190<pixel[2]<220,(name,pixel)
        target=output/(name+'.pdf');temporary=target.with_suffix('.tmp.pdf')
        document.save(temporary,garbage=4,deflate=True);temporary.replace(target)
        combined.insert_pdf(document);document.close()
        print(name+': pink original layout, empty fields/checkboxes, original footer retained')
    temporary=output/'all-blank-forms.tmp.pdf'
    combined.save(temporary,garbage=4,deflate=True);temporary.replace(output/'all-blank-forms.pdf')
    proof=ROOT/'ai/runs/blank_print_forms';proof.mkdir(parents=True,exist_ok=True)
    from PIL import Image,ImageDraw
    sheet=Image.new('RGB',(1200,900),'#dddddd')
    for index,page in enumerate(combined):
        pix=page.get_pixmap(matrix=fitz.Matrix(.5,.5),alpha=False)
        picture=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
        picture.thumbnail((290,420));x=(index%4)*300;y=(index//4)*450
        sheet.paste(picture,(x,y+24));ImageDraw.Draw(sheet).text((x+8,y+5),f'Form {index+1}',fill='black')
    sheet.save(proof/'pink-originals-proof.png');combined.close()

if __name__=='__main__':main()

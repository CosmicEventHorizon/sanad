#!/usr/bin/env python3
"""Labeled camera pages processed by the actual orientation/registration stack.

Known capture matrices transport labels only. Inference must estimate its own
registration, so failures cannot be hidden with an oracle inverse transform.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
import cv2
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from fontTools.ttLib import TTFont
import yaml

from benchmark_document_orientation import DocumentOrientation
from document_standardization import register_from_template,transform_points
from prepare_robust_form1_crops import SOURCE,font_split,random_label,BASE_FONTS,EXTRA_FONTS

ROOT=Path(__file__).resolve().parents[2]
W,H=1654,2339


def rectangle(box):
    a,b,c,d=box
    return np.float32([[a*W,b*H],[c*W,b*H],[c*W,d*H],[a*W,d*H]])


def blank_template():
    """Clear the specimen's known answers for synthesis, never for inference.

    Inpainting chromatic stroke centers leaves dark/antialiased letter edges.
    The writable areas contain no printed content, so restore their paper tone
    directly. Keep the printed labels, rules, and checkbox outlines intact.
    """
    image=cv2.imread(str(ROOT/'app/src/main/assets/forms/pregnancy_monitoring/registration_template.jpg'))
    b,g,r=cv2.split(image.astype(np.int16))
    mask=(((b-r)>18)&((b-g)>7)).astype(np.uint8)*255
    mask=cv2.dilate(mask,np.ones((3,3),np.uint8))
    clean=cv2.inpaint(image,mask,4,cv2.INPAINT_TELEA)
    layout=json.loads((SOURCE/'forms/01_pregnancy_postpartum_monitoring/field_layout.json').read_text())
    for field in layout:
        box=field.get('box') if field['key'] in {'record_code','region','province','health_facility_name'} else field.get('note_box') if field['key']=='health_facility_type' else None
        if box is None: continue
        x1,y1,x2,y2=np.rint(np.float64(box)*[W,H,W,H]).astype(int)
        region=image[y1:y2,x1:x2]
        paper=np.median(region.reshape(-1,3),axis=0).astype(np.uint8)
        clean[max(0,y1-2):min(H,y2+2),max(0,x1-2):min(W,x2+2)]=paper
    return clean


def quarter_turn(image,matrix,quarter):
    for _ in range(quarter%4):
        width=image.shape[1]
        image=np.ascontiguousarray(np.rot90(image))
        matrix=np.float64([[0,1,0],[-1,0,width-1],[0,0,1]])@matrix
    return image,matrix


def capture(page,rng,partial=False,camera_grid_probability=0.):
    corners=np.float32([[0,0],[W-1,0],[W-1,H-1],[0,H-1]])
    target=np.float32([[W*.12,H*.09],[W*.88,H*.08],[W*.9,H*.91],[W*.1,H*.9]])
    target+=rng.uniform(-1,1,(4,2)).astype(np.float32)*np.float32([W*.07,H*.06])
    matrix=cv2.getPerspectiveTransform(corners,target)
    angle=float(rng.uniform(-15,15))
    rot=np.vstack([cv2.getRotationMatrix2D((W/2,H/2),angle,1.),[0,0,1]])
    matrix=rot@matrix
    image=cv2.warpPerspective(page,matrix,(W,H),borderValue=(0,0,0))
    mask=cv2.warpPerspective(np.full((H,W),255,np.uint8),matrix,(W,H))
    background=np.full_like(image,rng.integers(45,185,3),dtype=np.uint8)
    image=np.where(mask[:,:,None]>128,image,background)
    yy,xx=np.mgrid[0:H,0:W].astype(np.float32)
    illumination=.95+rng.uniform(-.3,.3)*(xx/W-.5)
    if rng.random()<.8:
        shadow=np.exp(-((xx-rng.uniform(0,W))/(W*.45))**2-((yy-rng.uniform(0,H))/(H*.45))**2)
        illumination*=1-rng.uniform(.15,.45)*shadow
    image=np.clip(image.astype(np.float32)*illumination[:,:,None]*rng.uniform(.92,1.08,3),0,255).astype(np.uint8)
    if camera_grid_probability and rng.random()<camera_grid_probability:
        from camera_grid_augmentation import camera_grid
        image=camera_grid(image,rng)
    if partial:
        x1,y1=int(W*rng.uniform(.05,.18)),int(H*rng.uniform(.08,.2))
        x2,y2=int(W*rng.uniform(.83,.98)),int(H*rng.uniform(.75,.95))
        image=image[y1:y2,x1:x2]
        matrix=np.float64([[1,0,-x1],[0,1,-y1],[0,0,1]])@matrix
    quarter=int(rng.integers(0,4)); image,matrix=quarter_turn(image,matrix,quarter)
    if rng.random()<.5:
        image=cv2.GaussianBlur(image,(3,3),float(rng.uniform(.25,.8)))
    ok,encoded=cv2.imencode('.jpg',image,[cv2.IMWRITE_JPEG_QUALITY,int(rng.integers(55,95))])
    return (cv2.imdecode(encoded,cv2.IMREAD_COLOR) if ok else image),matrix,quarter


def render_page(template,font_path,index,split,rng,layout,anchors,novel_text=False,complete_evaluation=False,real_rows=None,real_fraction=.85,source_provenance=None):
    page=Image.fromarray(cv2.cvtColor(template,cv2.COLOR_BGR2RGB))
    with TTFont(font_path,lazy=True) as face:
        supported=set(face.getBestCmap())
    handwriting=[]; fields={}
    text_fields=['record_code','region','province','health_facility_name','patient_full_name','other_risk_factor']
    if complete_evaluation: text_fields.append('health_facility_type')
    for k,field in enumerate(text_fields):
        omission=.75 if field=='health_facility_type' else .65 if field=='other_risk_factor' else .1
        if rng.random() < omission:
            continue
        real=None
        if real_rows and rng.random()<real_fraction:
            from real_handwriting_form_patches import word_patch
            real=word_patch(real_rows,rng,field=field)
        if real is None:
            for attempt in range(100):
                if novel_text:
                    from prepare_broad_form1_curriculum import label_for
                    _,label=label_for(rng,k)
                else:
                    _,label=random_label(rng,index*6+k,split)
                if all(ord(char) in supported for char in label): break
            else: raise ValueError(f'No fully renderable label for {font_path} / {field}')
        else:
            patch,label,provenance=real
            if source_provenance is not None: source_provenance[field]=provenance
        if field=='patient_full_name':
            box=[.281,.440,.720,.465]
        elif field=='health_facility_type':
            box=layout[field]['note_box']
        else:
            box=layout[field]['box']
        x1,y1,x2,y2=[round(v*s) for v,s in zip(box,[W,H,W,H])]
        if real is None:
            font=ImageFont.truetype(str(font_path),max(18,round((y2-y1)*rng.uniform(.85,1.2))))
            bounds=font.getbbox(label)
            patch=Image.new('RGBA',(bounds[2]-bounds[0]+8,bounds[3]-bounds[1]+8))
            ink=[(18,41,120,255),(25,25,30,255),(16,65,160,255)][int(rng.integers(0,3))]
            ImageDraw.Draw(patch).text((4-bounds[0],4-bounds[1]),label,font=font,fill=ink)
        patch=patch.rotate(float(rng.uniform(-2.5,2.5)),Image.Resampling.BICUBIC,expand=True)
        scale=min(1.,(x2-x1-8)/patch.width,(y2-y1-2)/patch.height)
        patch=patch.resize((max(1,round(patch.width*scale)),max(1,round(patch.height*scale))),Image.Resampling.LANCZOS)
        px=x1+int(rng.uniform(0,max(1,(x2-x1-patch.width)*.35))); py=y1+(y2-y1-patch.height)//2
        page.paste(patch,(px,py),patch)
        glyph=patch.getchannel('A').getbbox()
        gx1,gy1,gx2,gy2=glyph
        points=np.float32([[px+gx1,py+gy1],[px+gx2,py+gy1],[px+gx2,py+gy2],[px+gx1,py+gy2]])
        handwriting.append((field,points,label)); fields[field]=label
    # Vary checkbox choices too; the sanitized template contains no blue marks.
    draw=ImageDraw.Draw(page)
    checkbox_truth={}
    for field in ['high_risk_pregnancy','health_facility_type','coverage_mode','risk_factors']:
        item=layout[field]
        boxes=[item['box']] if field=='high_risk_pregnancy' else [o['box'] for o in item.get('options',[])]
        single_index=int(rng.integers(0,len(boxes)+1)) if complete_evaluation and field in {'health_facility_type','coverage_mode'} else None
        selected=[]
        for option_index,box in enumerate(boxes):
            checked=(option_index==single_index) if single_index is not None else rng.random()<.28
            if checked:
                x1,y1,x2,y2=[round(v*s) for v,s in zip(box,[W,H,W,H])]
                draw.line([(x1+3,(y1+y2)//2),((x1+x2)//2,y2-3),(x2-2,y1+2)],fill=(18,41,120),width=3)
                if field!='high_risk_pregnancy':
                    value=item['options'][option_index]['value'].lower()
                    selected.append('cardiopathy' if value=='heart_disease' else value)
        if field=='high_risk_pregnancy': value=str(checked).lower()
        elif field=='health_facility_type' and field in fields: value='other'
        else: value=','.join(selected)
        checkbox_truth[field]={'value':value,'boxes':boxes}
    return cv2.cvtColor(np.asarray(page),cv2.COLOR_RGB2BGR),handwriting,fields,checkbox_truth


def obb_line(class_id,points):
    rect=cv2.minAreaRect(np.float32(points)); ordered=cv2.boxPoints(rect)/np.float32([W,H])
    return str(class_id)+' '+' '.join(f'{value:.8f}' for value in ordered.reshape(-1))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--pages',type=int,default=190)
    parser.add_argument('--output',type=Path,default=ROOT/'dataset/prepared/camera_form1_v2')
    parser.add_argument('--font-families',nargs='+')
    parser.add_argument('--force-train-split',action='store_true')
    parser.add_argument('--split-override',choices=['train','val','test'])
    parser.add_argument('--start-index',type=int,default=0)
    parser.add_argument('--novel-text',action='store_true')
    parser.add_argument('--complete-evaluation',action='store_true',help='Record blank/checkbox truth and test facility Other handwriting with valid single choices.')
    parser.add_argument('--camera-grid-probability',type=float,default=0.)
    parser.add_argument('--real-handwriting-manifests',type=Path,nargs='+')
    parser.add_argument('--real-handwriting-fraction',type=float,default=.85)
    args=parser.parse_args()
    if args.output.exists(): raise SystemExit(f'Refusing to overwrite {args.output}')
    cv2.setNumThreads(2)
    args.output.mkdir(parents=True)
    template=blank_template()
    registration_reference=ROOT/'app/src/main/assets/forms/pregnancy_monitoring/registration_template.jpg'
    registration_template=cv2.imread(str(registration_reference))
    if registration_template is None: raise FileNotFoundError(registration_reference)
    cv2.imwrite(str(args.output/'blank_registration_template.jpg'),template)
    layout={x['key']:x for x in json.loads((SOURCE/'forms/01_pregnancy_postpartum_monitoring/field_layout.json').read_text())}
    anchors=json.loads((ROOT/'app/src/main/assets/forms/pregnancy_monitoring/anchors.json').read_text())['classes']
    orientation=DocumentOrientation(ROOT/'ai/pretrained/document_orientation/orientation.onnx')
    families=args.font_families or sorted(BASE_FONTS+EXTRA_FONTS); records=[]; failures=[]
    real_documents={}; real_documents_used=set()
    if args.real_handwriting_manifests:
        if args.split_override is None: raise ValueError('Real handwriting composites require an explicit split')
        from real_handwriting_form_patches import source_documents
        real_documents=source_documents(args.real_handwriting_manifests,args.split_override)
    for offset in range(args.pages):
        index=args.start_index+offset
        family=families[offset%len(families)]; split=args.split_override or ('train' if args.force_train_split else font_split(family))
        font_folder=(SOURCE/'handwriting_fonts'/family) if family in BASE_FONTS else ROOT/'ai/pretrained/handwriting_fonts'/family
        font_path=next(font_folder.glob('*.ttf'))
        rng=np.random.default_rng(20361130+index)
        source_provenance={}; real_rows=None
        if real_documents:
            document=list(real_documents)[offset%len(real_documents)]
            real_rows=real_documents[document]
        canonical,hands,fields,checkbox_truth=render_page(template,font_path,index,split,rng,layout,anchors,args.novel_text,args.complete_evaluation,
            real_rows,args.real_handwriting_fraction,source_provenance)
        real_documents_used.update(row['source_document'] for row in source_provenance.values())
        record_style='real_gnhk_'+document if real_documents else family
        for partial in [False,True]:
            raw,capture_matrix,quarter=capture(canonical,rng,partial,args.camera_grid_probability)
            name=f'camera_{index:05d}_{"partial" if partial else "full"}'
            raw_path=args.output/'raw'/split/(name+'.jpg'); raw_path.parent.mkdir(parents=True,exist_ok=True)
            cv2.imwrite(str(raw_path),raw,[cv2.IMWRITE_JPEG_QUALITY,92])
            # Train on precisely the serialized camera input that inference
            # will load, using the app's actual registration reference.
            from diagnose_android_pipeline import load_image
            raw=load_image(raw_path)
            predicted,confidence=orientation.predict(raw)
            oriented,oriented_matrix=quarter_turn(raw,capture_matrix,predicted)
            registration=register_from_template(oriented,registration_template,return_matrix=True)
            if registration is None:
                failures.append({'name':name,'split':split,'raw':str(raw_path),'reason':'production registration failed'})
                continue
            standardized,mode,inliers,registration_matrix=registration
            label_matrix=registration_matrix@oriented_matrix
            raw_h,raw_w=raw.shape[:2]
            def fully_visible(points):
                projected=transform_points(points,capture_matrix)
                return bool(np.all(projected[:,0]>=1)&np.all(projected[:,0]<raw_w-1)&np.all(projected[:,1]>=1)&np.all(projected[:,1]<raw_h-1))
            hand_labels=[]; ocr=[]
            for field,points,label in hands:
                if not fully_visible(points): continue
                mapped=transform_points(points,label_matrix)
                if np.all(mapped>=0) and np.all(mapped[:,0]<W) and np.all(mapped[:,1]<H):
                    hand_labels.append(obb_line(0,mapped))
                ocr.append({'field':field,'text':label,'polygon':mapped.tolist(),
                            'consumption':'presence_only' if field=='health_facility_type' else 'ocr',
                            **({'semantic_value':'other'} if field=='health_facility_type' else {})})
            anchor_labels=[]
            for item in anchors:
                points=rectangle(item['canonical_anchor'])
                if fully_visible(points):
                    mapped=transform_points(points,label_matrix)
                    if np.all(mapped>=0) and np.all(mapped[:,0]<W) and np.all(mapped[:,1]<H):
                        anchor_labels.append(obb_line(item['class_id'],mapped))
            for kind,labels in [('handwriting',hand_labels),('anchors',anchor_labels)]:
                image_path=args.output/kind/'images'/split/(name+'.jpg'); image_path.parent.mkdir(parents=True,exist_ok=True)
                if kind=='handwriting':
                    if not cv2.imwrite(str(image_path),standardized,[cv2.IMWRITE_JPEG_QUALITY,92]): raise OSError(image_path)
                else:
                    image_path.hardlink_to(args.output/'handwriting/images'/split/(name+'.jpg'))
                label_path=args.output/kind/'labels'/split/(name+'.txt'); label_path.parent.mkdir(parents=True,exist_ok=True)
                label_path.write_text('\n'.join(labels)+'\n')
            expectations={}
            if args.complete_evaluation:
                for field in ['record_code','region','province','health_facility_name','patient_full_name','other_risk_factor']:
                    box=[.281,.440,.720,.465] if field=='patient_full_name' else layout[field]['box']
                    if fully_visible(rectangle(box)):
                        expectations[field]={'value':fields.get(field,''),'kind':'text'}
                # A visible written value remains expected even if the wider
                # empty field rectangle extends beyond a zoomed capture.
                for item in ocr:
                    if item['consumption']=='ocr': expectations[item['field']]={'value':item['text'],'kind':'text'}
                for field,truth in checkbox_truth.items():
                    if all(fully_visible(rectangle(box)) for box in truth['boxes']):
                        if field=='health_facility_type' and field in fields and not any(item['field']==field for item in ocr): continue
                        expectations[field]={'value':truth['value'],'kind':'checkbox_group' if field!='high_risk_pregnancy' else 'boolean'}
            records.append({'name':name,'split':split,'font':record_style,'partial':partial,'raw':str(raw_path),
                            'fallback_font':family,
                            'real_handwriting_sources':source_provenance,
                            'quarter_ccw':quarter,'orientation_prediction':predicted,'inliers':inliers,'fields':fields,
                            'capture_matrix':capture_matrix.tolist(),
                            'oriented_capture_matrix':oriented_matrix.tolist(),
                            'registration_matrix':registration_matrix.tolist(),
                            'canonical_handwriting':[{'field':field,'polygon':points.tolist(),'text':text}
                                for field,points,text in hands],
                            'anchors':len(anchor_labels),'handwriting':ocr,'transform_for_labels':label_matrix.tolist(),
                            **({'expectations':expectations} if args.complete_evaluation else {})})
        if (offset+1)%10==0: print(f'{offset+1}/{args.pages} page sources',flush=True)
    for kind,names in [('handwriting',{0:'handwriting'}),('anchors',{x['class_id']:x['field_id'] for x in anchors})]:
        config={'path':str((args.output/kind).resolve()),'train':'images/train','val':'images/val','test':'images/test','names':names}
        (args.output/f'{kind}.yaml').write_text(yaml.safe_dump(config,sort_keys=False))
    (args.output/'annotations.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in records))
    report={'raw_pages':args.pages*2,'prepared_pages':len(records),'upstream_failures':failures,
            'blank_reference_version':'paper_restored_fields_v2',
            'identical_detector_images_share_storage':True,
            'camera_grid_probability':args.camera_grid_probability,'template_registration_refinement':True,
            'template_scale_invariant_refinement':True,
            'registration_reference':str(registration_reference),'standardizes_serialized_raw_capture':True,
            'contains_real_handwriting_composites':bool(real_documents),'real_handwriting_original_split':args.split_override if real_documents else None,
            'real_handwriting_source_documents':sorted(real_documents_used),'available_real_handwriting_documents':len(real_documents),
            'real_handwriting_license':'CC-BY-4.0' if real_documents else None,
            'real_handwriting_attribution':'Alex W. C. Lee, Jonathan Chung, Marco Lee: GNHK, ICDAR 2021' if real_documents else None,
            'font_families':families,'force_train_split':args.force_train_split,'source_index_start':args.start_index,
            'split_override':args.split_override,
            'novel_generated_text':args.novel_text,
            'all_rendered_labels_checked_against_font_cmap':True,'complete_evaluation':args.complete_evaluation,
            'registration_success_rate':len(records)/(args.pages*2),'inference_uses_oracle_transform':False,
            'label_method':'tight glyph bounds transformed through simulated capture AND estimated production registration',
            'patient_names_included':True,'form':'Form 1','languages':['en','fr'],'synthetic':True}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__': main()

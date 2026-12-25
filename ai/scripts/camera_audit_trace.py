"""Evaluation-only replay of the updated code and trained assets, with per-form intermediate artifacts."""
from pathlib import Path
import sys,json,time,inspect,gc,hashlib,shutil
ROOT=Path('/home/anon/sanad');sys.path.insert(0,str(ROOT/'ai/scripts'))
import cv2,numpy as np
from PIL import Image,ImageOps,ImageDraw,ImageFont
Image.MAX_IMAGE_PIXELS=150_000_000
import diagnose_android_pipeline as diag
import document_standardization as ds
from dayone_ocr import Classifier,session
from benchmark_document_orientation import DocumentOrientation
from form_configured_ocr import FormConfiguredOCR,arabic_logical_order
import robust_crop_processing as rcp
_original_preprocess=rcp.preprocess_crop
rcp.preprocess_crop=lambda image,mode: image if mode in {"none","raw"} else _original_preprocess(image,mode)

OUT=ROOT/'ai/runs/camera-audit';ASSETS=OUT/'assets'
EXPECTED=['MotherHistory']
ACTIVE={}

def log(**data):print(json.dumps(data,ensure_ascii=False),flush=True)
def android_load(path,max_side=4096):
    with Image.open(path) as image:
        width,height=image.size;orientation=image.getexif().get(274,1)
    sample=1
    while max(width,height)//sample>max_side:sample*=2
    flag={1:cv2.IMREAD_COLOR,2:cv2.IMREAD_REDUCED_COLOR_2,4:cv2.IMREAD_REDUCED_COLOR_4,8:cv2.IMREAD_REDUCED_COLOR_8}[sample]
    image=cv2.imread(str(path),flag|cv2.IMREAD_IGNORE_ORIENTATION)
    if orientation==2:image=cv2.flip(image,1)
    elif orientation==3:image=cv2.rotate(image,cv2.ROTATE_180)
    elif orientation==4:image=cv2.flip(image,0)
    elif orientation==5:image=cv2.transpose(image)
    elif orientation==6:image=cv2.rotate(image,cv2.ROTATE_90_CLOCKWISE)
    elif orientation==7:image=cv2.flip(cv2.transpose(image),-1)
    elif orientation==8:image=cv2.rotate(image,cv2.ROTATE_90_COUNTERCLOCKWISE)
    return image
diag.load_image=android_load
def compact_sheet(path,title,rows):
    width=1400;tile_h=145;sheet=Image.new('RGB',(width,50+tile_h*((len(rows)+1)//2)),'white');draw=ImageDraw.Draw(sheet)
    font=ImageFont.load_default(size=15);draw.text((10,10),title,fill='black',font=font)
    for i,row in enumerate(rows):
        x=i%2*700;y=50+i//2*tile_h
        draw.text((x+8,y+4),row['field_id'][:85],fill='black',font=font)
        im=Image.open(row['crop_path']).convert('RGB');im.thumbnail((680,82));sheet.paste(im,(x+8,y+27))
        draw.text((x+8,y+115),str(row.get('value',''))[:95],fill='black',font=font)
    sheet.save(path)
diag.make_contact_sheet=compact_sheet

original_register=ds.register_from_template
def traced_register(image,template,return_geometry=False):
    tick=time.time();result=original_register(image,template,return_matrix=True,return_geometry=True)
    ACTIVE['registration']={'seconds':time.time()-tick,'success':result is not None}
    if result is not None:
        h,w=image.shape[:2];corners=np.float32([[0,0],[w-1,0],[w-1,h-1],[0,h-1]])
        mapped=ds.transform_points(corners,result[3]);height,width=result[0].shape[:2]
        kept=bool(np.all(mapped>=-.01) and np.all(mapped[:,0]<=width-1+.01) and np.all(mapped[:,1]<=height-1+.01))
        assert kept,'Visible source corners were clipped'
        ACTIVE['registration'].update(inliers=result[2],matrix=result[3].tolist(),canonical_offset=list(result[4]),output_width=width,output_height=height,source_corners=mapped.tolist(),all_source_corners_retained=kept)
        return result[:3]+((result[4],) if return_geometry else ())
    return None
diag.register_from_template=traced_register

class TracedOCR(FormConfiguredOCR):
    def __init__(self,assets,form,folder):
        super().__init__(assets,form);self.pack=ASSETS/'models/dayone';self.folder=folder
        self.pp=diag.PpOcrV6(assets);self.pp_directory=None;self.calls=0;self.reader_calls=[]
    def close(self):
        if hasattr(self,'pp'):self.pp.sessions.clear()
        self.pp_directory=None
        super().close()
    def ctc_read(self,crop,language,numeric=False,directory_override=None):
        # Use the production-parity reader, including schema-constrained numeric
        # alternatives. Instrumentation must not override the inference algorithm.
        return super().ctc_read(crop,language,numeric,directory_override)
    def prepare_fields(self,image,anchors,matches,padding):
        self.folder.mkdir(parents=True,exist_ok=True)
        cv2.imwrite(str(self.folder/'02_standardized.jpg'),image,[cv2.IMWRITE_JPEG_QUALITY,94])
        actual={}
        for anchor in anchors:
            key=anchor['field_id']
            if key in matches and anchor['field_type'] in {'text','number','numeric'}:
                crop,_=diag.rectify_detection(image,matches[key],padding)
                p=self.folder/'ocr_crops'/f'{anchor["class_id"]:03d}_{key}.png';p.parent.mkdir(exist_ok=True);cv2.imwrite(str(p),crop)
                actual[key]=dict(box=matches[key].__dict__,crop=str(p.relative_to(self.folder)))
        (self.folder/'upstream.json').write_text(json.dumps(dict(registration=ACTIVE.get('registration'),assignments=actual),indent=2))
        log(form=self.folder.name,stage='cropping_complete',matched_text=len(actual),registration=ACTIVE.get('registration'))
        super().prepare_fields(image,anchors,matches,padding)
    def recognize(self,crop,route,**kwargs):
        tick=time.time();result=super().recognize(crop,route,**kwargs);self.calls+=1
        return self.trace_read(crop,route,dict(field_id=self._retry_field),tick,result)
    def recognize_for_field(self,crop,route,anchor):
        tick=time.time();result=super().recognize_for_field(crop,route,anchor);self.calls+=1
        return self.trace_read(crop,route,anchor,tick,result)
    def recognize_latin_handwriting(self,crop,anchor):
        tick=time.time();result=super().recognize_latin_handwriting(crop,anchor)
        return self.trace_read(crop,'latin_handwriting',anchor,tick,result)
    def trace_read(self,crop,route,anchor,tick,result):
        key=anchor['field_id'];directory=self.assets/self.pp_directory if self.pp_directory else self.ctc_directory
        if directory is None:directory=self.pack/route
        name=f'{self.calls:03d}_{key}_{route}'
        pixel_path=self.folder/'reader_inputs'/f'{name}.png';pixel_path.parent.mkdir(exist_ok=True)
        cv2.imwrite(str(pixel_path),result['ocr_input'])
        crop_path=self.folder/'reader_crops'/f'{name}.png';crop_path.parent.mkdir(exist_ok=True)
        cv2.imwrite(str(crop_path),crop)
        call=dict(field=key,route=route,directory=str(directory),raw=result['text'],confidence=result['confidence'],input=str(pixel_path.relative_to(self.folder)),crop=str(crop_path.relative_to(self.folder)))
        for extra in result.get('extra_reader_calls',[]):
            extra_name=name+'_'+extra['role']
            ep=self.folder/'reader_inputs'/f'{extra_name}.png';cp=self.folder/'reader_crops'/f'{extra_name}.png'
            cv2.imwrite(str(ep),extra['ocr_input']);cv2.imwrite(str(cp),extra['crop'])
            self.reader_calls.append(dict(field=key,route=route,directory=str(directory),role=extra['role'],input=str(ep.relative_to(self.folder)),crop=str(cp.relative_to(self.folder))))
        self.reader_calls.append(call)
        (self.folder/'reader_calls.json').write_text(json.dumps(self.reader_calls,indent=2,ensure_ascii=False))
        log(form=self.folder.name,stage='ocr',field=key,route=route,raw=result['text'],confidence=round(result['confidence'],3),seconds=round(time.time()-tick,2))
        return result

def main():
    cv2.setNumThreads(2)
    inputs=json.loads((OUT/'input-manifest.json').read_text());classes=json.loads((ASSETS/'models/dayone/form_routing.json').read_text())['classes']
    title_classifier=None;orientation=None;classifier=None
    if (ASSETS/'models/form_title_detector.onnx').exists():
        from form_title_classifier import TitleFormClassifier
        title_classifier=TitleFormClassifier(ASSETS)
    else:
        orientation=DocumentOrientation(ASSETS/'models/document_orientation.onnx');classifier=Classifier(ASSETS/'models/dayone/forms.onnx',320)
    routing=[]
    for item,expected in zip(inputs,EXPECTED):
        image=android_load(Path(item['local']),2048)
        if title_classifier is not None:
            evidence=title_classifier.classify(image,OUT/expected/'classification')
            row=dict(image=item['name'],expected=expected,predicted=evidence['form'],classification_confidence=evidence['confidence'],
                     orientation_quarter_ccw=evidence['orientation_quarter_ccw'],orientation_score=evidence['orientation_confidence'],classification=evidence)
        else:
            quarter,score=orientation.predict(image);index,confidence=classifier.predict(np.ascontiguousarray(np.rot90(image,quarter)))
            row=dict(image=item['name'],expected=expected,predicted=classes[index],classification_confidence=confidence,orientation_quarter_ccw=quarter,orientation_score=score)
        routing.append(row);log(stage='classification',**row)
    del orientation,classifier,title_classifier;gc.collect();(OUT/'routing.json').write_text(json.dumps(routing,indent=2))
    reports=[]
    for item,route in zip(inputs,routing):
        expected=route['expected'];form=route['predicted'];folder=OUT/expected;folder.mkdir(exist_ok=True)
        completed=folder/'complete.json'
        if completed.exists():reports.append(json.loads(completed.read_text()));continue
        image_path=Path(item['local']);decoded=android_load(image_path);cv2.imwrite(str(folder/'00_decoded.jpg'),decoded,[cv2.IMWRITE_JPEG_QUALITY,94]);del decoded
        spec=json.loads((ASSETS/f'forms/{form}/spec.json').read_text());anchors=json.loads((ASSETS/spec['anchors']).read_text())['classes']
        anchor_model=session(ASSETS/spec['pipeline']['anchor_detection']['model']);hand_model=session(ASSETS/spec['pipeline']['handwriting_detection']['model'])
        ACTIVE.clear();recognizer=TracedOCR(ASSETS,form,folder);tick=time.time()
        try:
            report=diag.process_form(image_path,folder,anchor_model,hand_model,anchors,spec,recognizer,cv2.imread(str(ASSETS/spec['registration_template'])),diag.CheckboxLinearClassifier(ASSETS/spec['pipeline']['checkbox_recognition']['model']),debug_pages=True)
            # Match Android's template expansion: column indices are printed
            # structure, not OCR targets or answers from the evaluation ledger.
            template=json.loads((ASSETS/spec['template']).read_text())
            fields={f['field_id']:f for f in report['fields']}
            for section in template['sections']:
                for field in section['fields']:
                    if field.get('fixed_value') is not None:
                        fields[field['id']]=dict(field_id=field['id'],type='printed',value=field['fixed_value'],confidence=1.,source='printed_template')
            report['fields']=list(fields.values())
            report.update(form_id=expected,routed_form=form,routing=route,registration=ACTIVE.get('registration'),seconds=time.time()-tick)
            completed.write_text(json.dumps(report,indent=2,ensure_ascii=False));reports.append(report)
            (OUT/'summary.json').write_text(json.dumps(reports,indent=2,ensure_ascii=False))
            log(stage='form_complete',form=expected,routed_form=form,anchors=report['accepted_anchor_count'],hands=report['handwriting_detection_count'],matched_text=report['matched_text_field_count'],seconds=round(report['seconds'],1))
        finally:recognizer.close();del anchor_model,hand_model,recognizer;gc.collect()
    log(stage='complete',forms=len(reports))

if __name__=='__main__':main()

#!/usr/bin/env python3
"""Camera OCR qualification, bounded training, export and independent automated evaluation."""
import argparse,hashlib,json,os,subprocess,time
from pathlib import Path
import yaml

ROOT=Path(__file__).resolve().parents[2]
RUN=ROOT/'ai/runs/camera-recovery-v2'
PYTHON=ROOT/'.venv-paddle/bin/python'

def config(language,output,epochs,pilot=False):
    source=ROOT/('ai/runs/ocr_recovery/latin_v5_pilot/pilot_config.yml' if language=='latin' else 'ai/runs/form_ocr_routing/arabic_pilot_balanced/pilot.yml')
    c=yaml.safe_load(source.read_text());data=RUN/'data'/language
    output.mkdir(parents=True,exist_ok=True)
    def select(filename,n):
        rows=(data/filename).read_text().splitlines()
        return sorted(rows,key=lambda r:hashlib.sha256(r.encode()).hexdigest())[:n]
    train=select('train.txt',4096) if pilot else (data/'train.txt').read_text().splitlines()
    if language=='arabic':
        records={r['path']:r for r in (json.loads(x) for x in (data/'manifest.jsonl').read_text().splitlines())}
        text=[line for line in train if records[line.split('\t')[0]]['task']=='text']
        train += text*2
    evaluation=select('val.txt',256)+select('camera_val.txt',256)
    (output/'train.txt').write_text('\n'.join(train)+'\n');(output/'val.txt').write_text('\n'.join(evaluation)+'\n')
    c['Global'].update(epoch_num=epochs,pretrained_model=str(ROOT/f'ai/pretrained/{language}_ppocrv5/pretrained'),save_model_dir=str(output),save_epoch_step=epochs,eval_batch_step=[0,128],print_batch_step=20,ctc_only_pilot=True,freeze_batch_norm_statistics=True,pipeline_crop_augmentation=True,ocr_preprocessing='raw',d2s_train_image_shape=[3,48,640],max_text_length=80)
    if language=='arabic':c['Global']['pretrained_model']=str(ROOT/'ai/runs/form_ocr_routing/arabic_pilot_balanced/best_accuracy')
    c['Optimizer']['lr'].update(learning_rate=.00003 if pilot else .00002,warmup_epoch=0 if pilot else 1)
    c['Metric'].update(ignore_space=False,is_filter=False)
    for phase in ['Train','Eval']:
        c[phase]['dataset']['data_dir']='/'
        c[phase]['dataset']['label_file_list']=[str(output/('train.txt' if phase=='Train' else 'val.txt'))]
        c[phase]['loader'].update(num_workers=2,batch_size_per_card=32 if phase=='Train' else 16)
        for t in c[phase]['dataset']['transforms']:
            if 'MultiLabelEncode' in t:t['MultiLabelEncode']['max_text_length']=80
            if 'RecResizeImg' in t:t['RecResizeImg'].update(image_shape=[3,48,640],padding=True,eval_mode=False)
            if 'RecConAug' in t:t['RecConAug'].update(prob=0,ext_data_num=0,image_shape=[48,640,3],max_text_length=80)
    c['Train']['sampler'].update(scales=[[640,48]],first_bs=32)
    for h in c['Architecture']['Head']['head_list']:
        if 'NRTRHead' in h:h['NRTRHead']['max_text_length']=80
    c['Global']['character_dict_path']=str(ROOT/('.tools/PaddleOCR/ppocr/utils/dict/ppocrv5_latin_dict.txt' if language=='latin' else 'ai/pretrained/arabic_ppocrv5/arabic_PP-OCRv5_mobile_rec_dict.txt'))
    path=output/'config.yml';path.write_text(yaml.safe_dump(c,sort_keys=False));return path,len(train)

def main():
    p=argparse.ArgumentParser();p.add_argument('--phase',choices=['pilot','long'],required=True);p.add_argument('--language',choices=['latin','arabic'],required=True);p.add_argument('--epochs',type=int,default=25);a=p.parse_args()
    gate=json.loads((RUN/'upstream/gate.json').read_text())
    if not gate['passed']:raise SystemExit('Upstream gate failed; training blocked')
    output=RUN/f'{a.language}_{a.phase}';path,count=config(a.language,output,2 if a.phase=='pilot' else a.epochs,a.phase=='pilot')
    if a.phase=='long':
        qualification=json.loads((RUN/f'{a.language}_pilot/qualification.json').read_text())
        if not qualification.get('passed'):raise SystemExit('Pilot quality gate failed')
        c=yaml.safe_load(path.read_text());c['Global']['pretrained_model']=str(RUN/f'{a.language}_pilot/best_accuracy');path.write_text(yaml.safe_dump(c,sort_keys=False))
    started=time.time();state=dict(status='training',phase=a.phase,language=a.language,epochs=2 if a.phase=='pilot' else a.epochs,samples=count,started_at=started)
    (output/'state.json').write_text(json.dumps(state,indent=2))
    env=dict(os.environ,OMP_NUM_THREADS='2',FLAGS_allocator_strategy='auto_growth',FLAGS_use_legacy_linear='1',FLAGS_conv_workspace_size_limit='256')
    def run(cmd,log):
        with (output/log).open('w') as f:subprocess.run([str(v) for v in cmd],cwd=ROOT/'.tools/PaddleOCR',env=env,stdout=f,stderr=subprocess.STDOUT,check=True)
    try:
        run([PYTHON,'-u',ROOT/'ai/scripts/train_paddle_weights_only.py','-c',path],'training.log')
        state['status']='exporting';(output/'state.json').write_text(json.dumps(state,indent=2))
        inference=output/'inference'
        run([PYTHON,'tools/export_model.py','-c',path,'-o',f'Global.pretrained_model={output/"best_accuracy"}',f'Global.save_inference_dir={inference}'],'export.log')
        run([ROOT/'.venv-paddle/bin/paddle2onnx','--model_dir',inference,'--model_filename','inference.json','--params_filename','inference.pdiparams','--save_file',inference/'recognizer.onnx','--opset_version','17','--enable_onnx_checker','True'],'onnx.log')
        c=yaml.safe_load(path.read_text());(inference/'ppocrv6_dict.txt').write_bytes(Path(c['Global']['character_dict_path']).read_bytes())
        (inference/'input_configuration.json').write_text(json.dumps(dict(height=48,width=640,resize_mode='aspect',preprocessing='none',color='BGR')))
        state.update(status='trained_needs_evaluation',elapsed_seconds=time.time()-started,model=str(inference/'recognizer.onnx'))
        (output/'state.json').write_text(json.dumps(state,indent=2))
    except BaseException as error:
        state.update(status='failed',error=repr(error));(output/'state.json').write_text(json.dumps(state,indent=2));raise

if __name__=='__main__':main()

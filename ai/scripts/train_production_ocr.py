#!/usr/bin/env python3
"""Bounded pilots first; only independent validation improvements permit long runs."""
import argparse,hashlib,json,os,subprocess,time
from collections import defaultdict
from pathlib import Path
import cv2
import yaml
from benchmark_mobile_ocr import PaddleDynamicRecognizer, distance
from robust_crop_processing import augment_crop

ROOT=Path(__file__).resolve().parents[2]
RUN=ROOT/'ai/runs/production-completion'
PYTHON=ROOT/'.venv-paddle/bin/python'
SOURCE=ROOT/'ai/runs/camera-recovery-v2/latin_long'

def configure(reader,phase,epochs,output_name=None,pretrained=None,data_directory=None,recolor_probability=0.,evaluation_scale=1.):
    data=data_directory or RUN/'ocr_data'/reader;output=RUN/'ocr_training'/(output_name or f'{reader}_{phase}')
    output.mkdir(parents=True,exist_ok=False)
    c=yaml.safe_load((SOURCE/'config.yml').read_text())
    rows=(data/'train.txt').read_text().splitlines()
    if phase=='pilot':rows=sorted(rows,key=lambda s:hashlib.sha256(s.encode()).hexdigest())[:8000 if reader=='latin' else 6000]
    (output/'train.txt').write_text('\n'.join(rows)+'\n')
    records=[json.loads(l) for l in (data/'manifest.jsonl').read_text().splitlines()]
    groups=defaultdict(list)
    for r in records:
        if r['split']=='val':groups[r['kind']].append(r)
    selected=[]
    for kind,group in sorted(groups.items()):
        selected+=sorted(group,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:192]
    (output/'val.txt').write_text(''.join(r['path']+'\t'+r['text']+'\n' for r in selected))
    (output/'evaluation.json').write_text(json.dumps(selected,ensure_ascii=False))
    c['Global'].update(epoch_num=epochs,pretrained_model=str(SOURCE/'best_accuracy'),save_model_dir=str(output),save_epoch_step=epochs,
                       eval_batch_step=[0,256],print_batch_step=40,training_ink_view_probability=.3,pipeline_ink_recolor_probability=recolor_probability,evaluation_horizontal_scale=evaluation_scale)
    if phase=='long':c['Global']['pretrained_model']=str(RUN/'ocr_training'/f'{reader}_pilot/best_accuracy')
    if pretrained is not None:c['Global']['pretrained_model']=str(pretrained.with_suffix(''))
    c['Optimizer']['lr'].update(learning_rate=.000015 if phase=='pilot' else .00001,warmup_epoch=0 if phase=='pilot' else 1)
    for stage in ['Train','Eval']:
        c[stage]['dataset']['label_file_list']=[str(output/('train.txt' if stage=='Train' else 'val.txt'))]
        c[stage]['loader']['num_workers']=4 if stage=='Train' else 2
    config=output/'config.yml';config.write_text(yaml.safe_dump(c,sort_keys=False))
    return output,config,len(rows)

def evaluate(output,config,checkpoint):
    from robust_crop_processing import recolor_handwriting
    settings=yaml.safe_load(config.read_text())['Global']
    recolor=settings.get('pipeline_ink_recolor_probability',0)>0
    scale=settings.get('evaluation_horizontal_scale',1.)
    reader=PaddleDynamicRecognizer(checkpoint,config,ROOT/'.tools/PaddleOCR/ppocr/utils/dict/ppocrv5_latin_dict.txt')
    buckets=defaultdict(lambda:dict(samples=0,exact=0,edits=0,characters=0));predictions=[]
    for row in json.loads((output/'evaluation.json').read_text()):
        image=cv2.imread(row['path']);assert image is not None
        for condition in ['raw','camera']+(['ink_camera'] if recolor else []):
            seed=int(hashlib.sha256(row['path'].encode()).hexdigest()[:8],16)
            rng=__import__('numpy').random.default_rng(seed)
            pixels=image if condition=='raw' else augment_crop(recolor_handwriting(image,rng) if condition=='ink_camera' else image,rng,.8)
            if scale!=1:pixels=cv2.resize(pixels,(round(pixels.shape[1]*scale),pixels.shape[0]),interpolation=cv2.INTER_CUBIC)
            text=reader.recognize(pixels);expected=row['text']
            for key in ['overall',row['kind'],condition,row['kind']+'/'+condition]:
                b=buckets[key];b['samples']+=1;b['exact']+=text==expected;b['edits']+=distance(expected,text);b['characters']+=len(expected)
            predictions.append(dict(path=row['path'],expected=expected,predicted=text,kind=row['kind'],condition=condition))
    metrics={k:dict(samples=b['samples'],exact=b['exact']/b['samples'],cer=b['edits']/max(1,b['characters'])) for k,b in buckets.items()}
    return metrics,predictions

def run(command,output,filename):
    env=dict(os.environ,OMP_NUM_THREADS='2',OPENCV_FOR_THREADS_NUM='1',FLAGS_allocator_strategy='auto_growth',FLAGS_use_legacy_linear='1',FLAGS_conv_workspace_size_limit='256')
    with (output/filename).open('w') as f:subprocess.run(['rtk','proxy',*map(str,command)],cwd=ROOT/'.tools/PaddleOCR',env=env,stdout=f,stderr=subprocess.STDOUT,check=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('--reader',choices=['latin','numeric'],required=True);p.add_argument('--phase',choices=['pilot','long'],required=True);p.add_argument('--epochs',type=int)
    p.add_argument('--output-name');p.add_argument('--resume-best',type=Path)
    p.add_argument('--data-directory',type=Path);p.add_argument('--reference-checkpoint',type=Path)
    p.add_argument('--prerequisite-gate',type=Path);p.add_argument('--ink-recolor-probability',type=float,default=0.)
    p.add_argument('--minimum-french-improvement',type=float,default=0.)
    p.add_argument('--evaluation-horizontal-scale',type=float,default=1.);p.add_argument('--minimum-genuine-digit-improvement',type=float,default=0.);a=p.parse_args()
    if not 0<=a.ink_recolor_probability<=1:raise SystemExit('Invalid recolouring probability')
    if not .5<=a.evaluation_horizontal_scale<=2.5:raise SystemExit('Invalid evaluation scale')
    if a.output_name is not None and (not a.output_name.replace('_','').isalnum()):raise SystemExit('Invalid output name')
    assert os.environ.get('SANAD_ARCH_ONLY')=='1'
    cv2.setNumThreads(1)
    if a.phase=='long':
        gate=json.loads((a.prerequisite_gate or RUN/'ocr_training'/f'{a.reader}_pilot/qualification.json').read_text())
        if not gate['passed']:raise SystemExit('Pilot failed independent validation; long training blocked')
    output,config,count=configure(a.reader,a.phase,a.epochs or (3 if a.phase=='pilot' else 18),a.output_name,a.resume_best,a.data_directory,a.ink_recolor_probability,a.evaluation_horizontal_scale)
    state=dict(status='baseline_validation',reader=a.reader,phase=a.phase,started_at=time.time(),training_samples=count,drive_testdata_used=False)
    if a.resume_best is not None:state.update(continued_from_best=str(a.resume_best),optimizer_restart=True)
    def save(**updates):state.update(updates);(output/'state.json').write_text(json.dumps(state,indent=2));print(json.dumps(state),flush=True)
    save()
    try:
        reference=a.reference_checkpoint or (SOURCE/'best_accuracy.pdparams' if a.phase=='pilot' else RUN/'ocr_training'/f'{a.reader}_pilot/best_accuracy.pdparams')
        save(reference_checkpoint=str(reference),data_directory=str(a.data_directory or RUN/'ocr_data'/a.reader))
        baseline,_=evaluate(output,config,reference)
        save(status='training',baseline=baseline)
        run([PYTHON,'-u',ROOT/'ai/scripts/train_paddle_weights_only.py','-c',config],output,'training.log')
        save(status='candidate_validation')
        metrics,predictions=evaluate(output,config,output/'best_accuracy.pdparams')
        passed=metrics['overall']['cer']<baseline['overall']['cer'] and metrics['camera']['cer']<=baseline['camera']['cer']+.002
        if 'ink_camera' in metrics:passed=passed and metrics['ink_camera']['cer']<=baseline['ink_camera']['cer']+.002
        for kind in ['organizer','real','real_french','genuine_digit_composite']:
            if kind in metrics:passed=passed and metrics[kind]['cer']<=baseline[kind]['cer']+.01
        if a.minimum_french_improvement>0:
            passed=passed and metrics['real_french']['cer']<=baseline['real_french']['cer']-a.minimum_french_improvement
        if a.minimum_genuine_digit_improvement>0:
            passed=passed and metrics['genuine_digit_composite']['cer']<=baseline['genuine_digit_composite']['cer']-a.minimum_genuine_digit_improvement
        report=dict(passed=passed,baseline=baseline,candidate=metrics,scope='Independent source-document validation; no Drive photos/crops/transcriptions')
        (output/'qualification.json').write_text(json.dumps(report,indent=2));(output/'predictions.json').write_text(json.dumps(predictions,ensure_ascii=False))
        if not passed:save(status='quality_gate_failed');return
        save(status='exporting')
        inference=output/'inference'
        run([PYTHON,'tools/export_model.py','-c',config,'-o',f'Global.pretrained_model={output/"best_accuracy"}',f'Global.save_inference_dir={inference}'],output,'export.log')
        run([ROOT/'.venv-paddle/bin/paddle2onnx','--model_dir',inference,'--model_filename','inference.json','--params_filename','inference.pdiparams','--save_file',inference/'recognizer.onnx','--opset_version','17','--enable_onnx_checker','True'],output,'onnx.log')
        (inference/'ppocrv6_dict.txt').write_bytes((ROOT/'.tools/PaddleOCR/ppocr/utils/dict/ppocrv5_latin_dict.txt').read_bytes())
        (inference/'input_configuration.json').write_text(json.dumps(dict(height=48,width=640,resize_mode='aspect',preprocessing='none',color='BGR')))
        save(status='qualified_needs_pipeline_validation',elapsed_seconds=time.time()-state['started_at'])
    except BaseException as error:save(status='failed',error=repr(error));raise

if __name__=='__main__':
    # All production-recovery Paddle jobs share one GPU training slot. The
    # parent owns the lock through validation/export and the training child.
    import fcntl
    RUN.mkdir(parents=True,exist_ok=True)
    with (RUN/'paddle_training.lock').open('a') as slot:
        print('Waiting for the production Paddle training slot',flush=True)
        fcntl.flock(slot,fcntl.LOCK_EX)
        main()

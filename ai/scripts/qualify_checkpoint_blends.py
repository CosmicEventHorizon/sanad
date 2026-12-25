#!/usr/bin/env python3
"""Bounded checkpoint interpolation; identical architecture and source-only gates."""
import argparse,hashlib,json,os,shutil,time
from pathlib import Path
os.environ.setdefault('FLAGS_allocator_strategy','auto_growth');os.environ.setdefault('FLAGS_conv_workspace_size_limit','256')
import paddle,cv2
from train_production_ocr import ROOT,RUN,PYTHON,configure,evaluate,run

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--left',type=Path,required=True);parser.add_argument('--right',type=Path,required=True);parser.add_argument('--reference',type=Path,required=True);parser.add_argument('--name',required=True);parser.add_argument('--reader',choices=['latin','numeric'],default='latin');parser.add_argument('--data-directory',type=Path);parser.add_argument('--evaluation-horizontal-scale',type=float,default=1.);args=parser.parse_args()
 assert os.environ.get('SANAD_ARCH_ONLY')=='1';cv2.setNumThreads(1)
 for path in [args.left,args.right,args.reference]:assert path.resolve().is_relative_to(ROOT) and path.stat().st_dev==ROOT.stat().st_dev
 if not .5<=args.evaluation_horizontal_scale<=2.5:raise SystemExit('Invalid evaluation scale')
 output,config,_=configure(args.reader,'pilot',1,args.name,args.reference,args.data_directory or RUN/'ocr_data/french_mixed',.6,args.evaluation_horizontal_scale)
 state=dict(status='reference_evaluation',drive_testdata_used=False,trained_epochs=0)
 def save(**kw):state.update(kw);(output/'state.json').write_text(json.dumps(state,indent=2));print(json.dumps(state),flush=True)
 save();baseline,_=evaluate(output,config,args.reference)
 paddle.set_device('cpu');left=paddle.load(str(args.left));right=paddle.load(str(args.right));assert left.keys()==right.keys()
 candidates=[]
 for alpha in [.25,.5,.75]:
  save(status='evaluating_blend',left_weight=alpha)
  destination=output/('blend_'+str(alpha)+'.pdparams')
  mixed={}
  for key in left:
   a=left[key];b=right[key];assert a.shape==b.shape
   mixed[key]=a*alpha+b*(1-alpha) if 'float' in str(a.dtype) else b
  paddle.save(mixed,str(destination));metrics,predictions=evaluate(output,config,destination)
  passed=metrics['overall']['cer']<baseline['overall']['cer'] and all(metrics[c]['cer']<=baseline[c]['cer']+.002 for c in ['camera','ink_camera']) and all(metrics[c]['cer']<=baseline[c]['cer']+.01 for c in ['organizer','real','real_french','genuine_digit_composite'] if c in metrics)
  candidates.append(dict(left_weight=alpha,checkpoint=str(destination),passed=passed,metrics=metrics))
  (output/('predictions_'+str(alpha)+'.json')).write_text(json.dumps(predictions,ensure_ascii=False))
  paddle.set_device('cpu')
 good=[c for c in candidates if c['passed']]
 report=dict(passed=bool(good),baseline=baseline,candidates=candidates,drive_testdata_used=False,source_checkpoints={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [args.left,args.right,args.reference]})
 (output/'qualification.json').write_text(json.dumps(report,indent=2))
 if not good:save(status='quality_gate_failed');return
 best=min(good,key=lambda c:c['metrics']['overall']['cer']);shutil.copy2(best['checkpoint'],output/'best_accuracy.pdparams')
 save(status='exporting',selected=best['left_weight'])
 inference=output/'inference'
 run([PYTHON,'tools/export_model.py','-c',config,'-o',f'Global.pretrained_model={output/"best_accuracy"}',f'Global.save_inference_dir={inference}'],output,'export.log')
 run([ROOT/'.venv-paddle/bin/paddle2onnx','--model_dir',inference,'--model_filename','inference.json','--params_filename','inference.pdiparams','--save_file',inference/'recognizer.onnx','--opset_version','17','--enable_onnx_checker','True'],output,'onnx.log')
 (inference/'ppocrv6_dict.txt').write_bytes((ROOT/'.tools/PaddleOCR/ppocr/utils/dict/ppocrv5_latin_dict.txt').read_bytes())
 (inference/'input_configuration.json').write_text(json.dumps(dict(height=48,width=640,resize_mode='aspect',preprocessing='none',color='BGR')))
 save(status='qualified_needs_pipeline_validation')
if __name__=='__main__':main()

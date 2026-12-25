#!/usr/bin/env python3
"""Bounded French optical-reader adaptation; promotion requires beating the CTC incumbent."""
import collections,copy,hashlib,json,math,os,re,time
from pathlib import Path
import cv2,numpy as np,torch
from torch import nn
from torch.utils.data import Dataset,DataLoader
from export_pylaia_rimes import Optical
from robust_crop_processing import augment_crop,recolor_handwriting
from pylaia_crop_processing import prepare_pylaia_crop
from benchmark_mobile_ocr import PaddleRecognizer,distance
from character_language_model import CharacterLanguageModel
from ctc_prefix_decode import prefix_beam_decode
ROOT=Path(__file__).resolve().parents[2];RUN=ROOT/'ai/runs/production-completion'

def tensor(image):
 image=prepare_pylaia_crop(image);h,w=image.shape[:2];width=min(1024,max(1,math.ceil(128*w/h)));input_width=max(64,math.ceil(width/32)*32)
 a=np.ones((3,128,input_width),np.float32);a[:,:,:width]=cv2.resize(image,(width,128)).transpose(2,0,1)/127.5-1
 return torch.from_numpy(a)

def augmented(row,condition):
 image=cv2.imread(row['path']);seed=int(hashlib.sha256(row['path'].encode()).hexdigest()[:8],16);rng=np.random.default_rng(seed)
 return image if condition=='raw' else augment_crop(recolor_handwriting(image,rng) if condition=='ink_camera' else image,rng,.8)

class Crops(Dataset):
 def __init__(self,rows,vocab):self.rows=rows;self.vocab=vocab
 def __len__(self):return len(self.rows)
 def __getitem__(self,index):
  row=self.rows[index];image=cv2.imread(row['path']);rng=np.random.default_rng(int(np.random.randint(0,2**32-1)))
  if rng.random()<.6:image=recolor_handwriting(image,rng)
  if rng.random()<.7:image=augment_crop(image,rng,float(rng.uniform(.3,1.7)))
  return tensor(image),torch.tensor([self.vocab[c] for c in row['text']],dtype=torch.long)
def collate(items):
 width=max(x.shape[-1] for x,_ in items);pixels=torch.ones((len(items),3,128,width));lengths=[];labels=[]
 for i,(image,target) in enumerate(items):pixels[i,:,:,:image.shape[-1]]=image;lengths.append(image.shape[-1]//8);labels.append(target)
 return pixels,torch.cat(labels),torch.tensor(lengths),torch.tensor([len(y) for _,y in items])
def worker_init(index):cv2.setNumThreads(1);np.random.seed(torch.initial_seed()%2**32)

def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1';torch.set_num_threads(2);cv2.setNumThreads(1);torch.manual_seed(91872);np.random.seed(91872)
 out=RUN/'ocr_training/pylaia_word_pilot';out.mkdir(exist_ok=False);state=dict(status='preparing',drive_testdata_used=False,epochs=3,training_limit=8000,deploys_updates=False)
 def save(**kw):state.update(kw);(out/'state.json').write_text(json.dumps(state,indent=2));print(json.dumps(state),flush=True)
 save();source=RUN/'pylaia_rimes';characters=['']+(source/'ppocrv6_dict.txt').read_text().splitlines()+[' '];vocab={c:i for i,c in enumerate(characters) if c}
 all_rows=[json.loads(l) for l in (RUN/'ocr_data/french_mixed/manifest.jsonl').read_text().splitlines()]
 eligible=[r for r in all_rows if r['kind']!='generated_numeric' and all(c in vocab for c in r['text'])]
 train=sorted([r for r in eligible if r['split']=='train'],key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:8000];groups=collections.defaultdict(list)
 for row in eligible:
  if row['split']=='val':groups[row['kind']].append(row)
 validation=[r for g in groups.values() for r in sorted(g,key=lambda r:hashlib.sha256(r['path'].encode()).hexdigest())[:96]]
 (out/'evaluation.json').write_text(json.dumps(validation,ensure_ascii=False));(out/'training_provenance.json').write_text(json.dumps(dict(training_groups=len({r['group'] for r in train}),training_kinds=dict(collections.Counter(r['kind'] for r in train)),unsupported_rows_excluded=len(all_rows)-len(eligible),rimes_crops_teacher_confirmed=True,rimes_unfiltered_accuracy_not_claimed=True,drive_testdata_used=False),indent=2))
 model=Optical();weights=torch.load(ROOT/'.tools/pylaia-rimes/state_dict.pt',map_location='cpu',weights_only=True);model.load_state_dict({k.removeprefix('model.'):v for k,v in weights.items()});device='cuda' if torch.cuda.is_available() else 'cpu';model.to(device)
 prior=CharacterLanguageModel(json.loads((ROOT/'app/src/main/assets/models/ppocrv5_latin/character_prior.json').read_text()))
 incumbent_dir=RUN/'ocr_training/french_pilot_blends/inference';incumbent=PaddleRecognizer(incumbent_dir/'recognizer.onnx',incumbent_dir/'ppocrv6_dict.txt',threads=2)
 def decode(probabilities,dictionary):
  ids=probabilities.argmax(1);greedy=''.join(dictionary[t] for i,t in enumerate(ids) if t and (i==0 or t!=ids[i-1])).strip();pattern=r'(?<![^\W_])\d+(?:[.,/-]\d+)*(?![^\W_])';numbers=re.findall(pattern,greedy)
  scorer=prior.prefix_scorer(dictionary,.2);accept=lambda prefix:re.findall(pattern,''.join(dictionary[t] for t in prefix).strip())==numbers
  ids,_=prefix_beam_decode(probabilities,8,8,scorer,accept,float(np.log(np.maximum(probabilities.max(1),1e-30)).sum())-4.6)
  return ''.join(dictionary[t] for t in ids).strip() or greedy
 def evaluate(rows,primary=False):
  model.eval();counts=collections.defaultdict(lambda:dict(samples=0,exact=0,edits=0,characters=0));predictions=[]
  for row in rows:
   for condition in ['raw','camera','ink_camera']:
    image=augmented(row,condition)
    if primary:probs=incumbent.probabilities(image);dictionary=incumbent.characters
    else:
     with torch.no_grad():probs=model(tensor(image)[None].to(device))[0].cpu().numpy()
     dictionary=characters
    text=decode(probs,dictionary)
    for key in ['overall',row['kind'],condition]:
     b=counts[key];b['samples']+=1;b['exact']+=text==row['text'];b['edits']+=distance(row['text'],text);b['characters']+=len(row['text'])
    predictions.append(dict(path=row['path'],expected=row['text'],actual=text,kind=row['kind'],condition=condition))
  return {k:dict(**b,cer=b['edits']/max(1,b['characters'])) for k,b in counts.items()},predictions
 save(status='baseline_validation');baseline,_=evaluate(validation);primary,_=evaluate(validation,True);(out/'baselines.json').write_text(json.dumps(dict(teacher=baseline,incumbent=primary),indent=2))
 loader=DataLoader(Crops(train,vocab),batch_size=8,shuffle=True,num_workers=2,collate_fn=collate,worker_init_fn=worker_init,pin_memory=device=='cuda')
 optimizer=torch.optim.AdamW(model.parameters(),lr=3e-5,weight_decay=.001);schedule=torch.optim.lr_scheduler.CosineAnnealingLR(optimizer,3*len(loader));loss_fn=nn.CTCLoss(blank=0,zero_infinity=True);best=float('inf');start=time.time();step=0
 for epoch in range(3):
  model.train()
  for layer in model.modules():
   if isinstance(layer,nn.BatchNorm2d):layer.eval()
  for pixels,targets,lengths,target_lengths in loader:
   pixels=pixels.to(device);targets=targets.to(device);optimizer.zero_grad(set_to_none=True)
   gray=(pixels*torch.tensor([.114,.587,.299],device=device)[None,:,None,None]).sum(1,keepdim=True)
   sequence=model.conv((1-gray)*.5).permute(3,0,1,2).flatten(2)
   packed=nn.utils.rnn.pack_padded_sequence(sequence,lengths.cpu(),enforce_sorted=False);packed,_=model.rnn(packed);sequence,_=nn.utils.rnn.pad_packed_sequence(packed)
   probabilities=model.linear(sequence).log_softmax(-1);loss=loss_fn(probabilities,targets,lengths,target_lengths);loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),5);optimizer.step();schedule.step();step+=1
   if step%50==0:save(status='training',epoch=epoch+1,step=step,loss=float(loss.detach()),samples_per_second=step*8/max(1,time.time()-start),gpu_peak_bytes=torch.cuda.max_memory_allocated() if device=='cuda' else 0)
  metrics,_=evaluate(validation[::4])
  if metrics['overall']['cer']<best:best=metrics['overall']['cer'];torch.save({k:v.detach().cpu() for k,v in model.state_dict().items()},out/'best.pt')
 model.load_state_dict(torch.load(out/'best.pt',map_location=device,weights_only=True));candidate,predictions=evaluate(validation)
 passed=candidate['overall']['cer']<baseline['overall']['cer'] and candidate['overall']['cer']<primary['overall']['cer']-.02 and all(candidate[k]['cer']<=primary[k]['cer']+.01 for k in ['organizer','real','real_french']) and candidate['camera']['cer']<primary['camera']['cer']
 (out/'qualification.json').write_text(json.dumps(dict(passed=passed,baseline_teacher=baseline,incumbent=primary,candidate=candidate,drive_testdata_used=False),indent=2));(out/'predictions.json').write_text(json.dumps(predictions,ensure_ascii=False))
 if not passed:save(status='quality_gate_failed');return
 save(status='exporting');inference=out/'inference';inference.mkdir();model.cpu().eval()
 torch.onnx.export(model,torch.zeros(1,3,128,512),inference/'recognizer.onnx',input_names=['pixels'],output_names=['probabilities'],dynamic_axes={'pixels':{3:'width'},'probabilities':{1:'time'}},opset_version=17,dynamo=False)
 import shutil
 for name in ['ppocrv6_dict.txt','LICENSE.txt','MODEL_CARD.md']:shutil.copy2(source/name,inference/name)
 (inference/'input_configuration.json').write_text(json.dumps(dict(height=128,width=1024,resize_mode='aspect',preprocessing='pylaia_ink',color='BGR',dynamic_width=True,minimum_width=64,padding_value=1.),indent=2));save(status='qualified_needs_pipeline_validation')
if __name__=='__main__':main()

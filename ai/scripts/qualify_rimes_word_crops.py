#!/usr/bin/env python3
"""Reject ambiguous/multiline RIMES word crops before they enter training."""
import concurrent.futures,json,multiprocessing,os,time,collections
from pathlib import Path
import cv2
ROOT=Path(__file__).resolve().parents[2]
READER=None
def initialize():
 global READER
 cv2.setNumThreads(1)
 from benchmark_mobile_ocr import PaddleRecognizer
 model=ROOT/'ai/runs/production-completion/pylaia_rimes';READER=PaddleRecognizer(model/'recognizer.onnx',model/'ppocrv6_dict.txt',threads=1);READER.max_width=2048

def check(row):
 from ocr_text_lines import split_text_lines
 image=cv2.imread(row['path'])
 if image is None:return row,False,'decode'
 if len(split_text_lines(image))>1:return row,False,'multiple_visible_lines'
 text,confidence=READER.recognize_scored(image)
 if text.casefold()!=row['text'].casefold():return row,False,'isolated_word_disagrees_with_gold'
 if confidence<.6:return row,False,'weak_word_evidence'
 return dict(row,isolated_gold_word_confirmed=True),True,'accepted'
def main():
 assert os.environ.get('SANAD_ARCH_ONLY')=='1'
 folder=ROOT/'ai/runs/production-completion/rimes/crops';rows=[json.loads(l) for l in (folder/'manifest.jsonl').read_text().splitlines()];started=time.time();counts=collections.Counter();accepted=collections.defaultdict(collections.Counter)
 with (folder/'reviewed_manifest.jsonl').open('w') as output,(folder/'word_confirmation_audit.jsonl').open('w') as audit:
  with concurrent.futures.ProcessPoolExecutor(max_workers=4,mp_context=multiprocessing.get_context('spawn'),initializer=initialize) as pool:
   for i,(row,valid,reason) in enumerate(pool.map(check,rows,chunksize=24)):
    counts[reason]+=1
    if valid:output.write(json.dumps(row,ensure_ascii=False)+'\n');accepted[row['split']][row['task']]+=1
    else:audit.write(json.dumps(dict(path=row['path'],reason=reason))+'\n')
    if i%1000==0:output.flush();audit.flush();print(json.dumps(dict(processed=i,total=len(rows),decisions=counts,seconds=time.time()-started)),flush=True)
 report=dict(accepted_by_split=accepted,decisions=counts,seconds=time.time()-started,drive_testdata_used=False,source_transcriptions_preserved=True)
 (folder/'word_confirmation.json').write_text(json.dumps(report,indent=2));print(json.dumps(report),flush=True)
if __name__=='__main__':main()

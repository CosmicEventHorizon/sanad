#!/usr/bin/env python3
"""Automated integration checks and explicit recognition-quality gates.

Run inside run_on_arch.py. Exit 2 means inference ran but the quality gate failed;
exit 1 means a build, test or inference command failed. No training is started.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--reuse',action='store_true');parser.add_argument('--skip-build',action='store_true')
    args=parser.parse_args()
    def run(*command):subprocess.run(list(command),cwd=ROOT,check=True)
    run(sys.executable,'-m','unittest','discover','-s','ai/tests')
    if not args.skip_build:run('./gradlew',':app:testDebugUnitTest',':app:assembleDebug',':app:assembleDebugAndroidTest','--offline','--console=plain')
    cohorts=[('organizer','dayone_port_final'),('camera','dayone_camera_validation'),('synthetic_arabic','dayone_arabic_validation')]
    results=[]
    for cohort,name in cohorts:
        command=[sys.executable,'ai/scripts/evaluate_dayone_port.py','--cohort',cohort,'--output','ai/runs/'+name]
        if cohort=='synthetic_arabic':command+=['--forms','6']
        if args.reuse:command+=['--reuse']
        run(*command)
        report=json.loads((ROOT/f'ai/runs/{name}/evaluation.json').read_text())
        nonblank=sum(r['nonblank_text'] for r in report['results']);correct=sum(r['nonblank_text_correct'] for r in report['results'])
        results.append(dict(cohort=cohort,pages=report['pages'],fields=report['fields'],correct=report['correct'],nonblank_text=nonblank,nonblank_text_correct=correct,nonblank_text_accuracy=correct/max(1,nonblank),passed_quality_gate=correct/max(1,nonblank)>=.95 and report['classification_correct']==report['pages']))
    summary=dict(functional_checks='passed',phone_runtime_verified=False,quality_gate='At least 95% nonblank text accuracy and correct form routing in every cohort. Organizer reference labels remain provisional.',cohorts=results,production_quality_passed=all(r['passed_quality_gate'] for r in results))
    target=ROOT/'ai/runs/dayone_validation_summary.json';target.write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))
    return 0 if summary['production_quality_passed'] else 2

if __name__=='__main__':raise SystemExit(main())

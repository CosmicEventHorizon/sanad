#!/usr/bin/env python3
"""Isolated HTTPS OTA rehearsal; no Drive publication or app replacement."""
import argparse,hashlib,http.server,json,os,shutil,ssl,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'ota'))
from build_release import asset_sources,sha256,strip_feature

def main():
    p=argparse.ArgumentParser();p.add_argument('--serve',action='store_true');p.add_argument('--sequence',type=int,default=11);p.add_argument('--camera-fixtures',action='store_true');p.add_argument('--asset-override',action='append',default=[],metavar='LOGICAL_PATH=LOCAL_FILE');a=p.parse_args()
    folder=ROOT/'ai/runs/production-completion/candidate-https'
    if a.serve:
        assert os.environ.get('SANAD_ARCH_ONLY')=='1'
        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(folder),**kwargs)
            def do_GET(self):
                # The certificate/key must never be exposed by the artifact server.
                if self.path!='/manifest.json' and not __import__('re').fullmatch(r'/[0-9a-f]{64}',self.path):self.send_error(404);return
                super().do_GET()
        server=http.server.ThreadingHTTPServer(('127.0.0.1',8766),Handler)
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(str(folder/'server.pem'),str(folder/'server.key'))
        server.socket=context.wrap_socket(server.socket,server_side=True)
        server.serve_forever();return
    feature=folder/'feature.apk';strip_feature(ROOT/'app/build/outputs/apk/release/app-release-unsigned.apk',feature)
    rows=[];sources={'feature.apk':feature,**asset_sources()}
    for override in a.asset_override:
        relative,local=override.split('=',1);path=Path(local).resolve()
        assert relative in sources and relative!='feature.apk'
        assert path.is_relative_to(ROOT/'ai/runs') and path.is_file() and path.stat().st_dev==ROOT.stat().st_dev
        sources[relative]=path
    if a.camera_fixtures:
        # Test artifacts only; never copied into app assets or a public OTA release.
        sys.path.insert(0,str(ROOT/'ai/scripts'))
        from camera_audit_trace import android_load
        import cv2
        base=ROOT/'ai/runs/real-camera-diagnosis'
        inputs=json.loads((base/'input-manifest.json').read_text());routes=json.loads((base/'routing.json').read_text())
        for item,route in zip(inputs,routes):
            form=route['expected']
            if form in ['Pregnancy','MotherHistory']:continue # originals already on phone
            source=folder/f'{form}.png'
            if not source.exists():cv2.imwrite(str(source),android_load(ROOT/item['local']),[cv2.IMWRITE_PNG_COMPRESSION,3])
            sources[f'config/evaluation/{form}.png']=source
    for name,source in sources.items():
        digest=sha256(source);target=folder/digest
        if target.exists() and source.suffix!='.onnx' and os.path.samefile(source,target):target.unlink()
        if not target.exists():
            if source.suffix=='.onnx':os.link(source,target)
            else:shutil.copy2(source,target)
        rows.append(dict(path=name,sha256=digest,bytes=source.stat().st_size,drive_id=digest))
    manifest=dict(schema=1,release=f'validation-{a.sequence}',sequence=a.sequence,min_host_api=1,max_host_api=1,files=rows)
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2))
    pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert((folder/'server.pem').read_text())).hexdigest()
    (folder/'certificate.sha256').write_text(pin)
    (folder/'server.key').chmod(0o600)
    print(json.dumps(dict(release=manifest['release'],files=len(rows),certificate_sha256=pin,publication=False)))

if __name__=='__main__':main()

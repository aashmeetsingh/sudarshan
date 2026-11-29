"""LAN camera relay for Sudarshana. Run with: python lan_server.py"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from urllib.parse import parse_qs, urlparse
import json
import time
import uuid
import base64
from pathlib import Path

import cv2
import numpy as np

CAMERAS = {}
LOCK = Lock()
VAULT_DIR = Path(__file__).resolve().parent / "data" / "server_vault"
VAULT_DIR.mkdir(parents=True, exist_ok=True)
PAGE = r'''<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sudarshana LAN CCTV</title>
<style>body{font:16px system-ui;background:#101722;color:#eef;padding:24px}button,input{padding:10px;margin:5px}#grid{display:flex;flex-wrap:wrap;gap:12px}.cam{background:#202b3a;padding:10px}img{width:min(45vw,640px);background:#000}</style>
<h1>Sudarshana LAN CCTV</h1><p>Join a camera laptop or view connected cameras on this network.</p>
<input id="name" placeholder="Camera name"><button onclick="start()">Use this laptop as camera</button><button onclick="stop()">Stop camera</button><div id="status"></div><h2>Live cameras</h2><div id="grid"></div>
<script>
let stream, timer, id, busy=false;
const statusEl=document.getElementById('status'), gridEl=document.getElementById('grid'), nameEl=document.getElementById('name');
async function start(){
 try {
  if(!navigator.mediaDevices?.getUserMedia) throw new Error('Camera access requires HTTPS or localhost. Open this on the host laptop, or serve it over HTTPS for other laptops.');
  stream=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:640},facingMode:'user'},audio:false});
  const v=document.createElement('video'); v.muted=true; v.playsInline=true; v.srcObject=stream; await v.play();
  id=crypto.randomUUID();
  await fetch('/join/'+id,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:nameEl.value||'Camera'})});
  statusEl.textContent='Camera active: '+(nameEl.value||'Camera');
  timer=setInterval(async()=>{if(busy||!id||!v.videoWidth)return;busy=true;try{const c=document.createElement('canvas');c.width=Math.min(v.videoWidth,640);c.height=Math.round(v.videoHeight*c.width/v.videoWidth);c.getContext('2d').drawImage(v,0,0,c.width,c.height);const b=await new Promise(r=>c.toBlob(r,'image/jpeg',.65));if(b)await fetch('/frame/'+id,{method:'POST',body:b})}catch(e){statusEl.textContent='Frame send failed: '+e.message}finally{busy=false}},250);
 } catch(e){statusEl.textContent='Camera error: '+e.message}
}
function stop(){clearInterval(timer);if(stream)stream.getTracks().forEach(t=>t.stop());if(id)fetch('/leave/'+id,{method:'POST'});stream=null;id=null;statusEl.textContent='Camera stopped'}
async function refresh(){try{const cams=await(await fetch('/cameras')).json();gridEl.innerHTML=cams.map(x=>`<div class="cam"><b>${x.name}</b><br><img src="/stream/${x.id}"></div>`).join('')}catch(e){statusEl.textContent='Server connection failed: '+e.message}}
setInterval(refresh,2000);refresh();
</script>'''

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def do_GET(self):
        path=urlparse(self.path).path
        if path=='/': data=PAGE.encode(); self.send_response(200); self.send_header('Content-Type','text/html'); self.end_headers(); self.wfile.write(data)
        elif path=='/cameras':
            with LOCK: data=json.dumps([{'id':k,'name':v['name']} for k,v in CAMERAS.items()]).encode()
            self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(data)
        elif path.startswith('/stream/'):
            cid=path.split('/')[-1]
            self.send_response(200); self.send_header('Content-Type','multipart/x-mixed-replace; boundary=frame'); self.end_headers()
            try:
                while True:
                    with LOCK: frame=CAMERAS.get(cid,{}).get('frame')
                    if frame is not None: self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\n\r\n'+frame+b'\r\n')
                    time.sleep(.1)
            except (BrokenPipeError,ConnectionResetError): pass
        else: self.send_error(404)
    def do_POST(self):
        p=urlparse(self.path).path.strip('/').split('/')
        if p == ['upload-video']:
            length=int(self.headers.get('Content-Length',0))
            if length < 24 or length > 2_000_000_000:
                self.send_error(413, 'Encrypted video size is invalid'); return
            data=self.rfile.read(length)
            if not data.startswith(b'SDRVID1'):
                self.send_error(400, 'Expected AES-128 encrypted Sudarshana video'); return
            name=uuid.uuid4().hex + '.sdrenc'
            (VAULT_DIR / name).write_bytes(data)
            payload=json.dumps({'name':name,'path':str(VAULT_DIR / name)}).encode()
            self.send_response(201); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(payload)
            return
        if p == ['vault-key']:
            from video_vault import _key_path
            payload=json.dumps({'key':base64.b64encode(_key_path().read_bytes()).decode('ascii')}).encode()
            self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(payload)
            return
        if len(p)!=2: self.send_error(404); return
        action,cid=p; length=int(self.headers.get('Content-Length',0)); data=self.rfile.read(min(length,2_000_000))
        with LOCK:
            if action=='frame':
                cam=CAMERAS.setdefault(cid,{'name':'Camera','frame':None}); cam['frame']=data
            elif action=='join':
                try: name=json.loads(data).get('name','Camera')[:50]
                except Exception: name='Camera'
                CAMERAS[cid]={'name':name,'frame':None}
            elif action=='leave': CAMERAS.pop(cid,None)
        self.send_response(204); self.end_headers()

if __name__=='__main__':
    print('Sudarshana LAN server: http://0.0.0.0:8765 (open this host LAN IP on each laptop)')
    ThreadingHTTPServer(('0.0.0.0',8765),Handler).serve_forever()

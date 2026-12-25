import os,subprocess,sys,tempfile,time,json,urllib.request,urllib.error
P=tempfile.mkdtemp(); [os.makedirs(P+x) for x in ('/etc/own','/mnt/us/linux','/root/spotify','/usr/local/bin')]
A=P+'/etc/own/apps'; C=P+'/mnt/us/linux/dashboard.conf'
open(A,'w').write('Dashboard|calendar|/usr/local/bin/dashboard\nSpotify|drop|/usr/local/bin/spotify\n'); open(C,'w').write('place = Bangkok\nrefresh_minutes = 15')
run=lambda:subprocess.run(['sh','kindle-spotify/install.sh'],env=dict(os.environ,P=P),check=True,capture_output=True,text=True).stdout
run(); one=open(C).read(); run(); assert open(C).read()==one and one.startswith('place = Bangkok\nrefresh_minutes = 1\nserver = http://127') and one.count('token')==1,one
assert open(A).read()=='Dashboard|calendar|/usr/local/bin/spotify-dashboard\nSpotify|drop|/usr/local/bin/spotify\n'
assert os.stat(P+'/root/spotify/token').st_mode&0o77==0
Q=tempfile.mkdtemp(); [os.makedirs(Q+x) for x in ('/etc/own','/mnt/us/linux','/usr/local/bin')]; open(Q+'/etc/own/apps','w').write('Dashboard|calendar|/usr/local/bin/dashboard\n'); mine='server = http://192.168.1.5:8765\ntoken = z\n'; open(Q+'/mnt/us/linux/dashboard.conf','w').write(mine)
o=subprocess.run(['sh','kindle-spotify/install.sh'],env=dict(os.environ,P=Q),check=True,capture_output=True,text=True).stdout; assert 'another server' in o and open(Q+'/mnt/us/linux/dashboard.conf').read()==mine and 'spotify-dash' not in open(Q+'/etc/own/apps').read()
p=subprocess.Popen([sys.executable,P+'/root/spotify/dashboard_server.py'],env=dict(os.environ,HOME=P+'/root')); time.sleep(1.2); tok=open(P+'/root/spotify/token').read().strip()
def req(path,t=tok,data=None):
    try: return json.loads(urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8765'+path,data=data,headers={'X-Inkwell-Token':t})).read())
    except urllib.error.HTTPError as e: return e.code
r=req('/kindle'); assert 'Not logged in' in r['lines'][0]['value'] and len(r['buttons'])==5
assert req('/kindle','no')==403 and req('/x')==404 and req('/action/login',data=b'')['ok'] is False; p.terminate(); p.wait()
sys.path.insert(0,'kindle-spotify'); import dashboard_server as d
d.time.sleep=lambda x:None; st={'on':True}
d.spotify.call=lambda *a:dict(is_playing=st['on'],item=dict(name='Song',artists=[{'name':'A'},{'name':'B'}]),device=dict(name='Hub',volume_percent=40))
print(d.page()); st['on']=False; assert d.page()['buttons'][1]=={'id':'play','label':'Play'}
d.spotify.call=lambda *a:None; assert d.page()['lines']==[{'label':'Music','value':'Nothing playing'}]
got=[]; d.spotify.run=lambda a:(got.append(a),'Next')[1]; assert d.press('next')=={'ok':True,'message':'Next'} and d.press('use x')['ok'] is False and got==[['next']]
# quick.send against a real local server: kept connection, errors, reconnect
import http.server,threading,quick
n=[0]
class H(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def setup(s): n[0]+=1; super().setup()
    def log_message(s,*a): pass
    def do_GET(s):
        b=b'{"a":1}' if s.path=='/ok' else b'{"error":{"message":"m"}}'; s.send_response(200 if s.path=='/ok' else 404); s.send_header('Content-Length',str(len(b))); s.end_headers(); s.wfile.write(b)
        if s.headers.get('X-drop'): s.close_connection=True
srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),H); threading.Thread(target=srv.serve_forever,daemon=True).start(); B='http://127.0.0.1:%d'%srv.server_port
R=urllib.request.Request
assert quick.send(R(B+'/ok'))=={'a':1}==quick.send(R(B+'/ok')) and n[0]==1
try: quick.send(R(B+'/no')); assert 0
except urllib.error.HTTPError as e: assert e.code==404 and json.loads(e.read())['error']['message']=='m'
quick.send(R(B+'/ok',headers={'X-drop':'1'})); time.sleep(.2); assert quick.send(R(B+'/ok'))=={'a':1} and n[0]==2
print('DASH OK')

import sys,os,time,threading,io,subprocess,tempfile
sys.path.insert(0,'kindle-spotify'); import player as p
p.FONTS=os.path.abspath('tests/fonts')
real_strf=time.strftime; p.time.strftime=lambda f,*a:'09:50' if f=='%H:%M' and not a else real_strf(f,*a)
from PIL import Image
S=dict(p.EXAMPLE,title='Song title that is rather long and will never ever fit on just one line')
def pic(st): g=p.Page(); g.update(st); return g.img
S2=dict(S,title='Connecting…',artist='',album='',playing=False,volume=None,speakers=[],playlists=[],message="Spotify can't see it. Play to it once from your phone")
S3=dict(S,speaker_page=1,playlist_page=1); a,b,c=map(pic,(S,S2,S3))
g=p.Page(); [g.update(x) for x in (S2,S3,S)]; assert p.ImageChops.difference(g.img,a).getbbox() is None  # part by part ends up the same
assert g.update(dict(S,clock='09:51'))==[(0,100)] and g.update(dict(S,clock='09:51',volume=50))==[(580,698)] and g.update(dict(S,clock='09:51',volume=50))==[]
o=Image.new('L',(1072*3+40,1448),128); [o.paste(x,(i*1092,0)) for i,x in enumerate((a,b,c))]; o.resize((o.width//2,o.height//2)).save('tests/screens.png')
# tap handling
T=p.Touch(None); seq=[(3,0x39,5),(3,0x35,500),(3,0x36,500),(0,0,0),(3,0x39,-1),(0,0,0)]
assert [T.feed(*e) for e in seq][-1]==(500,500)
assert [T.feed(*e) for e in [(3,0x39,6),(0,0,0),(3,0x39,-1),(0,0,0)]][-1]==(500,500)  # same spot, no position sent
assert [T.feed(*e) for e in [(3,0x39,7),(0,0,0),(3,0x35,900),(0,0,0),(3,0x39,-1),(0,0,0)]][-1] is None  # a drag
# whole app with pipes for devices
d=tempfile.mkdtemp(); proc="I: Bus\nN: Name=\"gt9xx\"\nH: Handlers=event2 \nB: ABS=6618000 0\n\nI: x\nN: Name=\"bd71827-power\"\nH: Handlers=kbd event1\nB: KEY=100000 0 0 0\n"
if p.struct.calcsize('l')==8: proc=proc.replace('6618000 0','661800000000000').replace('100000 0 0 0','10000000000000 0')
real=p.slurp; bat={'capacity':'77','online':'0'}
p.slurp=lambda x: proc if 'bus/input' in x else bat[x.split('/')[-1]] if 'power_supply' in x else 'now\t30°\tsun' if x==p.WEATHER else real(x)
assert p.input_devices()==(['/dev/input/event2'],['/dev/input/event1']),p.input_devices()
pipes={}; ro=os.open
def fo(path,*k,**kw):
    if str(path).startswith('/dev/input'): r,w=os.pipe(); os.set_blocking(r,False); pipes[path]=w; return r
    return ro(path,*k,**kw)
log=[]; frames=[]
FB=tempfile.mktemp(); STR=1088; open(FB,'wb').write(b'\0'*(STR*1536))
def fo2(path,*k,**kw): return ro(FB,os.O_RDWR) if path=='/dev/fb0' else fo(path,*k,**kw)
p.os.open=fo2; upd=[]
def ioc(fd,req,arg=0,*k):
    if req==0x4600: arg[:8]=p.array.array('I',[1072,1448,1088,1536,0,8,8,1]); return 0
    if req==0x4602: p.struct.pack_into('I',arg,20,STR*1536); p.struct.pack_into('I',arg,44,STR); return 0
    if req==p.SEND_UPDATE: assert len(arg)==80; upd.append((time.time(),)+p.struct.unpack('20I',arg)); return 0
    raise OSError(22,'x')
p.fcntl.ioctl=ioc
def fbimg(): return Image.frombytes('L',(STR,1536),open(FB,'rb').read()).crop((0,8,1072,1456))
def sp_run(c,**k):
    frames.append(c); im=Image.open(c[1]); full=Image.frombytes('L',(STR,1536),open(FB,'rb').read()); full.paste(im,(0,8)); f=open(FB,'r+b'); f.write(full.tobytes()); f.close()
p.subprocess.run=sp_run
sp=p.spotify; play=[True]
def call(m,path,*a,**k):
    log.append((m,path)); return dict(is_playing=play[0],item=dict(name='เพลงไทย Song',artists=[{'name':'X'}],album=dict(name='Y',images=[])),device=dict(name='Nest Hub',volume_percent=30,supports_volume=True))
sp.call=call; sp.devices=lambda:[dict(id='1',name='Nest Hub',is_active=True),dict(id='2',name='Phone')]; sp.playlists=lambda:[dict(name='Dinner',uri='u'),dict(name='Dinner',uri='u'),dict(name='B',uri='v')]
sp.run=lambda a:(log.append(a),play.__setitem__(0,not play[0]) if a in (['play'],['pause']) else None)[0]; sp.use=lambda n:(log.append(('use',n)),'Now using '+n)[1]
p.cast.Watcher=type('W',(),{'playing':lambda s:[('Nest Hub','S - A'),('Bedroom','Nothing playing')],'place':lambda s,n:('1',2) if n=='Bedroom' else None})
sp.CONFIG_DIR=tempfile.mkdtemp(); app=p.App(); st={}
base=sp.devices; awake=[None]
def call2(m,path,*a,**k):
    if m=='PUT' and path=='/me/player':
        log.append(('id',k['body']['device_ids'][0]))
        if awake[0]!='id': raise sp.RemoteError('No active speaker')
        opened.append(1)
    return call(m,path)
sp.call=call2; opened=[]; stopped=[]
class FS:
    def __init__(s,*a,**k): s.s=io.BytesIO()
    def launch(s,a): assert a=='CC32E753'; opened.append(1) if awake[0]=='open' else None; return 'sess'
    def stop(s,x): stopped.append(x)
p.cast.Speaker=FS; sp.devices=lambda:base()+([dict(id='9',name='Bedroom')] if opened else [])
def run(): st['r']=app.run()
th=threading.Thread(target=run); th.start(); time.sleep(2)
def tap(x,y,i=[10]):
    i[0]+=1; w=pipes['/dev/input/event2']; os.write(w,b''.join(p.EVENT.pack(0,0,*e) for e in [(3,0x39,i[0]),(3,0x35,x),(3,0x36,y),(0,0,0),(3,0x39,-1),(0,0,0)])); time.sleep(.6)
s=app.state(); assert s['title']=='เพลงไทย Song' and s['playlists']==['Dinner','B'] and [(x['name'],x['active'],x['song']) for x in s['speakers']]==[('Nest Hub',True,'S - A'),('Bedroom',False,'Nothing playing'),('Phone',False,'Spotify open')],s
sp.set_volume=lambda n:log.append(('vol',n))
n=len(upd); t0=time.time(); tap(536,470); assert ['pause'] in log,log; print('shown after %.0f ms'%((upd[n][0]-t0)*1000),[u[1:7] for u in upd[n:]]); assert len(upd)-n==1 and upd[n][5:7]==(3,0)
n=len(upd); tap(1000,630); assert ('vol',35) in log and all(u[5:7]==(3,0) and u[3]<120 for u in upd[n:]),upd[n:]
tap(516,630); assert ('vol',50) in log,log
time.sleep(1); assert app.state()['volume']==50; n=len(upd); tap(786,470); assert ['next'] in log and upd[n][5]==6 and upd[n+1][5]==3 and len(upd)-n==2,upd[n:]
sp.play=lambda b:log.append(('ctx',b['context_uri'])); tap(700,1126+31); assert ('ctx','v') in log; assert app.page.keys[-1][0]==['Dinner','B']
tap(500,772+28+56); assert app.message.startswith("Waking"),app.message; time.sleep(11); assert app.message.startswith("Couldn't wake") and stopped==['sess'],app.message
for mode in ('open','id'):
    awake[0]=mode; opened.clear(); log.clear(); tap(500,772+28+56); time.sleep(3); assert ('use','Bedroom') in log,(mode,log)
opened.clear(); assert app.known['Nest Hub']=='1'; tap(500,772+28+112); assert ('use','Phone') in log
app.playlists={c:c for c in 'ABCDEFGHIJKLMNOPQRSTUVWXY'}; app.changed(); time.sleep(.5)
first=lambda: app.page.keys[-1][1]%3
for x,want in ((1008,1),(1008,2),(1008,0),(782,2),(782,1)): tap(x,1094); assert first()==want,(x,want,first())
time.sleep(6.5); n=len(upd); time.sleep(6); print('idle updates',len(upd)-n); assert len(upd)-n<=1 and len(frames)==1,frames
assert p.ImageChops.difference(fbimg(),app.page.img).getbbox() is None
n=len(upd); tap(1000,50); assert any(u[6]==1 and u[3:5]==(1072,1448) for u in upd[n:])
os.write(pipes['/dev/input/event1'],p.EVENT.pack(0,0,1,116,1)); th.join(3); assert not th.is_alive(); print('APP OK, frames',len(frames))
print('done')

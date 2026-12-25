import sys,ssl,socket,struct,threading,json,subprocess,tempfile,time
sys.path.insert(0,'kindle-spotify'); import cast
d=tempfile.mkdtemp(); subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout',d+'/k','-out',d+'/c','-days','2','-subj','/CN=x'],check=True,capture_output=True)
def fake(mode):
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(d+'/c',d+'/k'); l=socket.create_server(('127.0.0.1',0))
    def rd(c,n):
        b=b''
        while len(b)<n:
            x=c.recv(n-len(b))
            if not x: raise EOFError
            b+=x
        return b
    def serve():
        while True:
            raw,_=l.accept()
            try:
                c=ctx.wrap_socket(raw,server_side=True)
                while True:
                    m=rd(c,struct.unpack('>I',rd(c,4))[0]); j=cast.unpack(m)
                    if j['type']=='LAUNCH':
                        for apps in ([],[dict(appId=j['appId'],sessionId='s1')]): c.sendall(cast.pack('*','receiver',{'type':'RECEIVER_STATUS','status':{'applications':apps}}))
                    if j['type']!='GET_STATUS' or mode=='mute': continue
                    c.sendall(cast.pack('*','tp.heartbeat',{'type':'PING'}))
                    if b'receiver-0' in m:
                        a=[] if mode=='none' else [dict(displayName='Backdrop' if mode=='screen' else 'Spotify',isIdleScreen=mode=='screen',transportId='t1',namespaces=[dict(name=cast.NS+'media')])]
                        c.sendall(cast.pack('*','receiver',{'type':'RECEIVER_STATUS','status':{'applications':a}}))
                    else:
                        st=[] if mode=='empty' else [dict(playerState=mode,media=dict(metadata=dict(title='Söng'*60,artist='A')))]
                        c.sendall(cast.pack('*','media',{'type':'MEDIA_STATUS','status':st}))
            except (EOFError,OSError): pass
    threading.Thread(target=serve,daemon=True).start(); return ('127.0.0.1',l.getsockname()[1])
P={m:fake(m) for m in ('PLAYING','PAUSED','IDLE','none','screen','empty','mute')}
r={m:None for m in P}
for m in P:
    try: r[m]=cast.now_playing(*P[m])
    except TimeoutError: r[m]='timeout'
S='Söng'*60+' - A'; assert r==dict(PLAYING=S,PAUSED=S+' (paused)',IDLE='Nothing playing',none='Nothing playing',screen='Nothing playing',empty='Nothing playing',mute='timeout'),r
sp=cast.Speaker(*P['none']); assert sp.launch('CC32E753')=='s1'; sp.stop('s1'); sp.s.close()
# mDNS answer with name compression: a speaker and a group in one packet
def rr(o,t,data): return o+struct.pack('>HHIH',t,1,120,len(data))+data
inst=lambda n:bytes([len(n)])+n+b'\xc0\x0c'
pk=struct.pack('>6H',0,0x8400,0,1,0,4)+rr(cast.SERVICE,12,inst(b'hub'))+b''.join(rr(inst(n),33,struct.pack('>HHH',0,0,p)+b'\xc0\x0c')+rr(inst(n),16,b'\x04id=1'+bytes([len(f)+3])+b'fn='+f) for n,p,f in ((b'hub',8009,b'Nest Hub'),(b'grp',32187,b'Everywhere')))
assert cast.read_answer(pk)=={8009:'Nest Hub',32187:'Everywhere'}
import http.server
real=socket.create_connection
port=P['PLAYING'][1]
def fakeconn(a,*k,**kw):
    if a[0]=='10.0.0.7' and a[1]==8009: return real(('127.0.0.1',port),*k,**kw)
    raise OSError('x')
cast.socket.create_connection=fakeconn; cast.ask_mdns=lambda me:{}; cast.my_address=lambda:'10.0.0.2'
msgs=[]; assert cast.discover(msgs.append)=={('10.0.0.7',8009):'Speaker 7'} and len(msgs)==3; print(msgs); cast.socket.create_connection=real
cast.discover=lambda:{P['PLAYING']:'Nest Hub',P['mute']:'Bedroom',('127.0.0.1',1):'Attic'}
t=time.time(); w=cast.Watcher().playing(); assert [x[0] for x in w]==['Attic','Bedroom','Nest Hub'] and w[0][1]==w[1][1]=='Not answering' and w[2][1]==S; assert time.time()-t<6
for junk in (b'',b'\0'*12+b'\xc0\x0c',b'\xff'*40):
    try: cast.read_answer(junk)
    except (ValueError,IndexError,struct.error): pass
print('CAST OK %.1fs'%(time.time()-t))

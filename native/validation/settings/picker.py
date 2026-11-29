"""Check theme previews and persistence in the released native Settings window. Run on an isolated X11 display."""
from pathlib import Path
import json,os,signal,socket,subprocess,sys,time,urllib.request
from PIL import Image
w=Path(sys.argv[2]).resolve()
w.mkdir(parents=True,exist_ok=True)
binary=Path(sys.argv[1]).resolve()
config=Path(os.environ['XDG_CONFIG_HOME'])/'open-pointcloud-studio-native'
def launch():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    log=(w/'studio.log').open('a')
    p=subprocess.Popen([binary,'--api-port',str(port)],stdout=log,stderr=log)
    (w/'pid').write_text(str(p.pid));(w/'port').write_text(str(port))
    until=time.monotonic()+55
    while not (config/'instances'/f'instance-{p.pid}.json').is_file():
        assert p.poll() is None and time.monotonic()<until
        time.sleep(.15)
    handle=subprocess.check_output(['xdotool','search','--onlyvisible','--sync','--pid',str(p.pid)],text=True,timeout=40).splitlines()[-1]
    sub('windowmove',handle,'0','0','windowsize',handle,'1200','800','windowfocus',handle)
    time.sleep(.65);return p
def api(command,**kwargs):
    pid=int((w/'pid').read_text())
    item=json.loads((config/'instances'/f'instance-{pid}.json').read_text())
    port=int((w/'port').read_text())
    req=urllib.request.Request(f'http://127.0.0.1:{port}/exec', json.dumps({'command':command,**kwargs}).encode(),headers={'X-OPS-Token':item['token'],'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=30) as r:reply=json.load(r)
    assert reply.get('ok'),reply
    return reply
def sub(*args):subprocess.run(['xdotool',*map(str,args)],check=True)
def click(x,y):sub('mousemove',x,y,'click','1');time.sleep(.23)
def key(k):sub('key',k);time.sleep(.25)
def snap(name):
    path=w/(name+'.png')
    api('screenshot',path=str(path),window=True,base64=False,max_edge=1600)
    assert Image.open(path).size==(1200,800)
def state():return api('status')['result']['theme']
import re
source=Path(__file__).resolve().parents[2]/'ui/src'
def upstream(name):
    return (source/name).read_text()
swatches={}
for name,row in re.findall(r'Self::(\w+) => \[(hex\(0x[^\]]+)\]',upstream('theme.rs')):
    swatches[name.lower()]=[tuple(bytes.fromhex(v)) for v in re.findall(r'hex\(0x(\w{6})\)',row)]
order=['light','forge','openaec','blueprint','contrast'];assert list(swatches)==order
tokens={}
for name,body in re.findall(r'pub const (\w+): Tokens = Tokens \{(.*?)\n\};',upstream('tokens.rs'),re.S):
    tokens[name.lower()]={field:tuple(float(v) for v in re.findall(r'[rgba]:\s*([.\d]+)',rgba)) for field,rgba in re.findall(r'(\w+): Color \{([^}]+)\}',body)}
assert all(len(v)==77 for v in tokens.values())
def menu():
    im=Image.open(w/'menu.png').convert('RGB');out=[]
    for i,name in enumerate(order):
        actual=[im.getpixel((x,259+i*26)) for x in (683,699,715,731)]
        assert actual==swatches[name],(name,actual,swatches[name]);out.append([name,actual])
    return out
def sample(name):
    assert state()==name,(state(),name)
    snap('preview-'+name)
    im=Image.open(w/('preview-'+name+'.png')).convert('RGB')
    positions={'dialog_bg':(550,485),'dialog_sidebar_bg':(380,475),'dialog_tab_active_bg':(424,234),'btn_primary_bg':(805,625),'dialog_input_bg':(840,224),'dialog_sidebar_border':(440,475)}
    out={}
    for tok,pos in positions.items():
        actual=im.getpixel(pos); values=tokens[name][tok];alpha=values[3]
        under=tokens[name]['dialog_sidebar_bg' if tok=='dialog_tab_active_bg' else 'dialog_bg']
        target=tuple(round(255*(a*alpha+b*(1-alpha))) for a,b in zip(values[:3],under[:3]))
        limit=0 if alpha==1 else 1
        assert max(abs(a-b) for a,b in zip(actual,target))<=limit,(name,tok,actual,target)
        out[tok]=actual
    chips=[im.getpixel((x,231)) for x in (683,699,715,731)]
    assert chips==swatches[name],(name,chips,swatches[name])
    return out
def disk():
    p=config/'theme';return p.read_text().strip() if p.is_file() else None
def picker():click(790,232)
def select(name):click(763,259+order.index(name)*26)
def appearance():key('ctrl+comma');click(365,234)
def preview_and_save():
    results={'menu':menu(),'samples':{}}
    for i,name in enumerate(order):
        if i: picker()
        select(name);results['samples'][name]=sample(name)
        assert disk() is None
    click(745,629);assert state()=='light' and disk() is None
    appearance();picker();select('blueprint');click(828,629)
    assert state()==disk()=='blueprint'
    results['cancelled_to']='light';results['saved']='blueprint'
    (w/'checks.json').write_text(json.dumps(results,indent=2))
    print('20 menu swatches, 20 selected swatches, 30 dialog samples, Cancel, Save passed')
def stop(p):
    p.terminate();rc=p.wait(timeout=40);assert rc==0,rc
p=launch()
try:
    appearance();picker();snap('menu');preview_and_save()
finally:stop(p)
p=launch()
try:
    assert state()==disk()=='blueprint'
    appearance();picker();select('contrast');assert state()=='contrast'
    click(398,628);snap('confirmation')
    key('Escape');assert state()=='contrast' and disk()=='blueprint'
    click(398,628);click(708,440);assert state()=='light' and disk()=='blueprint',(state(),disk())
    click(745,629);assert state()==disk()=='blueprint'
    appearance();click(398,628);click(708,440);click(828,629)
    assert state()==disk()=='light'
finally:stop(p)
p=launch()
try:
    assert state()==disk()=='light'
    report=json.loads((w/'checks.json').read_text())
    report.update(saved_theme_after_restart='blueprint',dismissed_reset_preserved_preview=True,confirmed_reset_then_cancel_restored_saved_theme=True,saved_reset_after_restart='light')
    (w/'checks.json').write_text(json.dumps(report,indent=2))
    print('Blueprint retained after restart; dismissed reset, confirmed reset + Cancel, confirmed reset + Save, second restart passed')
finally:stop(p)

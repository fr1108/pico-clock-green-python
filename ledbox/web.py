"""The control page, and a small API for phones and scripts:

    GET  /api     what the box is doing
    POST /api     a JSON command, e.g. {"say": "Tea's ready", "beep": true}
"""
import asyncio
import json

MAX_BODY = 4096

PAGE = """<!DOCTYPE html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>LED box</title>
<style>
body{font:17px system-ui;max-width:26em;margin:auto;padding:1em;background:#101410;color:#e4ece4}
h1{font-size:1.4em;color:#6f6}h2{font-size:1em;margin:1.6em 0 .5em}
textarea,input,button{font:inherit;border-radius:8px;border:1px solid #475047;background:#1b211b;color:inherit;padding:.6em}
#tune{width:100%;padding:0}textarea{width:100%;box-sizing:border-box}button{margin:.2em .2em .2em 0;min-height:44px}
button.on{background:#6f6;color:#000}#out{min-height:1.5em}
</style>
<h1>LED box</h1>
<label for="text">Message</label>
<textarea id="text" rows="3" maxlength="500"></textarea>
<button id="say">Show now</button><button id="beep">Show with beep</button><button id="keep">Keep in rotation</button>
<h2>Show</h2><div id="modes"></div>
<h2>Clock face</h2><div id="faces"></div>
<h2>Pictures</h2><div id="pictures"></div>
<h2>Hide words for a camera</h2>
<input id="ghost" maxlength="60" aria-label="Words to hide"> <button id="hide">Hide them</button>
<h2>Ghost flicker: <span id="hz"></span> Hz</h2>
<input id="tune" type="range" min="100" max="250" step="0.05" aria-label="Flicker rate"><br>
<button data-by="-1">-1</button><button data-by="-.1">-0.1</button><button data-by="-.05">-0.05</button>
<button data-by=".05">+0.05</button><button data-by=".1">+0.1</button><button data-by="1">+1</button>
<div id="rates"></div>
<p>Start at 120 (125 if your phone films at 25 or 50). Nudge it until the shape stands still, or drifts slowly.</p>
<h2>Timer (minutes)</h2><div id="timers"></div>
<h2>Brightness</h2><div id="levels"></div>
<h2>Updates</h2><p id="version"></p><button id="update">Check now</button>
<p id="out" role="status"></p>
<script>
const $=id=>document.getElementById(id);
async function api(cmd){
  try{
    const r=await fetch('/api',cmd?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(cmd)}:{});
    const s=await r.json();
    if(s.error)throw Error(s.error);
    $('out').textContent=cmd?'Done':'';draw(s);
    return s;
  }catch(e){$('out').textContent='Problem: '+e.message}
}
function row(id,items,key,now,names={}){
  $(id).replaceChildren(...items.map(v=>{
    const b=document.createElement('button');
    b.textContent=names[v]||v;b.className=v===now?'on':'';b.onclick=()=>api({[key]:v});return b;
  }));
}
function draw(s){
  row('modes',s.modes,'mode',s.mode,{auto:'clock + visits',clock:'just the clock'});
  row('faces',s.faces,'face',s.face,{mega:'mega: a new one each minute',blast:'explosion',drums:'number drums',studio:'studio clock',alarm:'80s alarm clock',cycles:'light cycles',scope:'oscilloscope',etch:'etch a sketch',laser:'laser cutter'});
  row('pictures',s.pictures,'art',s.picture);
  row('rates',[100,120,120.5,125,150,240],'ghost_hz',s.ghost_hz);
  $('hz').textContent=s.ghost_hz.toFixed(2);$('tune').value=s.ghost_hz;
  row('timers',[1,3,5,10,15,25,45,60],'timer');
  $('version').textContent=s.update;
  row('levels',['auto',0,1,2,3],'brightness',s.brightness);
}
$('say').onclick=()=>api({say:$('text').value});
$('beep').onclick=()=>api({say:$('text').value,beep:true});
$('keep').onclick=()=>api({message:$('text').value});
$('hide').onclick=()=>api({ghost:$('ghost').value});
const tune=v=>api({ghost_hz:Math.min(250,Math.max(100,Math.round(v*20)/20))});
$('tune').oninput=()=>$('hz').textContent=(+$('tune').value).toFixed(2);
$('tune').onchange=()=>tune(+$('tune').value);
document.querySelectorAll('[data-by]').forEach(b=>b.onclick=()=>tune(+$('tune').value+ +b.dataset.by));
$('update').onclick=()=>api({update:true}).then(()=>setTimeout(api,15000));
api().then(s=>{if(s){$('text').value=s.message;$('ghost').value=s.ghost}});
</script>
"""


async def _request(reader):
    """(method, path, content type, body)"""
    method, path = (await reader.readline()).decode().split()[:2]
    length, kind = 0, ""
    while True:
        line = (await reader.readline()).decode().strip()
        if not line:
            break
        key, _, value = line.partition(":")
        if key.lower() == "content-length":
            length = int(value)
        elif key.lower() == "content-type":
            kind = value.strip().lower()
    if length > MAX_BODY:
        raise ValueError("too long")
    return method, path, kind, await reader.readexactly(length) if length else b""


def _answer(box, method, path, kind, body):
    """(status, content type, body)"""
    if path == "/" and method == "GET":
        return "200 OK", "text/html; charset=utf-8", PAGE
    if path != "/api":
        return "404 Not Found", "application/json", '{"error": "not found"}'
    if method == "POST":
        # Browsers won't send this type across sites without asking the box first,
        # which stops other web pages from controlling it.
        if not kind.startswith("application/json"):
            raise ValueError("send application/json")
        box.command(json.loads(body))
    return "200 OK", "application/json", json.dumps(box.status())


async def _handle(box, reader, writer):
    try:
        try:
            request = await asyncio.wait_for(_request(reader), 10)
            status, kind, body = _answer(box, *request)
        except Exception as e:
            status, kind = "400 Bad Request", "application/json"
            body = json.dumps({"error": str(e) or "bad request"})
        body = body.encode()
        writer.write("HTTP/1.0 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\n\r\n" % (status, kind, len(body)))
        writer.write(body)
        await asyncio.wait_for(writer.drain(), 10)
    except Exception as e:
        print("Web error:", repr(e))
    finally:
        writer.close()
        await writer.wait_closed()


async def serve(box, port=80):
    return await asyncio.start_server(lambda r, w: _handle(box, r, w), "0.0.0.0", port)

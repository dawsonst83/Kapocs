"""A lebegő jegyzetek pipálható listái a telefon böngészőjében: pipálás és új tétel, visszaírva a jegyzetbe.

Csak a listák látszanak, a szöveges jegyzetek nem. A telefon minden változást sorszámmal jegyez fel, és addig tartja
meg, amíg a gép vissza nem igazolja: a kapcsolat nélkül tett pipák is megérkeznek, és semmi sem kerül be kétszer."""
import json

from . import nyelv

MOST_OPS, MOST_BYTES, LONGEST = 200, 256 * 1024, 500


def read_ops(raw: bytes) -> list:
    """A telefonról érkezett változások, ellenőrizve; ValueError, ha bármelyik hibás."""
    data = json.loads(raw.decode("utf-8"))
    ops = data.get("ops") if isinstance(data, dict) else None
    if not isinstance(ops, list) or len(ops) > MOST_OPS:
        raise ValueError("hibás adat")
    out = []
    for op in ops:
        if not isinstance(op, dict) or op.get("kind") not in ("check", "add"):
            raise ValueError("hibás adat")
        if not all(isinstance(op.get(key), str) and op[key] for key in ("id", "list", "text")) or len(op["id"]) > 40:
            raise ValueError("hibás adat")
        n, text = op.get("n"), op["text"]
        if op["kind"] == "add":                            # egy tétel egy sor, vezérlőjelek nélkül
            text = "".join(ch for ch in " ".join(text.split()) if ch >= " " and ch != "\x7f")[:LONGEST].strip()
        out.append({"id": op["id"], "list": op["list"], "kind": op["kind"], "text": text, "done": op.get("done") is True,
                    "n": n if isinstance(n, int) and not isinstance(n, bool) else None})
    return out


def lists_html() -> str:
    return nyelv.web("""<style>
.li{display:flex;align-items:center;gap:14px;padding:12px 2px;min-height:50px;border-bottom:1px solid var(--bd);cursor:pointer;
-webkit-tap-highlight-color:transparent;user-select:none;-webkit-user-select:none}
.li input{width:26px;height:26px;margin:0;flex:none;accent-color:#23875a}.li span{flex:1;min-width:0;overflow-wrap:anywhere;font-size:17px}
.li.x span{text-decoration:line-through;color:var(--mut)}.note{border-left-width:6px}
.head{display:flex;gap:10px;align-items:baseline}.head b{flex:1;min-width:0;overflow-wrap:anywhere;font-size:18px}
.note form{display:flex;gap:8px;margin-top:12px}.note form input{flex:1;min-width:0}.note form button{min-width:52px;font-size:20px;padding:0}
/* alul, rögzítve: megjelenéskor nem tolhatja el a sorokat az ujj alól */
#st{position:fixed;left:12px;right:12px;bottom:12px;max-width:736px;margin:0 auto;z-index:3;box-shadow:0 2px 12px #0005}
main{padding-bottom:130px}
</style><div id=st class="msg err" hidden></div><div id=lists><div class=card><span class=mut>…</span></div></div>
<script>
const csrf=document.querySelector('meta[name=csrf]').content,$=id=>document.getElementById(id),KEY='kapocs-listak';
let server=null,off=false,online=true,lost=false,busy=false,again=false,told='',order=[],cards={},jump=location.hash.slice(1);
let queue=[];try{queue=JSON.parse(localStorage.getItem(KEY)||'[]')}catch(e){}
if(!Array.isArray(queue))queue=[];
const keep=()=>{try{localStorage.setItem(KEY,JSON.stringify(queue))}catch(e){}};
const mark=()=>Array.from(crypto.getRandomValues(new Uint8Array(9)),b=>b.toString(16).padStart(2,'0')).join('');
const make=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e};
function view(){                              // a gép állapota, rajta a még el nem küldött változások
 const ls=(server||[]).map(l=>({...l,rows:l.rows.map(r=>[...r])}));
 for(const o of queue){const l=ls.find(x=>x.id===o.list);if(!l)continue;
  if(o.kind==='add'){l.rows.push([null,o.text,false]);continue}
  const same=l.rows.filter(r=>r[1]===o.text);if(!same.length)continue;
  const far=r=>r[0]===null?1e9:Math.abs(r[0]-o.n);
  (o.n===null?same[same.length-1]:same.reduce((a,b)=>far(b)<far(a)?b:a))[2]=o.done}
 return ls}
function push(o){queue.push({id:mark(),...o});keep();told='';draw();sync()}
function card(l){
 const c=make('div','card note'),h=make('div','head'),rows=make('div'),f=make('form'),i=make('input'),b=make('button','pri','+');
 h.append(make('b'),make('span','mut'));c.id=l.id;c.style.borderLeftColor=l.color;
 i.maxLength=200;i.placeholder='Új tétel…';i.autocomplete='off';i.enterKeyHint='done';i.setAttribute('aria-label','Új tétel');
 b.setAttribute('aria-label','Hozzáadás');f.append(i,b);
 f.onsubmit=e=>{e.preventDefault();const text=i.value.trim().replace(/\\s+/g,' ');if(!text)return;
  i.value='';push({list:l.id,kind:'add',n:null,text,done:false});i.focus()};
 rows.onchange=e=>{const r=e.target.closest('.li').row;push({list:l.id,kind:'check',n:r[0],text:r[1],done:e.target.checked})};
 c.append(h,rows,f);return c}
function draw(){
 const box=$('lists');
 if(server){
  const ls=view(),ids=ls.map(l=>l.id);
  order=order.filter(id=>ids.includes(id));order.push(...ids.filter(id=>!order.includes(id)));   // pipáláskor ne ugráljanak
  for(const id in cards)if(!ids.includes(id)){cards[id].remove();delete cards[id]}
  if(!ids.length)box.replaceChildren(make('div','card',off?'A jegyzetek a Kapocsban ki vannak kapcsolva.':
   'Még nincs pipálható lista. A gépen, a Kapocs bal sávjában: Jegyzetek → Új bevásárlólista.'));
  else{for(const x of [...box.children])if(!cards[x.id])x.remove();
   order.forEach((id,at)=>{const l=ls.find(x=>x.id===id),c=cards[id]||(cards[id]=card(l));
    if(box.children[at]!==c)box.insertBefore(c,box.children[at]||null);
    const [title,count]=c.firstChild.children,rows=c.children[1],n=l.rows.filter(r=>r[2]).length;
    title.textContent=l.title;count.textContent=l.rows.length?n+'/'+l.rows.length+(n===l.rows.length?' ✓':''):'';
    c.style.borderLeftColor=l.color;
    l.rows.forEach((r,k)=>{let e=rows.children[k];
     if(!e){e=make('label','li');const t=make('input');t.type='checkbox';e.append(t,make('span'));rows.append(e)}
     e.row=r;e.className='li'+(r[2]?' x':'');e.firstChild.checked=r[2];
     if(e.lastChild.textContent!==r[1])e.lastChild.textContent=r[1]});
    while(rows.children.length>l.rows.length)rows.lastChild.remove()})}
  if(jump&&cards[jump]){cards[jump].scrollIntoView();jump=''}}
 const s=$('st'),wait=queue.length?` ${queue.length} változás vár küldésre.`:'';
 const text=lost?'':online?told:'Nincs kapcsolat a géppel. Pipálhatsz tovább, de ezt a lapot hagyd nyitva: magától elküldi, amint lehet.'+wait;
 s.hidden=!lost&&!text;
 if(lost){s.textContent='A telefon párosítása megszűnt, vagy a listák itt nincsenek engedélyezve.'+wait+' ';
  const a=make('a','','Újratöltés');a.href='/listak';s.append(a)}else if(s.textContent!==text)s.textContent=text}
async function sync(){
 if(busy){again=true;return}
 busy=true;again=false;
 const batch=queue.slice(0,100),stop=new AbortController(),limit=setTimeout(()=>stop.abort(),8000);
 try{const r=await fetch('/api/listak',batch.length?{method:'POST',body:JSON.stringify({ops:batch}),signal:stop.signal,
   headers:{'X-CSRF':csrf,'Content-Type':'application/json'}}:{signal:stop.signal});
  const drop=()=>{const sent=new Set(batch.map(o=>o.id));queue=queue.filter(o=>!sent.has(o.id));keep()};
  lost=r.redirected||r.status===403;
  if(!lost){
   if(r.status===400){drop();told='A gép nem tudta értelmezni az utolsó változást, ezért az kimaradt.'}
   else if(!r.ok)throw 0;
   else{const j=await r.json();server=j.lists;off=!!j.off;drop();
    if(j.missed)told=j.missed+' változás kimaradt, mert a gépen közben átírták vagy törölték azt a tételt.'}}
  online=true}
 catch(e){online=false}
 clearTimeout(limit);busy=false;draw();
 if(again||(online&&!lost&&queue.length))sync()}
const look=()=>{if(!document.hidden)sync()};
draw();sync();setInterval(look,3000);
addEventListener('online',look);addEventListener('pageshow',look);document.addEventListener('visibilitychange',look);
</script>""")

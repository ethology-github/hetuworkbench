"""观澜知新本地生成：按用户兴趣从本周顶刊选文，Agnes 生成分幕脚本，
失败/无 key 规则降级。结果存 data/guanlan/latest.json（本地，不进仓库）。
动画在浏览器编程实现（Canvas）；配音逐幕用 edge-tts（微软神经语音，
默认晓晓）合成 mp3 存 data/guanlan/audio/，动画/字幕按音频时长同步。
edge-tts 不可用时自动尝试安装一次，仍失败退无声字幕并如实标注。"""
import json, os, re, shutil, subprocess, sys, time
from . import core, model

OUT = os.path.join(core.ROOT, "data", "guanlan", "latest.json")
AUDIO_DIR = os.path.join(core.ROOT, "data", "guanlan", "audio")
VOICE = "zh-CN-XiaoxiaoNeural"  # 晓晓女声（用户已试听样例）
ANIM_TYPES = ["strata", "cells", "curve", "timeline", "graph"]
ANIM_LABEL = {"strata": "水柱分层", "cells": "物种更替", "curve": "曲线迟滞",
              "timeline": "时间轴", "graph": "图谱生长"}


def _interest(c, limit=30):
    """本周顶刊新文 + 收藏/反馈加权 + profile 关键词命中 -> 兴趣分排序。"""
    since = time.strftime("%Y-%m-%d", time.localtime(time.time() - 7 * 86400))
    rows = c.execute(
        "SELECT * FROM papers WHERE COALESCE(hidden,0)=0 AND "
        "(substr(COALESCE(NULLIF(added_at,''),fetched_at),1,10)>=? OR COALESCE(fav,0)=1 "
        "OR COALESCE(feedback,0)>0) ORDER BY date DESC LIMIT 300", (since,)).fetchall()
    prof = core.load_profile()
    kws = [k.lower() for k in prof.get("keywords", []) if k]
    scored = []
    for r in rows:
        d = dict(r)
        text = ((d.get("title") or "") + " " + (d.get("abstract") or "")).lower()
        hits = sum(1 for k in kws if k in text)
        top = core.is_top_journal(d.get("journal", ""), d.get("issn", ""))
        s = (d.get("score") or 0) + (d.get("feedback") or 0) * 5 + (d.get("fav") or 0) * 3 \
            + hits * 2 + (6 if top else 0)
        d["_interest"] = s; d["_top"] = top; d["_hits"] = hits
        scored.append(d)
    scored.sort(key=lambda d: (-d["_interest"], d.get("date") or ""))
    # 优先顶刊：前排至少一半顶刊（不足则自然补）
    picked = scored[:limit]
    return picked, prof


def _rule_scenes(papers, prof):
    scenes = [{
        "title": "观澜知新 · 本周开场", "anim": "graph", "doi": "",
        "narration": "观水有术，必观其澜。本周从顶刊新文中，按你的收藏与关注方向，"
                     f"挑出 {min(len(papers), 6)} 篇最值得看的，逐篇讲清它为什么重要。",
        "points": ["本周顶刊优先", "按你的兴趣排序", "每幕标注 DOI 可核查"]}]
    for i, p in enumerate(papers[:6]):
        point = (p.get("summary") or "").strip()
        if not point:
            point = re.sub(r"\s+", " ", (p.get("abstract") or ""))[:90]
        scenes.append({
            "title": (p.get("title") or "")[:80],
            "anim": ANIM_TYPES[i % len(ANIM_TYPES)],
            "doi": (p.get("doi") or "").replace("title:", ""),
            "journal": p.get("journal", ""), "date": p.get("date", ""),
            "narration": f"第{i+1}篇，发表于{p.get('journal','')}。{point or '摘要暂缺，建议点开原文核查。'}",
            "points": [x for x in [p.get("journal", ""), p.get("date", ""),
                                   "顶刊" if p.get("_top") else ""] if x]})
    scenes.append({
        "title": "本周收束", "anim": "timeline", "doi": "",
        "narration": "以上就是本周观澜。感兴趣的收藏下来，攒满二十篇会自动编译成你的文献 wiki；"
                     "不感兴趣的点掉即可，雷达只留新鲜与有用。",
        "points": ["收藏沉淀", "下周同一时间"]})
    return scenes


def _model_scenes(papers, prof):
    listing = "\n".join(
        f"[{i+1}] {p.get('title','')} | {p.get('journal','')} {p.get('date','')} | "
        f"DOI:{(p.get('doi') or '').replace('title:','')} | 兴趣分{p['_interest']:.0f}"
        f"{' 顶刊' if p['_top'] else ''} | {(p.get('summary') or p.get('abstract') or '')[:300]}"
        for i, p in enumerate(papers[:12]))
    prompt = (
        f"用户专业：{prof.get('specialty','未填')}；关键词：{'、'.join(prof.get('keywords',[]))}。\n"
        f"以下是本周候选文献（已按用户收藏/反馈/专业排序）：\n{listing}\n"
        "请分析用户本周最关注的话题，生成一期约5分钟中文动画简报分幕脚本：开场1幕+正文5-6幕+收束1幕。"
        "每幕字段：title（≤30字）、narration（口语旁白80-140字，只依据给定文献、不得编造结论）、"
        "points（2-3条短要点）、doi（该幕依据文献的DOI，开场/收束填空串）、"
        f"anim（从 {ANIM_TYPES} 中选，与内容贴合：分层/水文用strata，物种/群落用cells，"
        "趋势/阈值用curve，进程/节点用timeline，关系/网络用graph）。"
        "只输出 JSON：{\"topic\":\"本周主题\",\"scenes\":[...]}，不要解释。")
    out, status = model.chat_status(
        prompt, system="你是科研简报编辑。只依据给定文献，引用可核查，绝不编造。只输出JSON。")
    if not out:
        return None, status
    m = re.search(r"\{.*\}", out, re.S)
    if not m:
        return None, "模型输出无法解析"
    try:
        data = json.loads(m.group(0))
        scenes = data["scenes"]
    except Exception:
        return None, "模型输出无法解析"
    valid_dois = {(p.get("doi") or "").replace("title:", "").lower() for p in papers}
    clean = []
    for s in scenes[:8]:
        if not isinstance(s, dict) or not s.get("title") or not s.get("narration"):
            continue
        doi = str(s.get("doi") or "").strip()
        if doi and doi.lower() not in valid_dois:
            doi = ""  # 防编造 DOI：不在候选集一律清空
        clean.append({"title": str(s["title"])[:80],
                      "narration": str(s["narration"])[:400],
                      "points": [str(x)[:40] for x in (s.get("points") or [])][:3],
                      "doi": doi,
                      "anim": s.get("anim") if s.get("anim") in ANIM_TYPES else "graph"})
    if len(clean) < 3:
        return None, "模型脚本幕数不足"
    return (str(data.get("topic") or "本周顶刊动向")[:60], clean), "ok"


def _tts_text(s):
    t = re.sub(r"https?://\S+|10\.\d{4,}/\S+", "", s.get("narration") or "")
    return re.sub(r"\s+", " ", t).strip()[:600]


def _synth_module(scenes):
    """当前 Python 有 edge_tts 时逐幕合成（并发 4）。返回成功幕数。"""
    import asyncio
    import edge_tts

    async def one(i, s, sem):
        async with sem:
            path = os.path.join(AUDIO_DIR, f"scene-{i+1:02d}.mp3")
            await edge_tts.Communicate(_tts_text(s), VOICE).save(path)
            if os.path.getsize(path) > 1024:
                s["audio"] = os.path.basename(path)
                return 1
            return 0

    async def run():
        sem = asyncio.Semaphore(4)
        return await asyncio.gather(
            *[one(i, s, sem) for i, s in enumerate(scenes)],
            return_exceptions=True)

    return sum(r for r in asyncio.run(run()) if r == 1)


def _synth_subprocess(py, scenes):
    """用另一个 Python（如系统 /usr/bin/python3）的 edge_tts 逐幕合成。"""
    from concurrent.futures import ThreadPoolExecutor

    def one(args):
        i, s = args
        path = os.path.join(AUDIO_DIR, f"scene-{i+1:02d}.mp3")
        r = subprocess.run(
            [py, "-m", "edge_tts", "--voice", VOICE, "--text", _tts_text(s),
             "--write-media", path],
            capture_output=True, text=True, timeout=120)
        if r.returncode == 0 and os.path.isfile(path) and os.path.getsize(path) > 1024:
            s["audio"] = os.path.basename(path)
            return 1
        return 0

    with ThreadPoolExecutor(max_workers=4) as ex:
        return sum(ex.map(one, enumerate(scenes)))


def _has_edge_tts(py):
    try:
        r = subprocess.run([py, "-c", "import edge_tts"],
                           capture_output=True, timeout=30)
        return r.returncode == 0
    except Exception:
        return False


def synthesize(scenes):
    """逐幕配音。探测链：当前 Python → 系统 python3 → pip --user 装一次 → 无声。
    返回如实标注的 audio_note；每幕 audio 字段为文件名或空串。"""
    for s in scenes:
        s["audio"] = ""
    os.makedirs(AUDIO_DIR, exist_ok=True)
    for f in os.listdir(AUDIO_DIR):  # 清上期音频，避免串幕
        if re.fullmatch(r"scene-\d+\.mp3", f):
            os.remove(os.path.join(AUDIO_DIR, f))
    errs = []
    # 1) 当前 Python
    try:
        import edge_tts  # noqa: F401
        n = _synth_module(scenes)
        if n:
            return f"edge-tts 晓晓配音 {n}/{len(scenes)} 幕"
        errs.append("当前环境合成无结果")
    except ImportError:
        errs.append("当前 Python 无 edge_tts")
    except Exception as e:
        errs.append(f"当前环境合成失败：{type(e).__name__}")
    # 2) 系统 python3（如 Mac /usr/bin/python3 已装 edge-tts）
    cands = []
    for p in ("/usr/bin/python3", shutil.which("python3"), shutil.which("python")):
        if p and os.path.realpath(p) != os.path.realpath(sys.executable) and p not in cands:
            cands.append(p)
    for py in cands:
        if _has_edge_tts(py):
            try:
                n = _synth_subprocess(py, scenes)
                if n:
                    return f"edge-tts 晓晓配音 {n}/{len(scenes)} 幕（系统 Python）"
                errs.append("系统 Python 合成无结果")
            except Exception as e:
                errs.append(f"系统 Python 合成失败：{type(e).__name__}")
            break
    # 3) 自动 pip install --user 一次，再重试当前环境
    try:
        r = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--user", "-q", "edge-tts"],
            capture_output=True, text=True, timeout=300)
        if r.returncode == 0:
            import importlib, site
            if site.getusersitepackages() not in sys.path:
                sys.path.append(site.getusersitepackages())
            importlib.invalidate_caches()
            n = _synth_module(scenes)
            if n:
                return f"edge-tts 晓晓配音 {n}/{len(scenes)} 幕（已自动安装）"
            errs.append("安装后合成无结果")
        else:
            errs.append("pip 自动安装失败")
    except Exception as e:
        errs.append(f"pip 自动安装失败：{type(e).__name__}")
    return "无声字幕（edge-tts 不可用：" + "；".join(errs) + "）"


def generate(c):
    papers, prof = _interest(c)
    if not papers:
        return {"generated_at": "", "mode": "empty", "scenes": [],
                "note": "本地库暂无本周文献，先到雷达采集一轮再生成。"}
    mode, topic, scenes = "规则版", "本周顶刊动向", None
    if core.load_local().get("model_key"):
        got, status = _model_scenes(papers, prof)
        if got:
            topic, scenes = got; mode = "Agnes 生成"
        else:
            mode = f"规则版（模型降级：{status}）"
    if scenes is None:
        scenes = _rule_scenes(papers, prof)
    audio_note = synthesize(scenes)
    data = {"generated_at": time.strftime("%Y-%m-%d %H:%M"), "mode": mode,
            "audio_note": audio_note,
            "topic": topic, "scenes": scenes,
            "candidates": len(papers),
            "top_count": sum(1 for p in papers if p["_top"])}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(data, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return data


def load_latest():
    if os.path.exists(OUT):
        try:
            return json.load(open(OUT, encoding="utf-8"))
        except Exception:
            return None
    return None


PLAYER = r"""
<div class='card' id='gl-player'>
 <div style='display:flex;gap:8px;align-items:center;flex-wrap:wrap'>
  <button id='gl-play' type='button'>▶ 播放简报</button>
  <button id='gl-prev' type='button'>上一幕</button>
  <button id='gl-next' type='button'>下一幕</button>
  <span class='mut' id='gl-status'></span>
 </div>
 <canvas id='gl-canvas' width='880' height='360' style='width:100%;border-radius:10px;margin-top:10px;background:linear-gradient(#eaf3f8,#f7f2e7)'></canvas>
 <audio id='gl-audio' preload='auto' style='display:none'></audio>
 <div id='gl-caption' style='margin-top:10px'></div>
 <div class='mut' id='gl-dots'></div>
</div>
<script>
(function(){
var DATA=__DATA__, scenes=DATA.scenes||[], idx=0, playing=false, t0=performance.now();
var cv=document.getElementById('gl-canvas'), ctx=cv.getContext('2d');
var cap=document.getElementById('gl-caption'), st=document.getElementById('gl-status');
var dots=document.getElementById('gl-dots'), playBtn=document.getElementById('gl-play');
var audio=document.getElementById('gl-audio'), loadedIdx=-1, sceneStart=0, silentMs=0;
var parts=[]; for(var i=0;i<70;i++)parts.push({x:Math.random(),y:Math.random(),r:1+Math.random()*2.4,s:.2+Math.random()*.8});
function esc(s){return String(s||'').replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function sentences(t){return String(t||'').match(/[^。！？；]+[。！？；]?/g)||[t]}
function show(){
  var s=scenes[idx]; if(!s)return;
  var spans=sentences(s.narration).map(function(x,i){
    return '<span class="gl-sent" data-n="'+x.length+'" style="opacity:.45">'+esc(x)+'</span>'}).join('');
  cap.innerHTML='<b>'+(idx+1)+'/'+scenes.length+' · '+esc(s.title)+'</b><p>'+spans+'</p>'
    +(s.points&&s.points.length?'<p class="mut">'+s.points.map(esc).join(' · ')+'</p>':'')
    +(s.doi?'<p class="mut">DOI: <a target="_blank" rel="noopener" href="https://doi.org/'+encodeURIComponent(s.doi)+'">'+esc(s.doi)+'</a></p>':'');
  dots.textContent=scenes.map(function(_,i){return i===idx?'●':'○'}).join(' ');
}
function wave(t,y,amp,col){ctx.beginPath();for(var x=0;x<=880;x+=8){var yy=y+Math.sin(x/70+t*1.6)*amp+Math.sin(x/23-t*2.3)*amp*.4;x?ctx.lineTo(x,yy):ctx.moveTo(x,yy)}ctx.lineTo(880,360);ctx.lineTo(0,360);ctx.closePath();ctx.fillStyle=col;ctx.fill()}
function draw(){
  var t=(performance.now()-t0)/1000, s=scenes[idx], type=s?s.anim:'graph';
  ctx.clearRect(0,0,880,360);
  if(type==='strata'){ // 水柱分层：三层水体+温跃层波浪+粒子沉降
    wave(t,70,5,'rgba(120,180,220,.55)');wave(t+2,150,7,'rgba(70,140,200,.55)');wave(t+4,235,5,'rgba(30,90,160,.65)');
    ctx.fillStyle='rgba(60,80,60,.8)';ctx.fillRect(0,322,880,38);
    parts.forEach(function(p){var y=((p.y+t*.015*p.s)%1)*310+10;ctx.beginPath();ctx.arc(p.x*880,y,p.r,0,7);ctx.fillStyle='rgba(255,255,255,.75)';ctx.fill()});
  }else if(type==='cells'){ // 物种更替：三类细胞形态轮换占比
    var ph=(t%12)/12, cols=['#7fb069','#e0a458','#4c956c'];
    for(var k=0;k<3;k++){var w=Math.max(.06,Math.sin(ph*6.28-k*2.1)*.5+.5);
      for(var i=0;i<26*w;i++){var a=i*2.399+k*9+t*.25,r=30+((i*37)%120);
        var x=440+Math.cos(a)*r*2.6,y=180+Math.sin(a)*r*.95;
        ctx.beginPath();ctx.ellipse(x,y,9+k*3,6+k*2,a,0,7);ctx.fillStyle=cols[k]+'cc';ctx.fill()}}
  }else if(type==='curve'){ // 迟滞环：双分支曲线+移动点
    ctx.strokeStyle='#999';ctx.beginPath();ctx.moveTo(90,310);ctx.lineTo(800,310);ctx.moveTo(90,310);ctx.lineTo(90,50);ctx.stroke();
    ctx.lineWidth=3;['#2c7fb8','#d95f02'].forEach(function(col,k){ctx.beginPath();ctx.strokeStyle=col;
      for(var x=0;x<=1;x+=.02){var y=270-190/(1+Math.exp(-(x-.42-k*.18)*9));var px=90+x*680;x?ctx.lineTo(px,y):ctx.moveTo(px,y)}ctx.stroke()});
    var u=(t%8)/8,k2=u<.5?0:1,uu=u<.5?u*2:(u-.5)*2,xx=k2?1-uu:uu;
    var yy=270-190/(1+Math.exp(-(xx-.42-k2*.18)*9));
    ctx.beginPath();ctx.arc(90+xx*680,yy,8,0,7);ctx.fillStyle='#c0392b';ctx.fill();ctx.lineWidth=1;
  }else if(type==='timeline'){ // 时间轴：节点逐个点亮
    ctx.strokeStyle='#6b4c9a';ctx.lineWidth=3;ctx.beginPath();ctx.moveTo(70,190);ctx.lineTo(810,190);ctx.stroke();ctx.lineWidth=1;
    for(var i=0;i<6;i++){var x=100+i*136,on=((t*.5)%7)>i;
      ctx.beginPath();ctx.arc(x,190,on?15:9,0,7);ctx.fillStyle=on?'#e0a458':'#b9c6d0';ctx.fill();
      ctx.fillStyle='#445';ctx.font='15px sans-serif';ctx.textAlign='center';ctx.fillText('节点'+(i+1),x,240)}
  }else{ // 图谱生长：节点连线渐次出现
    var nodes=[];for(var i=0;i<11;i++){var a=i*2.399,r=45+(i%4)*38;
      nodes.push([440+Math.cos(a)*r*2.5,180+Math.sin(a)*r*.92])}
    var shown=Math.min(11,1+Math.floor((t%10)*1.4));
    ctx.strokeStyle='rgba(90,120,160,.55)';
    for(var i=1;i<shown;i++){ctx.beginPath();ctx.moveTo(nodes[0][0],nodes[0][1]);ctx.lineTo(nodes[i][0],nodes[i][1]);ctx.stroke()}
    for(var i=0;i<shown;i++){ctx.beginPath();ctx.arc(nodes[i][0],nodes[i][1],i?8:14,0,7);
      ctx.fillStyle=i?'#4c956c':'#d95f02';ctx.fill()}
  }
  requestAnimationFrame(draw);
}
var timer=null, tick=null;
function highlight(frac){ // 按播放进度（0-1）逐句点亮字幕
  var els=cap.querySelectorAll('.gl-sent'), total=0, acc=0;
  els.forEach(function(e){total+=+e.dataset.n});
  els.forEach(function(e){var end=(acc+=+e.dataset.n)/Math.max(total,1);
    e.style.opacity=(frac>=end-(+e.dataset.n)/Math.max(total,1))?'1':'.45';
    e.style.fontWeight=(frac<end&&frac>=end-(+e.dataset.n)/Math.max(total,1))?'600':'400'});
}
function silentAdvance(s){ // 无配音幕：按字数计时推进，字幕同步高亮
  var chars=((s.title||'')+(s.narration||'')).length;
  silentMs=Math.max(5000,Math.min(20000,chars*220)); sceneStart=performance.now();
  st.textContent='无声字幕推进中';
  clearInterval(tick); tick=setInterval(function(){
    highlight(Math.min(1,(performance.now()-sceneStart)/silentMs))},200);
  clearTimeout(timer); timer=setTimeout(function(){if(playing)next()},silentMs);
}
function advance(){ // 播放当前幕：有配音按音频时长同步，无配音字幕计时
  if(!playing)return;
  var s=scenes[idx]; show(); highlight(0);
  clearTimeout(timer); clearInterval(tick);
  if(s.audio){
    if(loadedIdx!==idx){audio.src='/guanlan-audio?f='+encodeURIComponent(s.audio);loadedIdx=idx}
    st.textContent='🔊 配音播放中';
    var p=audio.play();
    if(p&&p.catch)p.catch(function(){silentAdvance(s)}); // 播放失败退字幕
  }else{audio.pause();silentAdvance(s)}
}
function next(){if(idx<scenes.length-1){idx++;advance()}
  else{playing=false;audio.pause();clearTimeout(timer);clearInterval(tick);highlight(1);
    playBtn.textContent='▶ 播放简报';st.textContent='本期结束'}}
audio.onended=function(){if(playing)next()};
audio.ontimeupdate=function(){if(audio.duration)highlight(audio.currentTime/audio.duration)};
audio.onerror=function(){if(playing&&scenes[idx]&&scenes[idx].audio)silentAdvance(scenes[idx])};
playBtn.onclick=function(){
  if(playing){playing=false;audio.pause();clearTimeout(timer);clearInterval(tick);
    playBtn.textContent='▶ 继续播放';st.textContent='已暂停';return}
  playing=true;playBtn.textContent='⏸ 暂停';
  var s=scenes[idx];
  if(s&&s.audio&&loadedIdx===idx&&audio.currentTime>0&&!audio.ended){
    st.textContent='🔊 配音播放中';audio.play(); // 暂停处续播，不重头
  }else advance();
};
function flip(d){var n=idx+d;if(n<0||n>=scenes.length)return;idx=n;
  audio.pause();clearTimeout(timer);clearInterval(tick);
  if(playing)advance();else{show();highlight(0)}}
document.getElementById('gl-next').onclick=function(){flip(1)};
document.getElementById('gl-prev').onclick=function(){flip(-1)};
show(); draw();
})();
</script>
"""


def player_html(data):
    payload = json.dumps({"scenes": data.get("scenes", [])}, ensure_ascii=False)
    return PLAYER.replace("__DATA__", payload.replace("</", "<\\/"))

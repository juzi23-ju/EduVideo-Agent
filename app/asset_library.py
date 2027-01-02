"""Local reusable material store, shared by the web app and render workers."""
import hashlib
import time
import secrets
import base64
import io
import json
import re
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from PIL import Image, ImageOps

from . import diagrams, editing
from .compose import probe_duration


def publish(root, identity, title, tags, kind, source, build):
    root.mkdir(parents=True,exist_ok=True)
    name = hashlib.sha256(("library-v1/"+identity).encode()).hexdigest()[:32]
    folder = root/name
    key = name+"-00"
    def read():
        return json.loads((folder/"meta.json").read_text(encoding="utf8"))["shots"][0]
    if folder.exists():
        return read(), True
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        stage = Path(tmp)/name
        stage.mkdir()
        jpg = stage/(key+".jpg")
        video = jpg.with_suffix(".mp4")
        build(jpg,video)
        item = dict(id=key, kind=kind, title=title, tags=list(dict.fromkeys(tags)),
                    source=source, auto=[])
        if kind != "image":
            item.update(start=0,end=round(probe_duration(video),3))
            if item["end"] <= 0:
                raise ValueError("素材时长无效")
            editing.ff("-ss",item["end"]*.6,"-i",video,"-frames:v","1","-vf","scale=640:-2",jpg)
        with Image.open(jpg) as check:
            check.verify()
        (stage/"meta.json").write_text(json.dumps(dict(kind="asset",shots=[item]),ensure_ascii=False),encoding="utf8")
        try:
            stage.rename(folder)
        except OSError:
            if not folder.exists():
                raise
            return read(),True
    return item,False


def diagram(root,key,animated=False):
    title,subject,terms = diagrams.TOPICS[key]
    def build(jpg,video):
        if not animated:
            diagrams.draw_frame(key).save(jpg,quality=96,subsampling=0)
            return
        with tempfile.TemporaryDirectory(dir=video.parent) as frames:
            for i in range(192):
                diagrams.draw_frame(key,i/191).save(Path(frames)/f"{i:03}.jpg",quality=94)
            editing.ff("-framerate",24,"-i",Path(frames)/"%03d.jpg","-an","-c:v","libx264",
                       "-pix_fmt","yuv420p","-movflags","+faststart",video)
    suffix = ("公转示意动画" if key=="solar" else "动画") if animated else ("顺序图" if key=="solar" else "示意图")
    return publish(root,f"diagram/{key}/{animated}",title+suffix,[subject,*terms],
                   "animation" if animated else "image","教学绘图",build)


def image_asset(root,raw,title,tags,source):
    def build(jpg,video):
        with Image.open(io.BytesIO(raw)) as img:
            if img.format not in {"PNG","JPEG","WEBP"} or img.width*img.height>25000000:
                raise ValueError("请选择 2500 万像素以内的 PNG、JPG 或 WebP")
            pic=ImageOps.exif_transpose(img).convert("RGB")
            ImageOps.pad(pic,(1280,720),color="#11182b").save(jpg,quality=94)
    return publish(root,"image/"+hashlib.sha256(raw).hexdigest(),title,[*tags,title],"image",source,build)


def archive_animation(root,scene,path):
    def build(jpg,video):
        editing.ff("-i",path,"-an","-vf","scale=1280:720:force_original_aspect_ratio=decrease,"
                   "pad=1280:720:(ow-iw)/2:(oh-ih)/2","-pix_fmt","yuv420p","-c:v","libx264","-preset","fast",video)
    with path.open("rb") as stream:
        identity=hashlib.file_digest(stream,"sha256").hexdigest()
    return publish(root,"manim/"+identity,scene.title,[scene.title,scene.template,"Manim"],
                   "animation","课程渲染",build)


def supplement(root,raw,topic,progress):
    """Reuse matching visuals; never replace a user's existing shot."""
    from .studio import rank,shots
    items=list(shots(root))
    scenes=raw["scenes"]
    matched=set()
    for scene in scenes:
        if scene["template"]!="narrative" or scene.get("shot"):
            continue
        text=scene["steps"][0]["say"]
        key=diagrams.identify(text)
        animated=any(w in text for w in ("公转","动画","动态"))
        candidates=rank(text,items)
        if key:
            candidates=[c for c in candidates if c.get("kind")==("animation" if animated else "image")
                        and any(w in c["tags"] for w in diagrams.TOPICS[key][2])]
        if candidates:
            scene["shot"]=candidates[0]["id"]
            scene["match"]=candidates[0]["matches"]
            progress("复用素材 · "+scene["title"])
        elif key:
            item,hit=diagram(root,key,animated)
            scene["shot"]=item["id"]
            progress(("复用素材 · " if hit else "生成素材并入库 · ")+item["title"])
        if key:
            matched.add(key)
    key=diagrams.identify(topic)
    if not key or key in matched or any(s["route"]=="manim" for s in scenes):
        return
    # Preserve all original scenes and their formulas. Add one visual introduction.
    texts={"solar":"从太阳向外依次是水星、金星、地球、火星、木星、土星、天王星和海王星。图中大小和距离仅作示意。",
           "quadratic":"先看一个典型的二次函数，图像是一条开口向上的抛物线。",
           "sine":"观察正弦曲线，波峰和波谷会周期性地出现。",
           "fall":"忽略空气阻力，从静止开始下落的小球，在相等时间内通过的距离越来越长。"}
    animated=any(w in topic for w in ("公转","动画","动态"))
    candidates=[i for i in items if i.get("kind")==("animation" if animated else "image")
                and any(w in i["tags"] for w in diagrams.TOPICS[key][2])]
    item,hit=(candidates[0],True) if candidates else diagram(root,key,animated)
    progress(("复用素材 · " if hit else "生成素材并入库 · ")+item["title"])
    ids={s["scene_id"].lower() for s in scenes}
    sid="visual"
    while sid in ids:
        sid+="_"
    scenes.insert(int(scenes[0]["template"]=="title"),dict(scene_id=sid,route="html",template="narrative",
                  title=diagrams.TOPICS[key][0],kicker="概念",shot=item["id"],steps=[dict(say=texts[key])]))


def attach(app,root,slot,ledger_path):
    from .studio import shots,shot_path
    from .comfyui_client import ComfyClient,ComfyError
    from .art_prompt import local_prompt
    from . import asset_meta, bailian_image
    from .budget import BudgetExceeded
    previews={}
    def store_preview(raw,prompt,visual,source):
        with Image.open(io.BytesIO(raw)) as check:
            if check.width*check.height>25000000 or len(raw)>15*1024*1024:
                raise ValueError("预览图片超出限制")
            check.verify()
        now=time.monotonic()
        for key in list(previews):
            if previews[key][0]<now-1800:
                previews.pop(key)
        while len(previews)>=4:
            previews.pop(next(iter(previews)))
        token=secrets.token_urlsafe(24)
        previews[token]=(now,raw,prompt,source)
        return dict(token=token,image="data:image/png;base64,"+base64.b64encode(raw).decode(),visual=visual)

    here=Path(__file__).parent
    db_path=root/"favorites.sqlite3"
    with closing(sqlite3.connect(db_path)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS stars (id TEXT PRIMARY KEY)")

    @app.get("/assets",response_class=HTMLResponse)
    def page():
        return (here/"assets.html").read_text(encoding="utf8")

    @app.get("/assets.js")
    def library_js():
        return FileResponse(here/"assets.js",media_type="text/javascript")

    def get_file(key):
        try:
            return shot_path(root,key)
        except ValueError:
            raise HTTPException(404,"找不到素材")

    @app.get("/api/assets")
    def catalog():
        with closing(sqlite3.connect(db_path)) as db:
            stars={r[0] for r in db.execute("select id from stars")}
        rows=[]
        for item in shots(root):
            path=shot_path(root,item["id"])
            rows.append({**item,"kind":item.get("kind","video"),"favorite":item["id"] in stars,
                         "source":item.get("source","本地图库" if path.suffix==".jpg" else "视频切镜"),
                         "date":path.stat().st_mtime})
        return sorted(rows,key=lambda r:-r["date"])

    @app.get("/api/assets/file/{key}")
    def media(key:str):
        return FileResponse(get_file(key))

    @app.post("/api/assets/star/{key}")
    def star(key:str,body:dict):
        get_file(key)
        if type(body.get("favorite")) is not bool:
            raise HTTPException(422,"无效的收藏状态")
        with closing(sqlite3.connect(db_path)) as db,db:
            db.execute("INSERT OR IGNORE INTO stars VALUES (?)" if body["favorite"] else
                       "DELETE FROM stars WHERE id=?",(key,))
        return body

    @app.post("/api/assets/image")
    async def upload(request:Request,title:str,tags:str=""):
        if not title.strip() or len(title)>100 or len(tags)>300:
            raise HTTPException(422,"请检查图片名称与标签")
        raw=bytearray()
        async for data in request.stream():
            if len(raw)+len(data)>15*1024*1024:
                raise HTTPException(413,"图片不能超过 15 MB")
            raw.extend(data)
        import asyncio
        try:
            item,hit=await asyncio.to_thread(image_asset,root,raw,title,re.findall(r"[^,，、\s]+",tags),"上传图片")
        except (OSError,ValueError,Image.DecompressionBombError):
            raise HTTPException(422,"请选择有效的 JPG、PNG 或 WebP 图片，限制 2500 万像素")
        return dict(item=item,reused=hit)

    def current(key):
        item=next((i for i in shots(root) if i["id"]==key),None)
        if item is None:
            raise HTTPException(404,"素材不存在或已删除")
        return item

    @app.get("/api/assets/models")
    def models():
        return dict(configured=bailian_image.configured(),models=[
            dict(id=k,label=v[0],price_cny=v[1]) for k,v in bailian_image.MODELS.items()])

    @app.post("/api/assets/edit/{key}")
    def edit(key:str,body:dict):
        title=body.get("title")
        tags=body.get("tags")
        if not isinstance(title,str) or not 1<=len(title.strip())<=100 or not isinstance(tags,list) or len(tags)>30 or any(not isinstance(t,str) or not 1<=len(t.strip())<=80 for t in tags):
            raise HTTPException(422,"名称限 1–100 字，最多 30 个有效标签")
        if not slot.acquire(False):
            raise HTTPException(429,"素材库正在处理其他任务")
        try:
            current(key)
            asset_meta.update(root,key,dict(title=title.strip(),tags=list(dict.fromkeys(t.strip() for t in tags))))
            return current(key)
        finally:
            slot.release()

    @app.post("/api/assets/delete/{key}")
    def delete(key:str,body:dict):
        if body.get("confirm") is not True:
            raise HTTPException(422,"请确认删除")
        if not slot.acquire(False):
            raise HTTPException(429,"素材库正在处理其他任务")
        try:
            current(key)
            asset_meta.update(root,key,dict(deleted=True))
            with closing(sqlite3.connect(db_path)) as db,db:
                db.execute("DELETE FROM stars WHERE id=?",(key,))
            return dict(deleted=True)
        finally:
            slot.release()

    @app.post("/api/assets/preview/save")
    def save_preview(body:dict):
        token=body.get("token")
        if not isinstance(token,str):
            raise HTTPException(422,"无效预览编号")
        if not slot.acquire(False):
            raise HTTPException(429,"素材库正在处理其他任务")
        try:
            value=previews.get(token)
            if not value or time.monotonic()-value[0]>1800:
                previews.pop(token,None)
                raise HTTPException(404,"预览已失效，请重新生成")
            _,raw,prompt,source=value
            item,hit=image_asset(root,raw,prompt[:80],["AI 绘图",prompt[:80]],source)
            if asset_meta.overrides(root).get(item["id"],{}).get("deleted"):
                asset_meta.update(root,item["id"],{"deleted":False})
            previews.pop(token,None)
            return dict(item=item,reused=hit)
        finally:
            slot.release()

    @app.post("/api/assets/prompt")
    def prepare(body:dict):
        text=body.get("prompt")
        if not isinstance(text,str) or not 1<=len(text.strip())<=400:
            raise HTTPException(422,"请先输入素材需求")
        if body.get("online") is True:
            from .scriptgen import ScriptGenerator, ScriptGenError
            from .budget import BudgetExceeded
            import httpx
            gen=ScriptGenerator(root.parent/"generated"/"cache",ledger_path=ledger_path)
            try:
                value,_=gen._call_llm([
                    {"role":"system","content":"Translate the scene into one concise English text-to-image prompt under 60 words. Put subjects, exact count, pose and spatial relationships first. Preserve the setting and historical period. Output only the prompt."},
                    {"role":"user","content":text}],text,"llm_art_prompt")
            except (BudgetExceeded,ScriptGenError,httpx.HTTPError,KeyError,IndexError,ValueError):
                raise HTTPException(422,"在线翻译失败，请检查密钥和预算，或手动输入英文绘图词")
            return {"text":value.strip()}
        try:
            return {"text":local_prompt(text)}
        except ValueError as exc:
            raise HTTPException(422,str(exc))

    @app.post("/api/assets/generate")
    def generate(body:dict):
        prompt=body.get("prompt")
        kind=body.get("kind")
        if not isinstance(prompt,str) or not 1<=len(prompt.strip())<=400 or kind not in ("image","animation","comfy","bailian"):
            raise HTTPException(422,"请输入 1 至 400 字的素材需求")
        if not slot.acquire(False):
            raise HTTPException(429,"有素材正在处理，请稍后再试")
        try:
            if kind=="bailian":
                if body.get("confirm") is not True or body.get("preview") is not True:
                    raise HTTPException(422,"请确认发送至百炼并预览；可能收费")
                model=body.get("model")
                if not isinstance(model,str) or model not in bailian_image.MODELS:
                    raise HTTPException(422,"请选择支持的百炼生图模型")
                try:
                    raw=bailian_image.generate(prompt,model,ledger_path)
                except (bailian_image.ImageError,BudgetExceeded) as exc:
                    raise HTTPException(422,str(exc)) from exc
                return store_preview(raw,prompt,prompt,"百炼 · "+model)
            if kind=="comfy":
                try:
                    visual=body.get("visual") or local_prompt(prompt)
                except ValueError as exc:
                    raise HTTPException(422,str(exc))
                if not isinstance(visual,str) or not 1<=len(visual.strip())<=900 or re.search(r"[一-鿿]",visual):
                    raise HTTPException(422,"请检查英文绘图词，最多 900 字符")
                client=ComfyClient()
                try:
                    client.prepare_web_generation()
                except ComfyError as exc:
                    raise HTTPException(503,str(exc)) from exc
                preview=body.get("preview") is True
                with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
                    result=client.generate(visual,Path(tmp) if preview else root.parent/"materials",
                        width=768,height=432,seed=secrets.randbits(32) if body.get("vary") is True else (739 if "Isaac Newton" in visual else None),
                        lock_path=root.parent/".gpu.lock")
                    raw=Path(result["path"]).read_bytes()
                if preview:
                    return store_preview(raw,prompt,visual,"ComfyUI · SDXL Turbo")
                item,hit=image_asset(root,raw,prompt[:80],["AI 绘图",prompt],"ComfyUI")
            else:
                key=diagrams.identify(prompt)
                if not key:
                    raise HTTPException(422,"当前教学模板支持太阳系、二次函数、正弦函数和自由落体。其他插画可选 ComfyUI。")
                item,hit=diagram(root,key,kind=="animation")
            if asset_meta.overrides(root).get(item["id"],{}).get("deleted"):
                asset_meta.update(root,item["id"],{"deleted":False})
            return dict(item=item,reused=hit)
        except ComfyError:
            raise HTTPException(422,"ComfyUI 已连接，但出图失败。请检查显存、任务队列和 ComfyUI 日志。")
        except (OSError,ValueError,subprocess.SubprocessError):
            raise HTTPException(422,"生成失败，请检查字体、磁盘空间和 FFmpeg")
        finally:
            slot.release()

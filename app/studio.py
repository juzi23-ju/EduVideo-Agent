"""Local lesson import, searchable B-roll shots and reviewable edit decisions."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import threading
import uuid

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse
from PIL import Image, ImageStat

from . import editing
from .knowledge import tag_matches
from .math_checks import check_board
from .storyboard import parse_storyboard

TAGS = {
    "易错点": "易错|注意|误区|千万|别忘",
    "关键条件": "已知|假设|忽略|前提|条件|若|设定",
    "提问": "为什么|如何|多少|[?？]|怎样",
    "例题": "例如|举例|比如|例题",
    "总结": "因此|综上|所以|总结|可得",
    "概念": "称为|叫做|定义|是指",
    "重点": "重点|关键|牢记",
    "动画": "运动|下落|旋转|变化|移动|演示",
}


def classify(text):
    return next((k for k,v in TAGS.items() if re.search(v,text)), "讲解")


def shots(root):
    from .asset_meta import overrides
    changes=overrides(root)
    def visible(item):
        change=changes.get(item["id"],{})
        if change.get("deleted"):
            return None
        return {**item,**change}
    manifest = root / "active-images.json"
    active = json.loads(manifest.read_text(encoding="utf8")) if manifest.is_file() else None
    if active is not None:
        for item in active.values():
            if (row:=visible(item)) is not None:
                yield row
    for path in sorted(root.glob("*/meta.json")):
        data=json.loads(path.read_text(encoding="utf8"))
        if data["kind"]=="asset":
            for item in data["shots"]:
                if active is None or item.get("kind") != "image" or item.get("source"):
                    if (row:=visible(item)) is not None:
                        yield row


def rank(text, items):
    query=text.casefold()
    hits=[]
    for item in items:
        matches={t.casefold() for t in item["tags"] if tag_matches(t,query)}
        if matches:
            hits.append(dict(item, matches=sorted(matches),score=sum(map(len,matches))))
    return sorted(hits,key=lambda r:(-r["score"],r["id"]))[:5]


def manuscript(text,title,items=()):
    if not isinstance(text,str) or not 1<=len(text.strip())<=6000:
        raise ValueError("讲稿须为 1 至 6000 字")
    scenes=[]
    for line in text.splitlines():
        line=line.strip()
        if not line:
            continue
        marker=re.match(r"【(提问|关键条件|例题|易错点|重点|总结|动画|概念|公式|讲解)】",line)
        forced=marker[1] if marker else None
        if marker:
            line=line[marker.end():].strip()
        formula=None
        if forced=="公式":
            parts=re.split("[|｜]",line,maxsplit=1)
            if len(parts)!=2 or not parts[0].strip():
                raise ValueError("公式行请写成【公式】x=2｜所以 x 等于二。")
            formula,line=map(str.strip,parts)
        if not line:
            raise ValueError("标记后缺少讲稿")
        for sentence in ([line] if formula else re.split(r"(?<=[。！？!?；])",line)):
            sentence=sentence.strip()
            if not sentence:
                continue
            if len(sentence)>150:
                raise ValueError("单句超过 150 字，请用句号或换行分段")
            tag=forced or classify(sentence)
            step={"say":sentence}
            if formula:
                step["latex"]=formula
            scene=dict(scene_id=f"s{len(scenes)+1:03}",route="html",
                       template="formula_steps" if formula else "narrative",
                       kicker=tag,title=title,steps=[step])
            if forced=="动画" and sentence.startswith("二次函数演示｜"):
                step["say"]=sentence.split("｜",1)[1].strip()
                scene.update(route="manim",template="parabola_sweep",params={"start_a":.5,"end_a":2})
            elif not formula:
                candidates=rank(sentence,items)
                if candidates:
                    scene["shot"]=candidates[0]["id"]
                    scene["match"]=candidates[0]["matches"]
            scenes.append(scene)
    if not 1<=len(scenes)<=80:
        raise ValueError("请提供 1 至 80 句讲稿")
    raw=dict(title=title, scenes=scenes)
    check_board(parse_storyboard(raw))
    return raw


def shot_path(root,key):
    if not isinstance(key,str) or not re.fullmatch(r"[a-f0-9]{32}-\d{2}",key):
        raise ValueError("视频素材编号无效")
    path=root/key[:32]/(key+".mp4")
    if not path.is_file() and key.endswith("-00"):
        path=path.with_suffix(".jpg")
    if not path.is_file():
        raise ValueError("素材不存在")
    return path


def index_asset(folder,source,meta,tags,vision=None):
    duration=meta["duration"]
    log=editing.ff("-protocol_whitelist","file","-f","mov","-i",source,"-an",
                   "-vf",r"fps=4,scale=320:-2,select=gt(scene\,0.32),showinfo","-f","null","-")
    points=[0.]
    for raw in re.findall(r"pts_time:\s*([0-9.]+)",log):
        t=float(raw)
        if t-points[-1]>=1.0 and duration-t>=1 and len(points)<12:
            points.append(t)
    points.append(duration)
    output=[]
    for i,(start,end) in enumerate(zip(points,points[1:])):
        key=f"{folder.name}-{i:02}"
        length=min(end-start,12.)
        target=folder/(key+".mp4")
        editing.ff("-protocol_whitelist","file","-f","mov","-ss",start,"-i",source,
                   "-t",length,"-an","-vf","scale=960:540:force_original_aspect_ratio=decrease,"
                   "pad=960:540:(ow-iw)/2:(oh-ih)/2,fps=25","-pix_fmt","yuv420p","-c:v","libx264",
                   "-preset","fast",target)
        frame=target.with_suffix(".jpg")
        editing.ff("-ss",length*.5,"-i",target,"-frames:v","1","-vf","scale=480:-2",frame)
        with Image.open(frame) as img:
            r,g,b=ImageStat.Stat(img.convert("RGB")).mean
        brightness=.299*r+.587*g+.114*b
        auto=["明亮" if brightness>155 else "暗调" if brightness<85 else "中等亮度",
              "暖色" if r>b+15 else "冷色" if b>r+15 else "中性色"]
        if vision:
            auto.extend(vision.describe_tags(str(frame)))
        output.append(dict(id=key,start=start,end=round(start+length,3),
                           tags=list(dict.fromkeys(tags+auto)),auto=auto))
    return output


def attach(app, output, ledger_path):
    root=output/"studio"
    root.mkdir(exist_ok=True)
    slot=threading.BoundedSemaphore(1)
    from . import asset_library
    asset_library.attach(app, root, slot, ledger_path)

    def directory(key):
        if not re.fullmatch("[0-9a-f]{32}",key) or not (root/key/"meta.json").is_file():
            raise HTTPException(404,"记录不存在")
        return root/key

    from . import multimodal
    from .budget import BudgetExceeded
    import httpx
    import sqlite3

    def retrieve(action, body, board=None, stop=None):
        if action != "sync" and body.get("confirm") is not True:
            raise HTTPException(422,"请确认发送至百炼")
        if not slot.acquire(False):
            raise HTTPException(429,"素材库正在处理其他任务")
        try:
            if action=="sync":
                return multimodal.sync_images(root)
            index=multimodal.Index(root,ledger_path)
            items=list(shots(root))
            count=index.load(items,create=action=="index")
            if action=="index":
                return dict(indexed=count,total=len(items))
            if board is None:
                query=body.get("query")
                if not isinstance(query,str):
                    raise HTTPException(422,"请输入检索内容")
                return index.search(query)
            from .processes import checkpoint
            for scene in board["scenes"]:
                checkpoint(stop)
                if scene["template"]!="narrative":
                    continue
                hits=index.search(scene["steps"][0]["say"])
                if hits:
                    scene.update(shot=hits[0]["id"],match=hits[0]["matches"])
            return board
        except BudgetExceeded as exc:
            raise HTTPException(422,"已达共享预算上限，已完成的向量会保留") from exc
        except (httpx.HTTPError,ValueError,TypeError,KeyError,IndexError,OSError,sqlite3.Error) as exc:
            raise HTTPException(422,"多模态检索失败，请检查素材、索引、密钥及模型响应，可改用本地标签") from exc
        finally:
            slot.release()

    @app.post("/api/studio/retrieval/{action}")
    def search_assets(action:str,body:dict,request:Request):
        if action not in {"sync","index","search"} or not request.headers.get("content-type","").startswith("application/json"):
            raise HTTPException(422,"操作无效")
        return retrieve(action,body)

    app.state.retrieve=retrieve

    @app.get("/api/studio/shots")
    def catalog(q:str=""):
        items=list(shots(root))
        return rank(q,items) if q.strip() else items

    @app.get("/api/studio/thumb/{key}")
    def thumb(key:str):
        try:
            return FileResponse(shot_path(root,key).with_suffix(".jpg"),media_type="image/jpeg")
        except ValueError:
            raise HTTPException(404,"素材不存在")

    @app.post("/api/studio/upload")
    async def upload(request:Request,kind:str="edit",tags:str="",asr:bool=False,vision:bool=False):
        import asyncio
        import os
        if kind not in ("asset","edit") or request.headers.get("content-type")!="video/mp4":
            raise HTTPException(415,"仅支持 MP4")
        if (asr and kind!="edit") or (vision and kind!="asset") or len(tags)>300:
            raise HTTPException(422,"请检查素材类型及标签")
        if (asr or vision) and not (os.getenv("BAILIAN_API_KEY") or os.getenv("DASHSCOPE_API_KEY")):
            raise HTTPException(422,"未配置模型密钥")
        if not slot.acquire(False):
            raise HTTPException(429,"素材分析或剪辑正在执行")
        folder=output/(".upload-"+uuid.uuid4().hex)
        created=False
        try:
            folder.mkdir()
            created=True
            src=folder/"original.mp4"
            digest=hashlib.sha256()
            limit=250*1024**2
            with src.open("wb") as file:
                async for chunk in request.stream():
                    limit-=len(chunk)
                    if limit<0:
                        raise HTTPException(413,"文件超过 250 MB")
                    file.write(chunk)
                    digest.update(chunk)
            with src.open("rb") as stream:
                header=stream.read(32)
            if len(header)<16 or header[4:8]!=b"ftyp" or header[8:12]==b"qt  ":
                raise HTTPException(422,"需要带 MP4 文件头的视频")
            words=[t for t in re.split(r"[,，、\s]+",tags.strip()) if t][:16]
            digest.update(json.dumps([kind,words,asr,vision]).encode())
            key=digest.hexdigest()[:32]
            dest=root/key
            if (dest/"meta.json").exists():
                return json.loads((dest/"meta.json").read_text(encoding="utf8"))
            stage=folder/key
            stage.mkdir()
            src=src.replace(stage/"original.mp4")
            def analyze():
                meta=dict(editing.probe(src),id=key,kind=kind)
                if kind=="asset":
                    from .vision_review import BailianVisionProvider
                    provider=BailianVisionProvider(output/"vision-cache",ledger_path=ledger_path) if vision else None
                    meta["shots"]=index_asset(stage,src,meta,words,provider)
                else:
                    from .asr_bailian import BailianAsrProvider
                    rows=[]
                    if meta["audio"] and asr:
                        rows=BailianAsrProvider(output/"asr-cache",ledger_path=ledger_path).transcribe(str(src))
                    meta.update(transcript=rows,cuts=editing.suggestions(src,meta,rows))
                (stage/"meta.json").write_text(json.dumps(meta,ensure_ascii=False),encoding="utf8")
                stage.replace(dest)
                return meta
            return await asyncio.to_thread(analyze)
        except (ValueError,RuntimeError,subprocess.SubprocessError,KeyError) as exc:
            raise HTTPException(422,"分析失败，请检查 MP4 格式、模型配置和预算") from exc
        finally:
            import shutil
            try:
                if created and folder.resolve()==output.resolve()/folder.name:
                    shutil.rmtree(folder,ignore_errors=True)
            finally:
                slot.release()

    @app.post("/api/studio/{key}/export")
    def export(key:str,body:dict,request:Request):
        if request.headers.get("content-type","").split(";")[0]!="application/json":
            raise HTTPException(415,"请提交 JSON")
        folder=directory(key)
        meta=json.loads((folder/"meta.json").read_text(encoding="utf8"))
        if meta["kind"]!="edit" or body.get("confirm") is not True or not isinstance(body.get("cuts"),list):
            raise HTTPException(422,"请确认剪辑区间")
        if not slot.acquire(False):
            raise HTTPException(429,"素材分析或剪辑正在执行")
        try:
            clip_id=uuid.uuid4().hex
            dest=folder/clip_id
            cuts=[dict(start=c["start"],end=c["end"]) for c in body["cuts"]]
            edl=editing.export(folder/"original.mp4",meta,cuts,dest)
            video="edit-"+clip_id+".mp4"
            (dest/"edit.mp4").replace(output/video)
            return dict(edl,video=video,export=clip_id,subtitles=(dest/"subtitles.srt").stat().st_size > 0)
        except (TypeError,ValueError,KeyError,subprocess.SubprocessError) as exc:
            raise HTTPException(422,str(exc) if isinstance(exc,ValueError) else "区间格式或编码错误") from exc
        finally:
            slot.release()

    @app.get("/api/studio/{key}/{version}/{name}")
    def download(key:str,version:str,name:str):
        if not re.fullmatch("[a-f0-9]{32}",version) or name not in ("edl.json","subtitles.srt"):
            raise HTTPException(404)
        file=directory(key)/version/name
        if not file.is_file():
            raise HTTPException(404)
        return FileResponse(file,filename=name)

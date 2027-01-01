"""Offline cross-subject smoke run. Uses authored inputs, never cloud services."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

from app.studio import manuscript
from app.compose import _ffmpeg, _ffprobe

ROOT = Path(__file__).resolve().parents[1]


def examples():
    yield "algebra","focus","9:16",manuscript(
        "【动画】二次函数演示｜当二次项系数从零点五增大到二时，观察抛物线的形状。\n"
        "【总结】系数越大，同一高度处的开口越窄。","二次函数的开口")
    for name,title,preset,template,params,say,formula in [
        ("geometry","勾股定理的应用","paper","geometry_triangle",
         dict(ax=0,ay=0,bx=4,by=0,cx=0,cy=3),
         "两条直角边分别长三和四，我们来求斜边的长度。",
         r"BC=\sqrt{3^2+4^2}=5｜根据勾股定理，斜边长为五。"),
        ("physics","自由落体的位移","chalk","vt_graph",dict(v0=0,v=19.6,t=2),
         "忽略空气阻力，小球从静止释放，两秒后速度达到每秒十九点六米。",
         r"s=\frac{1}{2}\times 2\times 19.6=19.6\,\mathrm{m}｜速度时间图像下的三角形面积表示位移，结果是十九点六米。")]:
        board=manuscript("【公式】"+formula,title)
        board["scenes"].insert(0,dict(scene_id="graph",route="manim",template=template,
                                      title=title,params=params,steps=[dict(say=say)]))
        yield name,preset,"16:9",board
    yield "biology","classic","16:9",manuscript(
        "【提问】植物生长所需的有机物从哪里来？\n【概念】绿色植物利用光能，将二氧化碳和水转化为有机物，同时释放氧气。","光合作用")
    yield "history","paper","9:16",manuscript(
        "【提问】蒸汽动力怎样改变了工厂选址？\n【讲解】工厂对河流水力的依赖减弱，可以更靠近煤矿和市场。","工业革命与工厂选址")


def inspect(video, srt, aspect, frame):
    meta=json.loads(subprocess.check_output([_ffprobe(),"-v","error","-show_streams",
                    "-of","json",str(video)],timeout=30))
    v,a=[next(s for s in meta["streams"] if s["codec_type"]==kind) for kind in ("video","audio")]
    duration=float(v["duration"])
    delta=abs(duration-float(a["duration"]))
    times=re.findall(r"(\d\d):(\d\d):(\d\d),(\d{3})",srt.read_text(encoding="utf8"))
    stamps=[int(h)*3600+int(m)*60+int(s)+int(ms)/1000 for h,m,s,ms in times]
    if (not stamps or len(stamps) % 2 or stamps != sorted(stamps)
            or any(start >= end for start, end in zip(stamps[::2], stamps[1::2]))
            or abs(stamps[-1]-duration) > .2 or delta > .15):
        raise RuntimeError(f"timeline mismatch: {video}")
    if (v["width"],v["height"])!=((1080,1920) if aspect=="9:16" else (1920,1080)):
        raise RuntimeError(f"unexpected size: {video}")
    subprocess.run([_ffmpeg(),"-v","error","-xerror","-i",str(video),"-f","null","-"],check=True,timeout=180)
    subprocess.run([_ffmpeg(),"-v","error","-y","-ss",str(min(5.6,duration*.55)),"-i",str(video),
                    "-frames:v","1","-vf","scale=640:540:force_original_aspect_ratio=decrease",
                    str(frame)],check=True,timeout=30)
    return dict(seconds=duration,av_delta=round(delta,4),subtitle_delta=round(abs(stamps[-1]-duration),4),
                width=v["width"],height=v["height"],cues=len(stamps)//2)


def main():
    out=ROOT/"output"/("acceptance-"+uuid.uuid4().hex[:10])
    out.mkdir(parents=True)
    print(out,flush=True)
    env={k:v for k,v in os.environ.items() if k not in {"BAILIAN_API_KEY","DASHSCOPE_API_KEY","EDU_ACCESS_TOKEN"}}
    env["EDU_SCENE_CACHE"]=str(out/"cache")
    results={}
    for name,preset,aspect,board in examples():
        work=out/name
        work.mkdir()
        source=work/"storyboard.json"
        source.write_text(json.dumps(board,ensure_ascii=False),encoding="utf8")
        video=out/(name+".mp4")
        with (work/"run.log").open("wb") as log:
            subprocess.run([sys.executable,"-X","utf8","-m","app.cli",str(source),"--tts","fake",
                "--preset",preset,"--aspect",aspect,"--work",str(work),"--out",str(video)],
                env=env,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=600)
        results[name]=inspect(video,work/"subtitles.srt",aspect,out/(name+".png"))
        print(name,results[name],flush=True)
        (out/"checks.json").write_text(json.dumps(results,indent=2),encoding="utf8")


if __name__=="__main__":
    main()

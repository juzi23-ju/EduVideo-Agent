"""Time ranges are in source seconds. Keep originals and export a new file."""
import json
import math
from pathlib import Path
import re
import subprocess

from .compose import _ffmpeg, _ffprobe
from .subtitles import _ts


def ff(*args, timeout=180):
    return subprocess.run([_ffmpeg(), "-nostdin", "-hide_banner", "-y", *map(str,args)],
                          capture_output=True, check=True, timeout=timeout).stderr.decode(errors="replace")


def probe(path):
    cmd = [_ffprobe(), "-v","error","-protocol_whitelist","file","-f","mov","-show_streams",
           "-show_format","-of","json",str(path)]
    meta = json.loads(subprocess.check_output(cmd, timeout=20, stderr=subprocess.PIPE))
    streams = meta["streams"]
    videos = [s for s in streams if s["codec_type"]=="video"]
    if len(videos)!=1 or videos[0].get("disposition",{}).get("attached_pic") or len(streams)>12:
        raise ValueError("请上传单视频轨 MP4")
    video = videos[0]
    duration = float(meta["format"].get("duration",0))
    if min(video["width"],video["height"])<2 or max(video["width"],video["height"])>4096 or not .3 <= duration <= 1200 or video["width"]*video["height"]>4096*2160:
        raise ValueError("需要 0.3 秒至 20 分钟内、最高 4K 的视频")
    return dict(duration=round(duration,3), width=video["width"],height=video["height"],
                audio=any(s["codec_type"]=="audio" for s in streams))


def silence_ranges(log, duration):
    open_at = None
    for kind,value in re.findall(r"silence_(start|end):\s*([0-9.e+-]+)",log):
        if kind=="start":
            open_at = max(0,float(value))
        elif open_at is not None:
            yield open_at, min(duration,float(value))
            open_at = None
    if open_at is not None:
        yield open_at,duration


def suggestions(path, meta, transcript):
    cuts = []
    if meta["audio"]:
        log = ff("-protocol_whitelist","file","-f","mov","-i",path,"-map","0:a:0","-vn",
                 "-af","silencedetect=noise=-36dB:d=1.1","-f","null","-")
        for a,b in silence_ranges(log, meta["duration"]):
            if b-a>=1.09 and b-a < meta["duration"]-.1:
                cuts.append(dict(start=round(a+.2,3), end=round(b-.2,3), reason="长停顿"))
    previous = ""
    for row in transcript:
        text = re.sub(r"[\s，。！？,.!?、]+","",row["text"])
        reason = ("疑似口头禅" if re.fullmatch(r"(嗯|啊|呃|那个|然后)+",text)
                  else "连续重复句" if text==previous and len(text)>=4 else None)
        previous = text
        if reason:
            cuts.append(dict(start=row["start_ms"]/1000,end=row["end_ms"]/1000,
                             reason=reason,text=row["text"]))
    return sorted(cuts,key=lambda c:c["start"])[:100]


def timeline(duration, cuts):
    if len(cuts)>60:
        raise ValueError("单次最多处理 60 个区间")
    ranges=[]
    for item in cuts:
        a,b=item["start"],item["end"]
        if not all(type(v) in (int,float) and math.isfinite(v) for v in (a,b)) or not 0<=a<b<=duration:
            raise ValueError("删除区间超出原片或起止时间错误")
        ranges.append((a,b))
    cursor=dest=0
    kept=[]
    for a,b in sorted(ranges)+[(duration,duration)]:
        if a>cursor:
            if a-cursor<.08:
                raise ValueError("保留片段不足 80 毫秒，请合并或调整删除区间")
            kept.append(dict(start=cursor,end=a,output=round(dest,6)))
            dest+=a-cursor
        cursor=max(cursor,b)
    if dest<.25:
        raise ValueError("请至少保留 0.25 秒原片")
    return kept


def retime(rows, kept, review=None):
    """Only include words fully retained by a cut. Never guess partial text."""
    result = []
    for row in rows:
        fragments = []
        for span in kept:
            left, right = round(span["start"]*1000), round(span["end"]*1000)
            a, b = max(row["start_ms"], left), min(row["end_ms"], right)
            if b > a:
                fragments.append((a, b, span["output"] - span["start"]))
        if not fragments:
            continue
        start, end = fragments[0], fragments[-1]
        whole = len(fragments)==1 and start[:2] == (row["start_ms"], row["end_ms"])
        if whole:
            pieces = [(start[0]/1000 + start[2], end[1]/1000 + end[2], row["text"])]
        else:
            pieces = []
            words = row.get("words") or []
            uncertain = not words
            for a, b, offset in fragments:
                retained = []
                for w in words:
                    if a <= w["start_ms"] < w["end_ms"] <= b:
                        retained.append(w)
                    elif w["start_ms"] < b and w["end_ms"] > a:
                        uncertain = True
                if retained:
                    pieces.append((retained[0]["start_ms"]/1000+offset,
                                   retained[-1]["end_ms"]/1000+offset,
                                   "".join(w["text"] for w in retained)))
            if uncertain:
                t0, t1 = start[0]/1000+start[2], end[1]/1000+end[2]
                if review is not None:
                    review.append(dict(start=round(t0,3), end=round(t1,3),
                                       source_ms=[row["start_ms"],row["end_ms"]]))
                if not pieces:
                    pieces.append((t0,t1,"[字幕待校对]"))
        for a,b,text in pieces:
            result.append(f'{len(result)+1}\n{_ts(a)} --> {_ts(b)}\n{text}\n')
    return "\n".join(result)


def export(source, meta, cuts, folder):
    kept=timeline(meta["duration"],cuts)
    audio=meta["audio"]
    graph=[]
    refs=[]
    for i,s in enumerate(kept):
        t=f'start={s["start"]:.6f}:end={s["end"]:.6f}'
        graph.append(f"[0:v:0]trim={t},setpts=PTS-STARTPTS[v{i}]")
        refs.append(f"[v{i}]")
        if audio:
            graph.append(f"[0:a:0]atrim={t},asetpts=PTS-STARTPTS[a{i}]")
            refs.append(f"[a{i}]")
    graph.append("".join(refs)+f"concat=n={len(kept)}:v=1:a={int(audio)}[v]"+("[a]" if audio else ""))
    folder.mkdir(parents=True,exist_ok=True)
    dest=folder/"edit.mp4"
    args=["-map","[a]","-c:a","aac"] if audio else []
    ff("-protocol_whitelist","file","-f","mov","-i",source,"-filter_complex",";".join(graph),
       "-map","[v]",*args,"-c:v","libx264","-preset","fast","-pix_fmt","yuv420p",
       "-movflags","+faststart",dest,timeout=900)
    actual=probe(dest)["duration"]
    expected=sum(s["end"]-s["start"] for s in kept)
    if abs(actual-expected)>max(.25,.04*len(kept)):
        raise ValueError("导出时长与剪辑计划偏差过大，请检查原片时间轴")
    edl=dict(original_seconds=meta["duration"],seconds=actual,removed=cuts,kept=kept,
             chapters=[{"time":s["output"],"source":s["start"]} for s in kept])
    captions = retime(meta.get("transcript",[]), kept, edl.setdefault("subtitle_review", []))
    (folder/"edl.json").write_text(json.dumps(edl,ensure_ascii=False,indent=2),encoding="utf8")
    (folder/"subtitles.srt").write_text(captions,encoding="utf8")
    return edl

"""Quota for reconstructable rendered segments only, oldest writes first."""
import json
import os
from pathlib import Path
import re
import stat


def ordinary(path):
    info = path.lstat()
    return not (stat.S_ISLNK(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def maintain(output, quota, apply=False):
    base = Path(output).resolve(strict=True)
    root = base/"scene-cache"
    if type(quota) is not int or quota < 0:
        raise ValueError("无效缓存上限")
    groups=[]
    if root.exists():
        if not ordinary(root) or root.resolve()!=root:
            raise ValueError("缓存目录不可为链接")
        for folder in root.iterdir():
            if not re.fullmatch("[a-f0-9]{64}",folder.name):
                continue
            try:
                if not ordinary(folder) or not folder.is_dir() or folder.resolve().parent!=root:
                    continue
                files=list(folder.iterdir())
                if not all(ordinary(f) and f.is_file() and f.resolve().parent==folder for f in files):
                    continue
                index=folder/"index.json"
                if index not in files or index.stat().st_size>2_000_000:
                    continue
                hashes=json.loads(index.read_text(encoding="utf8"))["hashes"]
                if (not isinstance(hashes,list) or not hashes or
                        not all(isinstance(h,str) and re.fullmatch("[a-f0-9]{64}",h) for h in hashes)):
                    continue
                expected=[index]+[folder/f"{i}.mp4" for i in range(len(hashes))]
                if set(files)!=set(expected):
                    continue
                groups.append((index.stat().st_mtime, sum(f.stat().st_size for f in files),folder,expected))
            except (OSError,ValueError,KeyError,TypeError):
                continue
    total=sum(g[1] for g in groups)
    remaining=total
    selected=0
    for _,size,folder,files in sorted(groups):
        if remaining<=quota:
            break
        if apply:
            if not ordinary(root) or not ordinary(folder) or folder.resolve().parent!=root:
                raise ValueError("缓存路径发生变化")
            for f in files:
                if not ordinary(f) or f.resolve().parent!=folder:
                    raise ValueError("缓存文件发生变化")
                f.unlink()
            folder.rmdir()
        selected+=1
        remaining-=size
    return dict(bytes=total,entries=len(groups),quota=quota,selected=selected,
                reclaimable=total-remaining,applied=apply)


def configured_quota():
    value = os.getenv("EDU_SCENE_CACHE_MB","")
    if not value:
        return None
    if not value.isdecimal() or not 1<=int(value)<=1048576:
        raise ValueError("EDU_SCENE_CACHE_MB 须为 1 至 1048576")
    return int(value)*1024**2

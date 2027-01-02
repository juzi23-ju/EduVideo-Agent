"""Single-image DashScope sync transport. No automatic retry; shared CNY budget."""
import os
import re
from urllib.parse import urlsplit
import httpx
from .budget import BudgetLedger

MODELS = {
    "qwen-image-2.0": ("千问 Image 2.0", 0.20),
    "qwen-image-2.0-pro": ("千问 Image 2.0 Pro", 0.50),
    "wan2.7-image": ("万相 2.7", 0.20),
    "wan2.7-image-pro": ("万相 2.7 Pro", 0.50),
}
class ImageError(RuntimeError):
    pass

def configured():
    return bool(os.getenv("BAILIAN_API_KEY") or os.getenv("DASHSCOPE_API_KEY"))

def generate(prompt, model, ledger_path, *, transport=None):
    if model not in MODELS:
        raise ImageError("请选择支持的百炼生图模型")
    key=os.getenv("BAILIAN_API_KEY") or os.getenv("DASHSCOPE_API_KEY")
    if not key:
        raise ImageError("尚未配置百炼 API Key，请设置 BAILIAN_API_KEY 或 DASHSCOPE_API_KEY")
    price=MODELS[model][1]
    ledger=BudgetLedger(ledger_path)
    ticket=ledger.reserve(price,"image_generation",requires_key=True)
    params={"size":"1280*720","n":1}
    if model.startswith("wan"):
        params["enable_sequential"]=False
    try:
        with httpx.Client(timeout=120,transport=transport,follow_redirects=False) as client:
            r=client.post("https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation",
                          headers={"Authorization":"Bearer "+key},
                          json={"model":model,"input":{"messages":[{"role":"user","content":[{"text":prompt}]}]},
                                "parameters":params})
            if r.status_code != 200:
                if 400<=r.status_code<500:
                    ledger.record(ticket,"image_generation",model,0,status=r.status_code)
                raise ImageError(f"百炼生图请求失败 HTTP {r.status_code}；未自动重试")
            data=r.json()
            if data.get("code") and not data.get("output"):
                ledger.record(ticket,"image_generation",model,0,status="rejected")
                raise ImageError("百炼拒绝生成，请检查模型权限或提示词")
            refs=[i["image"] for choice in data["output"]["choices"]
                  for i in choice["message"]["content"] if i.get("image")]
            if not refs:
                raise ImageError("百炼未返回图像，费用状态待核对")
            count=int(data.get("usage",{}).get("image_count",len(refs)))
            ledger.record(ticket,"image_generation",model,price*max(1,count,len(refs)),image_count=count,
                          request_id=data.get("request_id"))
            # Never send credentials to the output URL; reject non-OSS destinations/redirects.
            url=urlsplit(refs[0])
            if url.scheme!="https" or not url.hostname or not re.fullmatch(r"[a-z0-9-]+\.oss-[a-z0-9-]+\.aliyuncs\.com",url.hostname) or url.port not in (None,443) or url.username or url.password:
                raise ImageError("百炼返回了不受支持的下载地址")
            raw=bytearray()
            with client.stream("GET",refs[0],timeout=60) as download:
                if download.status_code!=200:
                    raise ImageError("生成成功但图片下载失败，费用已记录")
                for chunk in download.iter_bytes():
                    raw.extend(chunk)
                    if len(raw)>15*1024*1024:
                        raise ImageError("图片超过 15 MB，费用已记录")
            return bytes(raw)
    except (httpx.HTTPError,KeyError,TypeError,ValueError) as exc:
        raise ImageError("百炼响应或网络异常；未自动重试，请先核对用量记录") from exc
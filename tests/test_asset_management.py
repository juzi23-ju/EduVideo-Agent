import base64
import io
from pathlib import Path
from PIL import Image
from fastapi.testclient import TestClient
from app.main import create_app
from app import comfyui_client

def png():
    b=io.BytesIO()
    Image.new("RGB",(96,64),"green").save(b,"PNG")
    return b.getvalue()

def test_preview_save_and_manage(tmp_path, monkeypatch):
    calls=[]
    def fake(self, prompt, out_dir, **kw):
        calls.append(prompt)
        p=Path(out_dir)/"test.png"
        p.write_bytes(png())
        return {"path":str(p)}
    monkeypatch.setattr(comfyui_client.ComfyClient,"prepare_web_generation",lambda self: None)
    monkeypatch.setattr(comfyui_client.ComfyClient,"generate",fake)
    with TestClient(create_app(tmp_path)) as c:
        p=c.post("/api/assets/prompt",json={"prompt":"牛顿站在苹果树下"}).json()["text"]
        assert "Isaac Newton" in p and "apple tree" in p
        a=c.post("/api/assets/generate",json={"kind":"comfy","prompt":"牛顿站在苹果树下","visual":p,"preview":True}).json()
        assert a["image"].startswith("data:image/png;base64,")
        assert not c.get("/api/assets").json()
        saved=c.post("/api/assets/preview/save",json={"token":a["token"]})
        assert saved.is_success,saved.text
        key=saved.json()["item"]["id"]
        assert len(calls)==1
        assert c.post("/api/assets/preview/save",json={"token":a["token"]}).status_code==404
        r=c.post("/api/assets/edit/"+key,json={"title":"牛顿故事","tags":["物理","万有引力"]})
        assert r.is_success,r.text
        assert c.get("/api/studio/shots?q=万有引力").json()[0]["id"]==key
        assert c.get("/api/assets").json()[0]["title"]=="牛顿故事"
        assert c.post("/api/assets/delete/"+key,json={"confirm":True}).is_success
        assert not c.get("/api/assets").json()
        assert not c.get("/api/studio/shots").json()
        assert c.get("/api/studio/thumb/"+key).is_success # historical work still references media
    with TestClient(create_app(tmp_path)) as c:
        assert not c.get("/api/assets").json()
        assert not c.get("/api/studio/shots").json()

def test_cloud_requires_consent_and_budget(tmp_path, monkeypatch):
    monkeypatch.delenv("BAILIAN_API_KEY",raising=False)
    monkeypatch.delenv("DASHSCOPE_API_KEY",raising=False)
    with TestClient(create_app(tmp_path)) as c:
        models=c.get("/api/assets/models").json()["models"]
        assert len(models)>=4
        r=c.post("/api/assets/generate",json={"kind":"bailian","model":"qwen-image-2.0","prompt":"牛顿站在苹果树下","preview":True})
        assert r.status_code==422
        r=c.post("/api/assets/generate",json={"kind":"bailian","model":"qwen-image-2.0","prompt":"牛顿站在苹果树下","preview":True,"confirm":True})
        assert r.status_code==422
        assert not c.get("/api/assets").json()
def test_bailian_transport_single_image_and_budget(tmp_path,monkeypatch):
    import json
    import httpx
    import pytest
    from app.bailian_image import generate, MODELS
    from app.budget import BudgetLedger, BudgetExceeded
    monkeypatch.setenv("BAILIAN_API_KEY","mock-key-for-offline-tests")
    requests=[]
    def respond(request):
        requests.append(request)
        if request.method=="POST":
            payload=json.loads(request.content)
            assert payload["parameters"]["n"]==1
            assert payload["input"]["messages"][0]["content"]==[{"text":"牛顿站在苹果树下"}]
            assert request.headers["authorization"]=="Bearer mock-key-for-offline-tests"
            return httpx.Response(200,json={"output":{"choices":[{"message":{"content":[{"image":"https://dashscope-result-bj.oss-cn-beijing.aliyuncs.com/mock.png"}]}}]},"usage":{"image_count":1},"request_id":"offline"})
        assert request.method=="GET" and "authorization" not in request.headers
        return httpx.Response(200,content=png())
    transport=httpx.MockTransport(respond)
    for model,(_,price) in MODELS.items():
        ledger=tmp_path/(model+".json")
        assert generate("牛顿站在苹果树下",model,ledger,transport=transport)==png()
        assert BudgetLedger(ledger).total_estimated_cny()==price
        assert not BudgetLedger(ledger).snapshot().get("pending")
    ledger=tmp_path/"cap.json"
    budget=BudgetLedger(ledger)
    ticket=budget.reserve(.9,"previous")
    budget.record(ticket,"previous","offline",.9)
    count=len(requests)
    with pytest.raises(BudgetExceeded):
        generate("牛顿站在苹果树下","qwen-image-2.0",ledger,transport=transport)
    assert len(requests)==count

def test_bailian_timeout_never_resubmits(tmp_path,monkeypatch):
    import httpx
    import pytest
    from app.bailian_image import generate, ImageError
    from app.budget import BudgetLedger
    monkeypatch.setenv("BAILIAN_API_KEY","offline-test")
    calls=[]
    def fail(request):
        calls.append(request)
        raise httpx.ReadTimeout("offline simulated timeout",request=request)
    ledger=tmp_path/"ledger.json"
    with pytest.raises(ImageError,match="未自动重试"):
        generate("测试","qwen-image-2.0",ledger,transport=httpx.MockTransport(fail))
    assert len(calls)==1
    assert len(BudgetLedger(ledger).snapshot()["pending"])==1
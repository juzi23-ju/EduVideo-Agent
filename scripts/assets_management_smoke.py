"""Isolated browser smoke for the asset library; no external API or GPU."""
import io
import threading
import time
import uuid
from pathlib import Path
from PIL import Image
import uvicorn
from playwright.sync_api import sync_playwright
from app.main import create_app
from app.comfyui_client import ComfyClient

def main():
    folder=Path(".tmp")/("assets-ui-"+uuid.uuid4().hex[:8])
    calls=[]
    def fake(self,prompt,out_dir,**kwargs):
        calls.append(prompt)
        p=Path(out_dir)/"preview.png"
        Image.new("RGB",(768,432),"navy").save(p)
        return {"path":str(p)}
    ComfyClient.prepare_web_generation=lambda self:None
    ComfyClient.generate=fake
    server=uvicorn.Server(uvicorn.Config(create_app(folder.resolve()),host="127.0.0.1",port=0,log_level="warning"))
    thread=threading.Thread(target=server.run,daemon=True);thread.start()
    try:
        for _ in range(100):
            if server.started:break
            time.sleep(.1)
        url="http://127.0.0.1:"+str(server.servers[0].sockets[0].getsockname()[1])
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page(viewport={"width":1200,"height":880})
            page.set_default_timeout(15000)
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(url+"/assets")
            page.click("#generate");page.select_option("#kind","bailian")
            page.wait_for_function("document.querySelector('#model').options.length===4")
            assert "¥" in page.locator("#modelCost").inner_text()
            page.select_option("#kind","comfy")
            page.fill("#prompt","牛顿站在苹果树下")
            page.click("#translate");page.wait_for_function("document.querySelector('#visual').value.includes('Isaac Newton')")
            page.click("#submit");page.wait_for_selector("#draftImage",state="visible")
            assert page.evaluate("document.getElementById('grid').children.length")==0
            page.click("#reroll");page.wait_for_function("!document.querySelector('#saveDraft').disabled")
            page.click("#saveDraft");page.wait_for_selector("#detail",state="visible")
            assert len(calls)==2
            page.click("#editAsset");page.fill("#editName","测试牛顿");page.fill("#editTags","物理、万有引力")
            page.click("#saveEdit");page.wait_for_function("document.querySelector('#detailStatus').textContent.includes('已保存')")
            assert page.locator("#name").inner_text()=="测试牛顿"
            page.once("dialog",lambda d:d.accept())
            page.click("#deleteAsset");page.wait_for_function("document.getElementById('grid').children.length===0")
            page.reload();page.wait_for_function("document.querySelector('#status').textContent.includes('暂无')")
            assert not errors,errors
            browser.close()
            print("PASS: browser model list, prompt conversion, preview/reroll/save, edit/delete/reload")
    finally:
        server.should_exit=True;thread.join(5)

if __name__=="__main__": main()
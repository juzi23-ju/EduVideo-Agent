"""Verify material creation, selection, and silent export without calling a model."""
import threading
import time
import uuid
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright

from app.main import create_app


def main():
    folder=Path(".tmp")/("assets-"+uuid.uuid4().hex[:8])
    server=uvicorn.Server(uvicorn.Config(create_app(folder.resolve()),host="127.0.0.1",port=0,log_level="warning"))
    thread=threading.Thread(target=server.run,daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(.1)
    url="http://127.0.0.1:"+str(server.servers[0].sockets[0].getsockname()[1])
    print(folder,flush=True)
    try:
        with sync_playwright() as pw:
            page=pw.chromium.launch().new_page()
            page.set_default_timeout(12000)
            page.on("pageerror",lambda e:print(e,flush=True))
            page.goto(url+"/assets")
            for kind in ("image","animation"):
                page.click("#generate")
                page.select_option("#kind",kind)
                page.click("#examples button")
                page.click("#submit")
                page.wait_for_selector("#detail",timeout=45000)
                page.click("#close")
            page.click(".star")
            page.click("[data-tab=favorite]")
            page.wait_for_selector(".star[aria-pressed=true]")
            page.click(".preview")
            page.click("#use")
            page.wait_for_selector("#attachment button")
            page.fill("#prompt","太阳系有八颗行星。")
            page.click("#send")
            page.wait_for_selector(".scene textarea")
            page.click(".primary")
            page.wait_for_selector(".scene video")
            page.click(".primary")
            page.wait_for_selector(".style")
            page.click(".primary")
            page.select_option("#thread select","silent")
            page.click(".primary")
            page.wait_for_selector("#thread video",timeout=60000)
            assert list(folder.glob("*.mp4"))
            print("assets workflow passed")
    finally:
        server.should_exit=True
        thread.join(5)


if __name__=="__main__":
    main()

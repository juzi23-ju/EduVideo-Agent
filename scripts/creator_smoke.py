"""Offline browser checks against a separate workspace, no paid services."""
import threading
import time
from pathlib import Path
import uuid
import uvicorn
from playwright.sync_api import sync_playwright
from app.main import create_app


def main():
    folder = Path(".tmp") / ("creator-" + uuid.uuid4().hex[:8])
    server = uvicorn.Server(uvicorn.Config(create_app(folder.resolve()), host="127.0.0.1",
                                          port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(.1)
    url = "http://127.0.0.1:" + str(server.servers[0].sockets[0].getsockname()[1])
    try:
        with sync_playwright() as pw:
            page = pw.chromium.launch().new_page(viewport={"width":1360,"height":820})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.set_default_timeout(7000)
            page.goto(url)
            for section in ("assets", "stats", "library"):
                page.goto(url + "/studio#" + section)
                page.wait_for_selector("#" + section + ("" if section == "library" else "Panel"))
                assert not page.is_visible("#create")
            page.goto(url)
            page.set_viewport_size({"width":375,"height":800})
            page.reload()
            assert page.locator("#send").bounding_box()["x"] < 345
            page.set_viewport_size({"width":1360,"height":820})
            page.reload()
            page.screenshot(path=".tmp/creator.png")
            page.click("#semi")
            page.click("#sample")
            page.click("#choices button")
            page.click("#send")
            page.wait_for_selector(".scene textarea")
            page.locator(".scene textarea").first.fill("我们来观察一个圆。")
            page.click(".primary")
            page.wait_for_selector(".scene input")
            page.reload()
            page.click("#history button")
            page.wait_for_selector(".scene input")
            page.click(".primary")
            page.locator(".style button").nth(1).click()
            page.click(".primary")
            page.click("#trace")
            assert "等待审批" in page.inner_text("#graph")
            page.click(".primary")
            page.wait_for_selector("video, #thread .card p:has-text('失败')",timeout=180000)
            assert page.locator("video").count(), page.inner_text("#thread")
            assert "脚本确认" in page.inner_text("#graph")
            page.click("#playback")
            page.click("#playback")
            print("approval render passed", flush=True)
            page.click("#close")
            page.click("#create")
            page.click("#auto")
            page.click("#sample")
            page.click("#choices button")
            page.click("#send")
            page.wait_for_selector("video, #thread .card p:has-text('失败')",timeout=180000)
            assert page.locator("video").count(), page.inner_text("#thread")
            page.fill("#prompt", "换成黑板风格")
            page.click("#semi")
            page.click("#send")
            page.wait_for_selector(".style .selected")
            assert "黑板课堂" in page.inner_text(".style .selected")
            assert not errors, errors
            print("automatic render passed")
    finally:
        server.should_exit = True
        thread.join(5)


if __name__ == "__main__":
    main()

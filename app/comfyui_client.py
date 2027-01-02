"""ComfyUI image generation client (batch5, feature only).

Talks to a locally running ComfyUI (default http://127.0.0.1:8188,
SDXL Turbo checkpoint already on Juzi) over its HTTP API:
health check -> submit txt2img workflow -> poll history -> download
the output image into output/materials/ and optionally register it in
the batch4 material library (description = prompt).

Hard boundaries (local deployment):
- Real image generation runs only on the operator's explicit go-ahead. This
  module is implemented and mock-tested; nothing here auto-starts
  ComfyUI or generates images by itself.
- ensure_running(start=False) is the default: if the service is down
  we raise ComfyNotRunning with the manual start command. Only an
  explicit start=True (CLI --comfyui-start) launches it, hidden and
  listening on 127.0.0.1 only.
- GPU serial constraint: 8GB VRAM is shared with Manim/rendering, so
  generation holds a simple file lock (output/.gpu.lock) and must not
  run concurrently with rendering jobs. The lock is advisory on the
  ComfyUI side; the render pipeline does not take it yet (known gap).

Storyboard scenes referencing generated images come later; this batch
only generates + registers material files.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
import uuid
from pathlib import Path
from typing import Callable

DEFAULT_BASE_URL = os.environ.get("COMFYUI_BASE_URL", "http://127.0.0.1:8188")
DEFAULT_CHECKPOINT = "sd_xl_turbo_1.0_fp16.safetensors"
COMFYUI_ROOT = Path(os.environ.get("COMFYUI_ROOT") or r"D:\AI\ComfyUI\ComfyUI_windows_portable")
DEFAULT_NEGATIVE = "blurry, low quality, distorted text, watermark"
# SDXL Turbo: few steps, cfg ~1.
DEFAULT_STEPS = 4
DEFAULT_CFG = 1.0

START_HINT = (
    "ComfyUI is not reachable at {url}. Start it manually (hidden, "
    "loopback only), e.g. in PowerShell:\n"
    "  Start-Process -WindowStyle Hidden -FilePath "
    f'"{COMFYUI_ROOT}\\python_embeded\\python.exe" '
    f'-ArgumentList "-s","{COMFYUI_ROOT}\\ComfyUI\\main.py",'
    '"--windows-standalone-build","--listen","127.0.0.1","--port","8188" '
    f'-WorkingDirectory "{COMFYUI_ROOT}"\n'
    "or pass --comfyui-start to let the CLI launch it the same way. "
    "Real generation needs the operator's explicit go-ahead."
)


class ComfyError(RuntimeError):
    pass


class ComfyNotRunning(ComfyError):
    pass


def build_workflow(prompt: str, negative: str = DEFAULT_NEGATIVE,
                   width: int = 1024, height: int = 576,
                   steps: int = DEFAULT_STEPS, seed: int = 0,
                   checkpoint: str = DEFAULT_CHECKPOINT,
                   cfg: float = DEFAULT_CFG,
                   filename_prefix: str = "eduvideo") -> dict:
    """ComfyUI API-format txt2img workflow for SDXL Turbo."""
    if not prompt.strip():
        raise ComfyError("prompt must not be empty")
    if width % 8 or height % 8 or not (256 <= width <= 2048) \
            or not (256 <= height <= 2048):
        raise ComfyError("width/height must be multiples of 8 in [256, 2048]")
    if steps < 1:
        raise ComfyError("steps must be >= 1")
    return {
        "1": {"class_type": "CheckpointLoaderSimple",
              "inputs": {"ckpt_name": checkpoint}},
        "2": {"class_type": "CLIPTextEncode",
              "inputs": {"text": prompt, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode",
              "inputs": {"text": negative, "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage",
              "inputs": {"width": width, "height": height, "batch_size": 1}},
        "5": {"class_type": "KSampler",
              "inputs": {"seed": seed, "steps": steps, "cfg": cfg,
                         "sampler_name": "euler", "scheduler": "normal",
                         "denoise": 1.0, "model": ["1", 0],
                         "positive": ["2", 0], "negative": ["3", 0],
                         "latent_image": ["4", 0]}},
        "6": {"class_type": "VAEDecode",
              "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage",
              "inputs": {"filename_prefix": filename_prefix,
                         "images": ["6", 0]}},
    }


class GpuLock:
    """Advisory file lock serializing GPU work (ComfyUI vs rendering)."""

    def __init__(self, lock_path: str | Path, timeout: float = 5.0):
        self.lock_path = Path(lock_path)
        self.timeout = timeout
        self._held = False

    def __enter__(self) -> "GpuLock":
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.time() + self.timeout
        while True:
            try:
                fd = os.open(self.lock_path,
                             os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                self._held = True
                return self
            except FileExistsError:
                if time.time() >= deadline:
                    raise ComfyError(
                        f"GPU lock held ({self.lock_path}); another GPU "
                        "job (ComfyUI/render) may be running. 8GB VRAM "
                        "must stay serial; retry when it finishes.")
                time.sleep(0.2)

    def __exit__(self, *exc) -> None:
        if self._held:
            self.lock_path.unlink(missing_ok=True)
            self._held = False


# Transport: (method, path, json_body|None) -> (status, body_bytes)
Transport = Callable[[str, str, dict | None], tuple[int, bytes]]


class ComfyClient:
    def __init__(self, base_url: str = DEFAULT_BASE_URL,
                 transport: Transport | None = None,
                 sleep: Callable[[float], None] = time.sleep,
                 checkpoint: str = DEFAULT_CHECKPOINT):
        self.base_url = base_url.rstrip("/")
        self._transport = transport or self._httpx_transport
        self._sleep = sleep
        self.checkpoint = checkpoint
        self.client_id = uuid.uuid4().hex

    def _httpx_transport(self, method: str, path: str,
                         body: dict | None) -> tuple[int, bytes]:
        import httpx
        try:
            resp = httpx.request(method, self.base_url + path, json=body,
                                 timeout=30.0, trust_env=False)
        except httpx.ConnectError as exc:
            raise ComfyNotRunning(
                START_HINT.format(url=self.base_url)) from exc
        except httpx.HTTPError as exc:
            raise ComfyError(f"ComfyUI request failed: {exc}") from exc
        return resp.status_code, resp.content

    def _json(self, method: str, path: str,
              body: dict | None = None) -> dict:
        status, raw = self._transport(method, path, body)
        if status != 200:
            raise ComfyError(
                f"ComfyUI {method} {path} -> HTTP {status}: "
                f"{raw[:300]!r}")
        try:
            return json.loads(raw or b"{}")
        except json.JSONDecodeError as exc:
            raise ComfyError(f"ComfyUI {path} returned non-JSON") from exc

    def health(self) -> dict:
        """GET /system_stats; raises ComfyNotRunning if unreachable."""
        stats = self._json("GET", "/system_stats")
        return {"ok": True, "base_url": self.base_url,
                "system": stats.get("system", {}),
                "devices": stats.get("devices", [])}

    def ensure_running(self, start: bool = False,
                       wait_seconds: float = 60.0) -> dict:
        try:
            return self.health()
        except ComfyNotRunning:
            if not start:
                raise
        self._launch()
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            try:
                return self.health()
            except ComfyNotRunning:
                self._sleep(2.0)
        raise ComfyError(
            f"ComfyUI did not come up within {wait_seconds:.0f}s; "
            "check its console/log manually.")

    def prepare_web_generation(self) -> None:
        local = self.base_url in ("http://127.0.0.1:8188", "http://localhost:8188")
        try:
            self.ensure_running(start=local, wait_seconds=120)
        except (ComfyError, OSError) as exc:
            reason = ("ComfyUI 未能启动，请检查便携版安装目录和 8188 端口" if local else
                      "无法连接已配置的 ComfyUI 服务，请先手动启动该服务")
            raise ComfyError(reason) from exc
        try:
            info = self._json("GET", "/object_info/CheckpointLoaderSimple")
            models = info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
        except (ComfyError, KeyError, IndexError, TypeError) as exc:
            raise ComfyError("ComfyUI 已连接，但无法读取模型列表，请检查服务版本") from exc
        if self.checkpoint not in models:
            raise ComfyError(f"ComfyUI 缺少模型 {self.checkpoint}，请检查 models/checkpoints 目录")

    def _launch(self) -> None:
        """Explicit-start only: hidden window, loopback listen."""
        python = COMFYUI_ROOT / "python_embeded" / "python.exe"
        main = COMFYUI_ROOT / "ComfyUI" / "main.py"
        if not python.is_file() or not main.is_file():
            raise ComfyError(f"ComfyUI portable install not found at "
                             f"{COMFYUI_ROOT}")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        subprocess.Popen(
            [str(python), "-s", str(main), "--windows-standalone-build",
             "--listen", "127.0.0.1", "--port", "8188"],
            cwd=str(COMFYUI_ROOT), creationflags=flags,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def submit(self, workflow: dict) -> str:
        data = self._json("POST", "/prompt",
                          {"prompt": workflow, "client_id": self.client_id})
        prompt_id = data.get("prompt_id")
        if not prompt_id:
            raise ComfyError(f"ComfyUI submit returned no prompt_id: {data}")
        return prompt_id

    def poll(self, prompt_id: str, timeout: float = 300.0,
             interval: float = 2.0) -> list[dict]:
        """Wait for history entry; return output image descriptors."""
        deadline = time.time() + timeout
        while True:
            history = self._json("GET", f"/history/{prompt_id}")
            entry = history.get(prompt_id)
            if entry:
                status = entry.get("status", {})
                if status.get("status_str") == "error":
                    raise ComfyError(
                        f"ComfyUI generation failed: "
                        f"{json.dumps(status)[:500]}")
                images = []
                for node_out in (entry.get("outputs") or {}).values():
                    images.extend(node_out.get("images") or [])
                if images:
                    return images
                if status.get("completed"):
                    raise ComfyError("ComfyUI finished with no images")
            if time.time() >= deadline:
                raise ComfyError(
                    f"ComfyUI generation timed out after {timeout:.0f}s "
                    f"(prompt_id={prompt_id}); it may still be queued.")
            self._sleep(interval)

    def download_image(self, image: dict, dest_dir: str | Path) -> Path:
        from urllib.parse import urlencode
        query = urlencode({"filename": image["filename"],
                           "subfolder": image.get("subfolder", ""),
                           "type": image.get("type", "output")})
        status, raw = self._transport("GET", f"/view?{query}", None)
        if status != 200 or not raw:
            raise ComfyError(f"ComfyUI image download failed: HTTP {status}")
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        safe = Path(image["filename"]).name  # strip any path traversal
        dest = dest_dir / safe
        if dest.exists():
            digest = hashlib.sha256(raw).hexdigest()[:8]
            dest = dest_dir / f"{dest.stem}-{digest}{dest.suffix}"
        dest.write_bytes(raw)
        return dest

    def generate(self, prompt: str, out_dir: str | Path,
                 negative: str = DEFAULT_NEGATIVE,
                 width: int = 1024, height: int = 576,
                 steps: int = DEFAULT_STEPS, seed: int | None = None,
                 timeout: float = 300.0,
                 lock_path: str | Path | None = None) -> dict:
        """Full txt2img round-trip under the GPU serial lock."""
        if seed is None:
            seed = int(hashlib.sha256(prompt.encode("utf-8"))
                       .hexdigest()[:8], 16)
        workflow = build_workflow(prompt, negative, width, height,
                                  steps, seed, self.checkpoint)
        lock = GpuLock(lock_path or Path(out_dir).parent / ".gpu.lock")
        with lock:
            self.health()
            prompt_id = self.submit(workflow)
            images = self.poll(prompt_id, timeout=timeout)
            path = self.download_image(images[0], out_dir)
        return {"path": str(path), "prompt": prompt, "negative": negative,
                "width": width, "height": height, "steps": steps,
                "seed": seed, "prompt_id": prompt_id,
                "checkpoint": self.checkpoint}


# 1x1 transparent PNG for the fake client.
_FAKE_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000a49444154789c6360000000020001e221bc3300000000"
    "49454e44ae426082")


class FakeComfyClient:
    """Deterministic zero-cost stand-in for tests/offline use."""

    def __init__(self):
        self.calls: list[dict] = []

    def health(self) -> dict:
        return {"ok": True, "base_url": "fake://comfyui",
                "system": {}, "devices": []}

    def ensure_running(self, start: bool = False,
                       wait_seconds: float = 60.0) -> dict:
        return self.health()

    def generate(self, prompt: str, out_dir: str | Path,
                 negative: str = DEFAULT_NEGATIVE,
                 width: int = 1024, height: int = 576,
                 steps: int = DEFAULT_STEPS, seed: int | None = None,
                 timeout: float = 300.0,
                 lock_path: str | Path | None = None) -> dict:
        workflow = build_workflow(prompt, negative, width, height,
                                  steps, seed or 0)
        self.calls.append({"prompt": prompt, "workflow": workflow})
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:8]
        path = out_dir / f"fake-{digest}.png"
        path.write_bytes(_FAKE_PNG)
        return {"path": str(path), "prompt": prompt, "negative": negative,
                "width": width, "height": height, "steps": steps,
                "seed": seed or 0, "prompt_id": f"fake-{digest}",
                "checkpoint": DEFAULT_CHECKPOINT}

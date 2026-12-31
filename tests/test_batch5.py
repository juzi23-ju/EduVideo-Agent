"""Batch5 ComfyUI client tests: all mock/fake, no service, no images."""
import json

import pytest

from app.comfyui_client import (ComfyClient, ComfyError, ComfyNotRunning,
                                FakeComfyClient, GpuLock, build_workflow)
from app.materials import FakeEmbeddingProvider, MaterialLibrary


def test_workflow_construction():
    wf = build_workflow("a parabola diagram", width=1024, height=576,
                        steps=4, seed=42)
    assert wf["1"]["inputs"]["ckpt_name"].endswith(".safetensors")
    assert wf["2"]["inputs"]["text"] == "a parabola diagram"
    assert wf["4"]["inputs"] == {"width": 1024, "height": 576,
                                 "batch_size": 1}
    ks = wf["5"]["inputs"]
    assert ks["seed"] == 42 and ks["steps"] == 4 and ks["cfg"] == 1.0
    assert ks["positive"] == ["2", 0] and ks["latent_image"] == ["4", 0]
    assert wf["7"]["class_type"] == "SaveImage"
    with pytest.raises(ComfyError):
        build_workflow("  ")
    with pytest.raises(ComfyError):
        build_workflow("x", width=1002, height=576)  # not multiple of 8


class FakeTransport:
    """Scripted ComfyUI HTTP API."""

    def __init__(self, history_rounds=2, fail=False):
        self.history_rounds = history_rounds
        self.fail = fail
        self.calls = []

    def __call__(self, method, path, body):
        self.calls.append((method, path, body))
        if path == "/system_stats":
            return 200, json.dumps(
                {"system": {"comfyui_version": "0.47.0"},
                 "devices": [{"name": "RTX 4060"}]}).encode()
        if path == "/prompt":
            assert body["prompt"]["2"]["inputs"]["text"]
            return 200, json.dumps({"prompt_id": "pid-1"}).encode()
        if path == "/history/pid-1":
            if self.history_rounds > 0:
                self.history_rounds -= 1
                return 200, b"{}"
            if self.fail:
                entry = {"status": {"status_str": "error",
                                    "completed": True}, "outputs": {}}
            else:
                entry = {"status": {"status_str": "success",
                                    "completed": True},
                         "outputs": {"7": {"images": [
                             {"filename": "eduvideo_00001.png",
                              "subfolder": "", "type": "output"}]}}}
            return 200, json.dumps({"pid-1": entry}).encode()
        if path.startswith("/view?"):
            assert "eduvideo_00001.png" in path
            return 200, b"\x89PNG-fake-bytes"
        return 404, b"nope"


def test_generate_round_trip_mock(tmp_path):
    transport = FakeTransport(history_rounds=2)
    client = ComfyClient(transport=transport, sleep=lambda s: None)
    result = client.generate("clean math illustration", tmp_path / "materials",
                             width=1024, height=576, seed=7)
    path = tmp_path / "materials" / "eduvideo_00001.png"
    assert result["path"] == str(path)
    assert path.read_bytes() == b"\x89PNG-fake-bytes"
    assert result["seed"] == 7 and result["prompt_id"] == "pid-1"
    # GPU lock released afterwards.
    assert not (tmp_path / ".gpu.lock").exists()
    paths = [p for _, p, _ in transport.calls]
    assert paths[0] == "/system_stats" and "/prompt" in paths


def test_poll_error_and_timeout():
    client = ComfyClient(transport=FakeTransport(history_rounds=0, fail=True),
                         sleep=lambda s: None)
    with pytest.raises(ComfyError, match="generation failed"):
        client.poll("pid-1", timeout=5)
    client = ComfyClient(transport=FakeTransport(history_rounds=999),
                         sleep=lambda s: None)
    with pytest.raises(ComfyError, match="timed out"):
        client.poll("pid-1", timeout=0, interval=0)


def test_service_not_running_error_has_start_hint():
    def dead(method, path, body):
        raise ComfyNotRunning("hint: Start-Process ... --listen 127.0.0.1")
    client = ComfyClient(transport=dead)
    with pytest.raises(ComfyNotRunning, match="127.0.0.1"):
        client.ensure_running(start=False)


def test_gpu_lock_blocks_concurrent(tmp_path):
    lock_path = tmp_path / ".gpu.lock"
    with GpuLock(lock_path):
        with pytest.raises(ComfyError, match="GPU lock held"):
            with GpuLock(lock_path, timeout=0.1):
                pass
    assert not lock_path.exists()


def test_fake_client_and_material_registration(tmp_path):
    fake = FakeComfyClient()
    result = fake.generate("抛物线示意图", tmp_path / "materials")
    assert fake.calls and fake.calls[0]["prompt"] == "抛物线示意图"
    library = MaterialLibrary(tmp_path / "materials.db",
                              FakeEmbeddingProvider())
    try:
        item = library.add(result["path"], result["prompt"],
                           tags=["comfyui", "generated"], kind="image")
        assert item["kind"] == "image"
        hits = library.search("抛物线", top_k=1)
        assert hits and hits[0]["path"] == result["path"]
    finally:
        library.close()


def test_cli_image_gen_with_fake_client(tmp_path, monkeypatch, capsys):
    from app import cli
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr("app.comfyui_client.ComfyClient",
                        lambda *a, **k: FakeComfyClient())
    rc = cli.main(["--image-gen", "clean geometry illustration",
                   "--image-size", "1024x576", "--embedding", "fake"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["image"]["prompt"] == "clean geometry illustration"
    assert out["material"]["kind"] == "image"
    assert (tmp_path / "output" / "materials").exists()

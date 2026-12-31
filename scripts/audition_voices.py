"""Voice audition: same sentence, three system voices, archived to
output/voice-audition/<voice>.mp3. Budget gate 1 CNY cumulative
(shared ledger output/tts-usage.json). Run after scripts/env.ps1:
  .venv\\Scripts\\python.exe scripts\\audition_voices.py
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.tts_bailian import BailianTtsProvider  # noqa: E402

SAMPLE = "同学们好，今天我们用配方法推导一元二次方程的求根公式，注意判别式决定了根的个数。"
VOICES = ["longxiaochun_v3", "longxiaoxia_v3", "longanyun_v3"]
FALLBACK_MALE = "longanlang_v3"


def main() -> int:
    out_dir = ROOT / "output" / "voice-audition"
    out_dir.mkdir(parents=True, exist_ok=True)
    provider = BailianTtsProvider(
        ROOT / "output" / "tts-cache", budget_cny=1.0,
        ledger_path=ROOT / "output" / "tts-usage.json")
    for voice in VOICES:
        try:
            path = provider.synthesize_sentence(SAMPLE, voice=voice)
        except Exception as exc:
            if voice == "longanyun_v3":
                print(f"{voice} failed ({exc}); trying {FALLBACK_MALE}")
                voice = FALLBACK_MALE
                path = provider.synthesize_sentence(SAMPLE, voice=voice)
            else:
                raise
        dest = out_dir / f"{voice}.mp3"
        shutil.copyfile(path, dest)
        print(f"audition ok: {dest} ({dest.stat().st_size} bytes)")
    print(f"cumulative estimated cost: "
          f"{provider.total_estimated_cny():.4f} CNY (cap 1.00)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# EduVideo Agent P0 Smoke Report

Passed: 7/7

- [x] core_imports: python=3.11.18 exe=D:\Projects\EduVideoAgent\.venv\Scripts\python.exe
- [x] sqlite_fts5_foreign_keys: foreign_keys=1 hit=('教育视频',)
- [x] fastapi_health: HTTP 200 {"status":"ok","service":"eduvideo-agent"}
- [x] ffmpeg_libx264_aac: rc=0 streams=['h264', 'aac'] size=187983
- [x] manim_render_chinese_text: rc=0 duration=2.53s file=D:\Projects\EduVideoAgent\smoke\manim_test.mp4 tail=                                                                    

Animation 1: Create(Axes of 2 submobjects), etc.:   0%|          | 0/1 [00:00<?, ?it/s]
                                                                                       

Animation 2: FadeIn(Text('圆与坐标轴')):   0%|          | 0/1 [00:00<?, ?it/s]
                                                                              

- [x] playwright_chromium_screenshot: size=(1280, 720) bytes=374005
- [x] ffmpeg_combine_manim_html: rc=0 duration=4.53s streams=['h264', 'aac'] tail=] ref P L0: 91.2%  0.9%  6.0%  1.8%  0.1%
[libx264 @ 000001a678bf7cc0] ref B L0: 37.9% 60.6%  1.5%
[libx264 @ 000001a678bf7cc0] ref B L1: 99.1%  0.9%
[libx264 @ 000001a678bf7cc0] kb/s:50.31
[aac @ 000001a678bf8b00] Qavg: 120.000  Tr: 0.0%  TNS(L): 0.0%  TNS(S): 0.0%  M/S: 0.0%  I/S: 0.0%  PNS: 0.0%


- MathTex/LaTeX: not installed (by design, P0 uses Text only)
- ComfyUI generation: not run in this smoke script

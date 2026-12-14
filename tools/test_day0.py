"""Day 0 摸底脚本（S02）：在正式写业务模块前，实测三项外部黑箱能力。

用法示例（在项目根目录运行）：
  python tools/test_day0.py --only ffmpeg   # 摸底 ①：场景阈值切点数 + 快跳抽帧耗时
  python tools/test_day0.py --only asr      # 摸底 ②：本地 faster-whisper 权重 + GPU/cuDNN + 3 支样本转写
  python tools/test_day0.py --only vlm      # 摸底 ③：视觉 API 双无关图真伪 + json_object + usage（需先设 VLM_API_KEY）
  python tools/test_day0.py --only all      # 依次运行全部三项
"""

import argparse
import base64
import gc
import json
import os
import re
import shutil
import site
import subprocess
import time
from pathlib import Path

from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DLL_HANDLES = []


def register_nvidia_dll_dirs() -> None:
    """若当前环境安装了可选 nvidia-* CUDA 包，则在 Windows 下注册其 bin 目录；未安装则静默跳过。"""
    if os.name != "nt" or not hasattr(os, "add_dll_directory"):
        return
    added = []
    for sp in site.getsitepackages():
        nvidia_root = Path(sp) / "nvidia"
        if not nvidia_root.is_dir():
            continue
        for bin_dir in sorted(nvidia_root.glob("*/bin")):
            if bin_dir.is_dir():
                _DLL_HANDLES.append(os.add_dll_directory(str(bin_dir)))
                added.append(str(bin_dir))
    if added:
        os.environ["PATH"] = os.pathsep.join(added) + os.pathsep + os.environ.get("PATH", "")


def resolve_path(path_str: str) -> Path:
    """将 config.json 中的相对路径按项目根目录解析为绝对路径。"""
    p = Path(path_str)
    return p if p.is_absolute() else (PROJECT_ROOT / p)


def load_local_env() -> None:
    """读取项目根目录的本地 .env 文件（若存在），不覆盖已设系统环境变量。"""
    env_file = PROJECT_ROOT / ".env"
    if not env_file.is_file():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, val)


def load_cfg() -> dict:
    """读取根目录 config.json。"""
    cfg_file = PROJECT_ROOT / "config.json"
    return json.loads(cfg_file.read_text(encoding="utf-8"))


def probe_video(ffprobe: Path, video: Path) -> dict:
    """用 ffprobe 读取单个视频的时长、分辨率、是否有音轨。"""
    cmd = [
        str(ffprobe),
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(video),
    ]
    res = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True
    )
    data = json.loads(res.stdout)
    duration = float(data.get("format", {}).get("duration", 0.0))
    v_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    return {
        "name": video.name,
        "path": video,
        "duration": duration,
        "width": int(v_stream.get("width", 0)) if v_stream else 0,
        "height": int(v_stream.get("height", 0)) if v_stream else 0,
        "has_audio": a_stream is not None,
    }


def list_samples(ffprobe: Path) -> list[dict]:
    """扫描 samples/ 目录下的本地视频并探测基础信息。"""
    samples_dir = PROJECT_ROOT / "samples"
    videos = sorted(
        p for p in samples_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".mkv", ".avi", ".webm"}
    )
    return [probe_video(ffprobe, v) for v in videos]


def short_label(name: str, max_len: int = 18) -> str:
    """截短超长文件名方便终端排版打印。"""
    return name if len(name) <= max_len else name[:max_len] + "..."


def run_scene_detect(ffmpeg: Path, video: Path, threshold: float) -> tuple[list[float], float]:
    """执行 PLAN_v2 §3.1 场景检测命令，返回 (切点秒数列表, 耗时秒)。"""
    t0 = time.perf_counter()
    cmd = [
        str(ffmpeg),
        "-hide_banner",
        "-i", str(video),
        "-vf", f"select='gt(scene,{threshold})',showinfo",
        "-fps_mode", "vfr",
        "-f", "null",
        "-",
    ]
    res = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    elapsed = time.perf_counter() - t0
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg 场景检测失败 (code={res.returncode}): {res.stderr[-300:]}")
    # 从 showinfo 日志提取 pts_time:12.345
    cuts = [float(m) for m in re.findall(r"pts_time:([0-9.]+)", res.stderr)]
    return cuts, elapsed


def extract_frame_fast(ffmpeg: Path, video: Path, sec: float, out_jpg: Path, scale_expr: str) -> None:
    """使用 -ss 前置快跳抽单帧 JPEG。"""
    cmd = [
        str(ffmpeg),
        "-hide_banner",
        "-loglevel", "error",
        "-y",
        "-ss", f"{sec:.3f}",
        "-i", str(video),
        "-frames:v", "1",
        "-vf", scale_expr,
        "-q:v", "3",
        str(out_jpg),
    ]
    subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)


def test_ffmpeg(cfg: dict) -> None:
    """摸底 ①：测试多组 scene 阈值切点数 + -ss 前置快跳抽帧耗时 + 竖屏缩放检查。"""
    print("\n" + "=" * 68)
    print("【摸底 ①】FFmpeg 场景切点阈值 & -ss 前置快跳抽帧实测")
    print("=" * 68)

    ffmpeg = resolve_path(cfg["paths"]["ffmpeg"])
    ffprobe = resolve_path(cfg["paths"]["ffprobe"])
    tmp_dir = resolve_path(cfg["paths"]["temp_dir"]) / "day0_ffmpeg"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    samples = list_samples(ffprobe)
    if not samples:
        print("错误：samples/ 目录下未找到视频文件。")
        return

    thresholds = [0.05, 0.08, 0.10, 0.20, 0.30]
    for item in samples:
        print(
            f"\n样本：{short_label(item['name'], 34)} | "
            f"时长 {item['duration']:.1f}s | {item['width']}x{item['height']} | 音轨={item['has_audio']}"
        )
        # 对超长样本也完整跑 5 档阈值，便于论文留存完整对照表
        for th in thresholds:
            cuts, sec = run_scene_detect(ffmpeg, item["path"], th)
            preview = [round(c, 1) for c in cuts[:6]]
            print(f"  scene={th:0.2f} -> 检出 {len(cuts):3d} 个切点 (耗时 {sec:4.2f}s) 前几个={preview}")

    # 抽帧速度与分辨率对比测试：选 1 支横屏 + 1 支竖屏（若有）
    print("\n--- 快跳抽帧 (-ss 前置) 耗时与缩放实测 ---")
    horiz = next((s for s in samples if s["width"] >= s["height"]), samples[0])
    vert = next((s for s in samples if s["height"] > s["width"]), None)

    # 1) 横屏连续抽 10 帧测耗时
    t0 = time.perf_counter()
    step = horiz["duration"] / 11.0
    sizes = []
    for i in range(1, 11):
        ts = min(step * i, max(0.0, horiz["duration"] - 0.2))
        jpg = tmp_dir / f"horiz_{i:02d}.jpg"
        extract_frame_fast(ffmpeg, horiz["path"], ts, jpg, "scale=1280:-2")
        with Image.open(jpg) as im:
            sizes.append((im.size, round(jpg.stat().st_size / 1024, 1)))
    elapsed = time.perf_counter() - t0
    print(
        f"横屏样本 ({short_label(horiz['name'], 24)}) 连续抽 10 帧："
        f"总耗时 {elapsed:.2f}s (均 {elapsed/10*1000:.0f} ms/帧) | 输出尺寸={sizes[0][0]} | 约 {sizes[0][1]} KB/张"
    )

    # 2) 竖屏样本对比：scale=1280:-2 vs 限制最长边 <=1280（防止竖屏被放大成 1280x2276）
    if vert is not None:
        ts = min(vert["duration"] * 0.25, max(0.0, vert["duration"] - 0.2))
        jpg_raw = tmp_dir / "vert_raw.jpg"
        jpg_cap = tmp_dir / "vert_cap.jpg"
        extract_frame_fast(ffmpeg, vert["path"], ts, jpg_raw, "scale=1280:-2")
        # 限制最长边不超过 1280 且不放大原图、保持偶数宽高
        cap_expr = "scale='if(gte(iw,ih),min(1280,iw),-2)':'if(gte(iw,ih),-2,min(1280,ih))'"
        extract_frame_fast(ffmpeg, vert["path"], ts, jpg_cap, cap_expr)
        with Image.open(jpg_raw) as im1, Image.open(jpg_cap) as im2:
            print(
                f"竖屏样本 ({short_label(vert['name'], 24)}, 原 {vert['width']}x{vert['height']})：\n"
                f"  - 原公式 scale=1280:-2     -> {im1.size} ({jpg_raw.stat().st_size/1024:.1f} KB) [注意竖屏会被放大]\n"
                f"  - 最长边限 1280 推荐公式    -> {im2.size} ({jpg_cap.stat().st_size/1024:.1f} KB)"
            )

    shutil.rmtree(tmp_dir, ignore_errors=True)
    print("临时目录 day0_ffmpeg 已清理。")


def test_asr(cfg: dict, clip_sec: int = 90) -> None:
    """摸底 ②：实测本地 faster-whisper 权重、GPU/cuDNN 状态与 3 支样本转写质量。"""
    print("\n" + "=" * 68)
    print("【摸底 ②】本机 faster-whisper 离线权重 + GPU/cuDNN + 样本转写实测")
    print("=" * 68)

    register_nvidia_dll_dirs()
    from faster_whisper import WhisperModel

    ffprobe = resolve_path(cfg["paths"]["ffprobe"])
    ffmpeg = resolve_path(cfg["paths"]["ffmpeg"])
    tmp_dir = resolve_path(cfg["paths"]["temp_dir"]) / "day0_asr"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    model_cfg = cfg["asr"]["model"]
    local_model = resolve_path(model_cfg)
    model_ref = str(local_model) if local_model.exists() else model_cfg
    print(f"使用模型路径：{model_ref}")

    # 1) 优先尝试按配置 (auto -> CUDA int8_float16) 加载并在一小段音频上真跑推理
    samples = list_samples(ffprobe)
    if not samples:
        print("错误：samples/ 目录下未找到视频文件。")
        return

    device = cfg["asr"].get("device", "auto")
    compute_type = cfg["asr"].get("compute_type", "int8_float16")
    vad_filter = cfg["asr"].get("vad_filter", True)

    def load_and_run_once(dev: str, ctype: str, audio_file: Path):
        t_load = time.perf_counter()
        model = WhisperModel(model_ref, device=dev, compute_type=ctype)
        load_sec = time.perf_counter() - t_load
        t_run = time.perf_counter()
        segs_iter, info = model.transcribe(str(audio_file), vad_filter=vad_filter)
        segs = list(segs_iter)  # 关键：生成器必须先消费完毕再释放模型
        run_sec = time.perf_counter() - t_run
        return model, load_sec, run_sec, segs, info

    # 先截取第 1 支样本的前 15 秒做 GPU/cuDNN 冒烟测试（快速暴露缺 DLL 问题）
    probe_wav = tmp_dir / "smoke_15s.wav"
    subprocess.run(
        [
            str(ffmpeg), "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(samples[0]["path"]), "-t", "15",
            "-vn", "-ac", "1", "-ar", "16000", str(probe_wav),
        ],
        check=True,
    )

    active_device = device
    active_ctype = compute_type
    model = None
    try:
        model, load_s, run_s, _, _ = load_and_run_once(device, compute_type, probe_wav)
        print(f"GPU/配置加载成功！device={device}, compute_type={compute_type} (加载 {load_s:.2f}s, 15s冒烟 {run_s:.2f}s)")
    except Exception as exc:
        print(f"[警告] 按配置 (device={device}, compute_type={compute_type}) 推理失败：{exc}")
        print(" -> 自动降级测试 CPU int8 以继续完成样本摸底...")
        active_device = "cpu"
        active_ctype = "int8"
        model, load_s, run_s, _, _ = load_and_run_once(active_device, active_ctype, probe_wav)
        print(f"CPU 降级成功！device=cpu, compute_type=int8 (加载 {load_s:.2f}s, 15s冒烟 {run_s:.2f}s)")

    # 2) 对 samples/ 里的 3 支样本逐个测试（每支最多截前 clip_sec 秒，短片则跑完整）
    for idx, item in enumerate(samples, start=1):
        test_dur = min(item["duration"], float(clip_sec))
        wav_path = tmp_dir / f"sample_{idx}.wav"
        subprocess.run(
            [
                str(ffmpeg), "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(item["path"]), "-t", f"{test_dur:.1f}",
                "-vn", "-ac", "1", "-ar", "16000", str(wav_path),
            ],
            check=True,
        )
        t0 = time.perf_counter()
        segs_iter, info = model.transcribe(str(wav_path), vad_filter=vad_filter)
        segs = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()} for s in segs_iter]
        elapsed = time.perf_counter() - t0
        total_chars = sum(len(s["text"]) for s in segs)

        print(
            f"\n样本 {idx}：{short_label(item['name'], 34)}\n"
            f"  实测区间=前 {test_dur:.1f}s (原长 {item['duration']:.1f}s) | 识别语言={info.language}({info.language_probability:.2f}) | "
            f"耗时={elapsed:.2f}s (实时倍速 {test_dur/max(elapsed,0.01):.1f}x) | 句数={len(segs)} | 总字符={total_chars}"
        )
        for s in segs[:6]:
            print(f"    [{s['start']:05.1f}-{s['end']:05.1f}] {s['text']}")
        if len(segs) > 6:
            print(f"    ... (其余 {len(segs) - 6} 句省略)")

    # 3) 验证显式释放对象与清理临时文件
    del model
    gc.collect()
    shutil.rmtree(tmp_dir, ignore_errors=True)
    print(f"\n模型已 del + gc.collect() 释放（实际运行模式：{active_device}/{active_ctype}），临时目录 day0_asr 已清理。")


def parse_json_safe(raw_text: str) -> dict:
    """安全剥离 <think> 思考块与 Markdown 代码围栏后解析 JSON。"""
    text = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    left = text.find("{")
    right = text.rfind("}")
    if left == -1 or right == -1 or right < left:
        raise ValueError("未找到 JSON 大括号")
    return json.loads(text[left : right + 1])


def encode_jpg_data_url(jpg_path: Path) -> str:
    """将本地 JPEG 编码为 OpenAI 兼容的 base64 Data URL。"""
    b64 = base64.b64encode(jpg_path.read_bytes()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def test_vlm(cfg: dict) -> None:
    """摸底 ③：用 2 张完全无关的真实帧图发同 1 次请求，核验多图理解真伪、json_object 与 usage。"""
    print("\n" + "=" * 68)
    print("【摸底 ③】视觉 API 双无关图真伪 + json_object + usage 实测")
    print("=" * 68)

    from openai import OpenAI

    api_cfg = cfg["api"]
    env_name = api_cfg.get("api_key_env", "VLM_API_KEY")
    api_key = os.environ.get(env_name, "").strip()
    base_url = api_cfg.get("base_url", "").strip()
    model_id = api_cfg.get("model", "").strip()

    if not api_key:
        print(f"未检测到 {env_name}！请任选其一配置后再运行：")
        print(f'  方式 A（推荐）：在项目根目录新建 .env 文件（Git 已忽略），写入：{env_name}=你的真实Key')
        print(f'  方式 B（临时）：在当前 PowerShell 运行 $env:{env_name}="你的真实Key"')
        print(r'然后执行：F:\anconda\envs\graduationproject\python.exe "D:\graduation project\tools\test_day0.py" --only vlm')
        raise SystemExit(2)

    ffmpeg = resolve_path(cfg["paths"]["ffmpeg"])
    ffprobe = resolve_path(cfg["paths"]["ffprobe"])
    tmp_dir = resolve_path(cfg["paths"]["temp_dir"]) / "day0_vlm"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    samples = list_samples(ffprobe)
    if len(samples) < 2:
        print("错误：需要至少 2 支不同视频样本来抽取完全无关的双图。")
        return

    # 故意挑选 2 支风格完全无关的样本（如吴恩达课程 + 范小勤跑步）各抽 1 张图
    cap_expr = "scale='if(gte(iw,ih),min(1280,iw),-2)':'if(gte(iw,ih),-2,min(1280,ih))'"
    img1 = tmp_dir / "unrelated_1.jpg"
    img2 = tmp_dir / "unrelated_2.jpg"
    extract_frame_fast(ffmpeg, samples[0]["path"], min(60.0, samples[0]["duration"] * 0.3), img1, cap_expr)
    extract_frame_fast(ffmpeg, samples[1]["path"], min(20.0, samples[1]["duration"] * 0.3), img2, cap_expr)
    print(f"图 1 来源：{short_label(samples[0]['name'], 30)} ({img1.stat().st_size/1024:.1f} KB)")
    print(f"图 2 来源：{short_label(samples[1]['name'], 30)} ({img2.stat().st_size/1024:.1f} KB)")
    print(f"目标接口：{base_url} | model={model_id}")

    client = OpenAI(base_url=base_url, api_key=api_key, timeout=api_cfg.get("timeout_cloud", 90))

    prompt = (
        "下面提供了两张图片（图1和图2）。请分别仔细观察两张图，只输出合法 JSON（不要多余文字）：\n"
        '{"image_1": "一句话描述图1画面", "text_1": "图1里清晰可见的文字，没有则空字符串", '
        '"image_2": "一句话描述图2画面", "text_2": "图2里清晰可见的文字，没有则空字符串", '
        '"same_video": false}'
    )
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": encode_jpg_data_url(img1)}},
                {"type": "image_url", "image_url": {"url": encode_jpg_data_url(img2)}},
            ],
        }
    ]

    # 测试 3A：常规请求（不强制 response_format）
    t0 = time.perf_counter()
    resp = client.chat.completions.create(model=model_id, messages=messages, temperature=0.1)
    elapsed = time.perf_counter() - t0
    raw = resp.choices[0].message.content or ""
    usage = resp.usage
    print(f"\n[测试 3A · 常规双图请求] 耗时={elapsed:.2f}s | 响应 model={resp.model}")
    if usage:
        print(
            f"  usage: prompt_tokens={usage.prompt_tokens}, "
            f"completion_tokens={usage.completion_tokens}, total_tokens={usage.total_tokens}"
        )
    else:
        print("  usage: 接口未返回 usage 字段")
    print(f"  原始输出：{raw}")
    try:
        parsed = parse_json_safe(raw)
        print("  JSON 安全解析：成功 ->", json.dumps(parsed, ensure_ascii=False))
    except Exception as exc:
        print(f"  JSON 安全解析：失败 ({exc})")

    # 测试 3B：探测是否支持 response_format={"type": "json_object"}
    print("\n[测试 3B · json_object 模式兼容性探测]")
    try:
        t1 = time.perf_counter()
        resp2 = client.chat.completions.create(
            model=model_id,
            messages=[{"role": "user", "content": '请严格输出 JSON：{"ok": true, "note": "json_mode_works"}'}],
            response_format={"type": "json_object"},
            temperature=0.0,
        )
        raw2 = resp2.choices[0].message.content or ""
        print(f"  json_object 支持：是 (耗时 {time.perf_counter()-t1:.2f}s) | 输出={raw2.strip()}")
    except Exception as exc:
        print(f"  json_object 支持：否（或网关报错，后续保持 use_json_mode=false 即可）-> {exc}")

    shutil.rmtree(tmp_dir, ignore_errors=True)
    print("\n临时目录 day0_vlm 已清理。")


def main() -> None:
    parser = argparse.ArgumentParser(description="Day 0 摸底实测脚本 (S02)")
    parser.add_argument(
        "--only",
        choices=["all", "ffmpeg", "asr", "vlm"],
        default="all",
        help="选择要运行的摸底项（默认 all）",
    )
    parser.add_argument(
        "--asr-clip-sec",
        type=int,
        default=90,
        help="ASR 摸底时每支样本最多测试前多少秒（默认 90 秒）",
    )
    args = parser.parse_args()

    load_local_env()
    cfg = load_cfg()
    if args.only in ("all", "ffmpeg"):
        test_ffmpeg(cfg)
    if args.only in ("all", "asr"):
        test_asr(cfg, clip_sec=args.asr_clip_sec)
    if args.only in ("all", "vlm"):
        test_vlm(cfg)


if __name__ == "__main__":
    main()

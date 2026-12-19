"""全局配置加载与缓存目录命名模块（S03）。

职责：
1. 自动加载项目根目录的本地私密文件 .env（不覆盖系统已设环境变量）；
2. 读取 config.json，将相对路径按项目根目录解析为绝对路径，并创建运行期目录；
3. 提供 Windows 安全的名称清洗（防超长中文路径与模型名冒号）与上游切片缓存 Key 生成。
"""

import hashlib
import json
import os
import re
from pathlib import Path


# 项目根目录：src/config.py 的上一级的上一级 -> D:\graduation project
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_local_env(env_path: str | Path | None = None) -> None:
    """读取项目根目录 .env 文件并写入当前进程环境变量（已存在则不覆盖）。"""
    if env_path is not None:
        target = Path(env_path)
    else:
        target = PROJECT_ROOT / ".env"
    if not target.is_file():
        return

    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def resolve_path(path_str: str) -> Path:
    """将相对路径按项目根目录解析为绝对路径；若已是绝对路径则原样返回。"""
    p = Path(path_str)
    if p.is_absolute():
        return p
    return PROJECT_ROOT / p


def load_config(config_path: str | Path | None = None, ensure_dirs: bool = True) -> dict:
    """加载 config.json，解析所有项目路径并按需创建 out/_tmp/_gradio 目录。"""
    load_local_env()

    if config_path is not None:
        cfg_file = Path(config_path)
    else:
        cfg_file = PROJECT_ROOT / "config.json"
    cfg = json.loads(cfg_file.read_text(encoding="utf-8"))

    # 1. 解析 paths 区块里的 5 个路径
    paths = cfg.get("paths", {})
    for key in ("work_dir", "temp_dir", "gradio_temp_dir", "ffmpeg", "ffprobe"):
        if paths.get(key):
            paths[key] = str(resolve_path(paths[key]))

    # 2. 解析 asr 区块里的本地权重路径（若本地文件夹存在则转绝对路径；否则保留模型简称如 small）
    asr_cfg = cfg.get("asr", {})
    model_val = asr_cfg.get("model", "")
    if model_val:
        candidate = resolve_path(model_val)
        if candidate.exists():
            asr_cfg["model"] = str(candidate)

    ext_py = asr_cfg.get("external_python", "")
    if ext_py:
        asr_cfg["external_python"] = str(resolve_path(ext_py))

    # 3. 确保运行期输出与中转目录已创建
    if ensure_dirs:
        for dir_key in ("work_dir", "temp_dir", "gradio_temp_dir"):
            if paths.get(dir_key):
                Path(paths[dir_key]).mkdir(parents=True, exist_ok=True)

    return cfg


def get_api_key(cfg: dict) -> str:
    """按 config.json 中配置的环境变量名读取 API Key（读不到返回空字符串）。"""
    env_name = cfg.get("api", {}).get("api_key_env", "VLM_API_KEY")
    return os.environ.get(env_name, "").strip()


def make_safe_name(text: str, max_len: int = 24, fallback: str = "video") -> str:
    """把任意文件名或模型 ID 洗成 Windows 绝对安全的短纯 ASCII 目录名。

    示例：
      - "cn:deepseek-v4.1-flash" -> "cn_deepseek-v4.1-flash"（清掉 Windows 禁止的冒号）
      - "范小勤版沉浸式跑步"       -> "video"（全中文兜底，靠后续 8 位文件哈希防重名）
    """
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", text)
    cleaned = re.sub(r"[_-]*_[_-]*", "_", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("._-")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip("._-")
    if not cleaned:
        return fallback
    return cleaned


def file_sha256_prefix(video_path: str | Path, length: int = 8) -> str:
    """分块计算文件 SHA-256 哈希前 length 位（1 MB/块，大视频不占内存）。"""
    hasher = hashlib.sha256()
    with open(video_path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()[:length]


def build_slice_cache_key(
    video_path: str | Path,
    cfg: dict,
    enable_asr: bool = True,
    asr_engine: str | None = None,
    max_frames: int | None = None,
) -> str:
    """生成上游切片共用缓存目录名 out/<slice_cache_key>/。

    包含全部影响上游切片与字幕结果的参数，保证切换参数或切换 ASR 引擎时缓存严格隔离：
      <截断安全名>_<文件哈希8位>_f<最大帧数>_<asr1_引擎名 或 asr0>_t<阈值百分数>_p<每片帧数>
    """
    path_obj = Path(video_path)
    slice_cfg = cfg.get("slice", {})
    asr_cfg = cfg.get("asr", {})

    safe_stem = make_safe_name(path_obj.stem, max_len=24, fallback="video")
    hash8 = file_sha256_prefix(path_obj, length=8)

    if max_frames is not None:
        eff_max_frames = int(max_frames)
    else:
        eff_max_frames = int(slice_cfg.get("max_frames", 36))
    eff_threshold = int(round(float(slice_cfg.get("scene_threshold", 0.15)) * 100))
    eff_per_slice = int(slice_cfg.get("frames_per_slice", 2))

    if enable_asr:
        if asr_engine:
            raw_engine = asr_engine
        else:
            raw_engine = asr_cfg.get("engine", "faster_whisper")
        safe_engine = make_safe_name(raw_engine, max_len=24, fallback="asr")
        asr_tag = f"asr1_{safe_engine}"
    else:
        asr_tag = "asr0"

    return f"{safe_stem}_{hash8}_f{eff_max_frames}_{asr_tag}_t{eff_threshold}_p{eff_per_slice}"


if __name__ == "__main__":
    # 命令行自检：python -m src.config
    config = load_config()
    print("=== S03 src/config.py 自检 ===")
    print("PROJECT_ROOT :", PROJECT_ROOT)
    print("ffmpeg       :", config["paths"]["ffmpeg"], "| exists =", Path(config["paths"]["ffmpeg"]).is_file())
    print("ffprobe      :", config["paths"]["ffprobe"], "| exists =", Path(config["paths"]["ffprobe"]).is_file())
    print("asr.model    :", config["asr"]["model"], "| exists =", Path(config["asr"]["model"]).exists())
    print("asr.engine   :", config["asr"]["engine"])
    print("api.model    :", config["api"]["model"], "-> safe_dir =", make_safe_name(config["api"]["model"], max_len=40, fallback="model"))
    print("api_key_ready:", bool(get_api_key(config)))

    samples_dir = PROJECT_ROOT / "samples"
    videos: list[Path] = []
    for p in samples_dir.iterdir():
        if p.is_file() and p.suffix.lower() == ".mp4":
            videos.append(p)
    videos.sort()
    print(f"\n--- samples/ 中 {len(videos)} 支视频的 slice_cache_key ---")
    for v in videos:
        k_default = build_slice_cache_key(v, config, enable_asr=True)
        print(f"  {v.name[:26]:<28} -> {k_default}")

    if videos:
        print("\n--- 参数切换隔离性验证（以第 1 支视频为例）---")
        print("  关闭 ASR   :", build_slice_cache_key(videos[0], config, enable_asr=False))
        print("  切 firered :", build_slice_cache_key(videos[0], config, enable_asr=True, asr_engine="firered"))
        print("  改 24 帧   :", build_slice_cache_key(videos[0], config, enable_asr=True, max_frames=24))

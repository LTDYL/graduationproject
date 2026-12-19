# 基于语音识别与多模态大模型的本地视频内容分析系统设计与实现 —— 可执行计划书（v2.2 施工定稿版）

> **版本**：v2.2（施工定稿版，已吸收全部交叉复审排坑） ｜ **日期**：2026-12-09 ｜ **状态**：计划封存，进入 Day 0 摸底
> **适用对象**：高职专科《人工智能技术应用》专业毕业设计（旧版 v1.0 归档见同目录 `PLAN.md`）
> **定位原则**：**产品优先、不为论文倒逼增加冗余代码**。标题中的“本地”指**本地视频文件与本机语音转写处理**（原片不上传云端）；视觉理解默认走云端 OpenAI 兼容接口（`dsflash 1017`，论文注明厂商官方正式型号名），并原生兼容本机 Ollama 纯离线运行。

---

## 0. 一页速览

| 项目 | 内容 |
|---|---|
| **一句话产品定义** | 拖入本地视频 → 自动音画切片与字幕时间戳对齐 → 输出「视频介绍 + 分部分内容讲解 + 切片图文与字幕明细」的 Gradio 桌面工具 |
| **核心输出结构** | ① **视频介绍**（自动判别视频类型 + 全局概括）② **视频内容**（按逻辑整理的第 1 部分、第 2 部分……连贯讲解）③ **切片明细**（时间戳 ↔ 关键帧缩略图 ↔ 唯一归属字幕）④ **AI 证据核查结论与运行统计** |
| **模型与缓存复用** | 主力：**`dsflash 1017`**（OpenAI 兼容识图接口）；切片缓存与模型产物**分层隔离**，项目收尾时直接用本软件切换本机 **Ollama `qwen3.5:9b`** 顺手收集对比数据，**0 额外实验代码** |
| **核心技术路线** | **一维 `cuts` 场景切分 + 字幕停顿吸附** + **本机 `faster-whisper` 转写** + **Map-Reduce 防上下文撑爆** + **固定 1 轮只读证据核查（附可选手动修订按钮）** |
| **编码纪律** | 纯同步串行、纯函数（`def`）+ 字典列表 + `for/if` 基础语法；禁用异步、多线程、复杂类继承与手写 CV 算法（约 600–750 行 Python，学生可逐行读懂并答辩） |
| **排期策略** | **保底阶梯 · 6 周务实排期**（W1–W3 保底 MVP 达成并同步启动论文第 1–3 章；W4 核查功能与排坑缓冲；W5 收尾顺手跑双模型数据并完成第 4–6 章；W6 排版查重与答辩演练） |

---

## 1. 能力边界界定（白盒 vs 黑盒）

### 1.1 作为“黑箱”调用的部分（答辩仅作应用层一句话说明）
- `faster-whisper` 语音模型底层声学与解码原理（黑箱接口：输入视频/音频 → 返回带时间戳句子列表；说明 VAD 用于过滤静音/非人声防止幻觉即可）。
- `dsflash 1017` / `qwen3.5:9b` 多模态大模型内部结构（黑箱接口：OpenAI 兼容协议传图与提示词 → 返回文本与 `usage` 用量）。
- FFmpeg 底层视频编解码机制（封装 3 条固定命令：`ffprobe` 探查、场景检测、`-ss` 前置快跳抽帧）。
- Gradio 前端渲染机制（用少量声明式组件组装界面）。

### 1.2 学生必须看懂并能在答辩讲清的 4 个核心逻辑
1. **自动化切片与音画对齐**：用一维时间点列表 `cuts` 完成“场景切分 + 碎片合并 + 超长段均分吸附字幕停顿”，再按**字幕时间中点唯一归属**生成 `slices.json`。
2. **上下文防撑爆机制（Map-Reduce）**：图片只在单片内消费、用完即丢，汇总阶段只传纯文本笔记，单次请求上下文恒定不随视频变长膨胀。
3. **两阶段提示词工程**：第 1 阶段提取客观切片笔记（以画面清晰文字校正同音错字），第 2 阶段整理为【视频介绍 + 分部分视频内容】。
4. **轻量证据复核与诚实边界**：明确区分“程序硬校验（时间越界/覆盖率）”与“独立审稿查漏段/无据扩写”，并坦诚说明其查不出第一阶段看图误差的边界。

### 1.3 明确不做的范围（写入论文局限性，严防蔓延）
- 模型训练与微调；手写图像差分曲线、pHash 感知哈希、光流、连通域分析。
- 多线程并发池、异步协程、数据库、前后端分离。
- 在线视频爬取、实时视频流、30 分钟以上超长视频压测。
- 二次高清补帧循环（无 `need_hd_check`）与全自主 ReAct Agent 框架。
- **不在正式业务代码里做复杂的跨进程显存调度**（仅保留释放对象与友好报错提示，本地双模型显存协同作为测试期环境操作注意事项，见第 9 节）。

---

## 2. 系统架构与数据流

```text
用户拖入本地视频（Gradio 网页界面；提供「打开历史结果」下拉秒开已有报告）
  │
  ├─► [0. 安全中转]          视频 shutil.copy2 到纯 ASCII 目录 _tmp/（禁用 Windows 软链）
  │
  ├─► [1. 探查 probe.py]     ffprobe（绝对路径）读时长、分辨率、是否有音轨 → meta.json
  │
  ├─► [2. 听声音 asr.py]     有音轨且开启语音 → 本机 faster-whisper（vad_filter=True）
  │                          转成普通列表后立即 del model; gc.collect() 释放显存 → asr.json
  │                          （无音轨/无有效人声自动跳过并过滤经典幻觉词）
  │
  ├─► [3. 切画面 slice.py]   一维 cuts 列表：FFmpeg 场景检测 → 合并碎片 → 长段均分吸附字幕间隙 → 封顶
  │                          每片用「-ss 前置」快跳抽 2 张 1280px 图 + 字幕中点唯一归属对齐
  │                          ★ 上游共用缓存落盘：out/<slice_cache_key>/slices.json + frames/
  │                          ★ 立刻清理 _tmp/ 下的临时视频副本
  │
  ├─► [4. 逐片读懂 vlm.py]   Map 阶段：串行逐片发「当前 1 片（2 张 1280px 图 + 该片字幕）」
  │                          JSON 安全解析（剥 <think> 与围栏）+ 重试 1 次 + 失败率 >50% 中止
  │                          ★ 下游按模型隔离落盘：runs/<safe_model>/slice_notes.json（含耗时与 usage）
  │
  ├─► [5. 整理成文 report.py] Reduce 阶段：按固定格式拼接全部切片纯文本笔记 → 输出【视频介绍 + 视频内容】
  │
  ├─► [6. 轻复核 review.py]  固定 1 轮只读核查（档位 2）：
  │                          ① Python 正则硬查：报告中的 mm:ss 时间戳是否超出视频总时长
  │                          ② 模型独立审稿：对照原始笔记只返回极简 JSON {passed, issues}
  │                          ③ Python 硬编码追加【AI 证据核查结论】与【运行统计行】→ runs/<safe_model>/report.md
  │                          ★ 界面另提供可选手动按钮「按核查意见修订一版」→ 单独纯 Markdown 写 report_revised.md
  ▼
Gradio 页面呈现：
  ① 【视频介绍 + 分部分视频内容 + AI 证据核查结论 + 运行统计】（一键下载 report.md）
  ② 【切片图文与字幕明细】（原生 gr.Gallery / gr.Dataframe 展示本地缩略图与字幕）
```

---

## 3. 核心机制设计（全部排坑定型）

### 3.1 一维 `cuts` 列表切片与字幕中点唯一归属

在抽帧和挂字幕之前，全程只维护一个**递增的一维浮点时间列表 `cuts`**（核心约 45 行基础 Python，白板可手算）：

1. **全局预算先行**：
   - 默认 `max_frames = 36`、`frames_per_slice = 2`，算出 `max_slices = max(1, max_frames // frames_per_slice)`（默认 18 片）。
   - 视频极短（`duration <= min_slice_sec`，默认 `8 s`）时直接设 `cuts = [0.0, duration]` 结束。
2. **提取场景切点**：
   - 命令：`<ffmpeg_path> -hide_banner -i "<视频>" -vf "select='gt(scene,<threshold>)',showinfo" -fps_mode vfr -f null -`
   - 所有 `subprocess.run` 强制使用 `encoding="utf-8", errors="replace"` 解析 stderr，杜绝中文 Windows GBK 崩溃。
   - **关于阈值定位**：`scene` 负责捕捉大转场与画面大幅切换（Day 0 实测 `0.05 / 0.08 / 0.10 / 0.20 / 0.30` 选定初值）；对于同模板白底 PPT 翻页这类像素变化极小的画面，诚实依靠下方第 4 步“最大片长 + 语音停顿切分”兜底。
3. **合并碎片与尾部兜底**：
   - 初始化 `cuts = [0.0]`；遍历切点 `t`，仅当 `t - cuts[-1] >= min_slice_sec`（`8 s`）且 `t < duration` 时 `cuts.append(t)`；最后 `cuts.append(duration)`。
   - 尾部兜底：`if len(cuts) > 2 and cuts[-1] - cuts[-2] < min_slice_sec: cuts.pop(-2)`（1 行合并短尾）。
4. **超长段段内均分 + 吸附字幕停顿（绝不产生新短尾）**：
   - 令 `max_slice_sec = max(45, ceil(duration / max_slices))`。
   - 对每一相邻区间 `[a, b]`，若长度 `L = b - a > max_slice_sec`：先算均分份数 `k = ceil(L / max_slice_sec)`，在 `a + L * j / k`（`j = 1..k-1`）生成目标切点，再在每个目标点 `±5 s` 内寻找最近的相邻字幕间隙落刀，插入 `cuts`。
5. **总数硬封顶**：
   - `while len(cuts) - 1 > max_slices:` 在中间切点 `i in range(1, len(cuts) - 1)` 中找到使 `cuts[i+1] - cuts[i-1]` 最小的 `i`，执行 `cuts.pop(i)`（5 行完成）。*注：因封顶合并导致单片跨场景属于帧预算折中边界，如实写入论文。*
6. **快跳抽帧与字幕中点唯一归属**：
   - 每片 `[start, end]` 在 `25%` 和 `75%` 时刻抽 2 张图（且 `t = min(t, max(0.0, duration - 0.2))` 防片尾抽空）。
   - **抽帧命令（`-ss` 必须置于 `-i` 之前，36 张仅需 ~1.5 秒）**：
     `<ffmpeg_path> -hide_banner -loglevel error -ss <t> -i "<视频>" -frames:v 1 -vf "scale=1280:-2" -q:v 3 "<out.jpg>"`
   - **字幕中点唯一归属（首尾放开，数学上 100% 不丢末句）**：
     - 对每条非空字幕算中点 `mid = (sub.start + sub.end) / 2`；
     - 若总片数 `n == 1`：全部归入唯一片；
     - 否则：第 1 片判 `mid < slice.end`；中间片判 `slice.start <= mid < slice.end`；**最后 1 片只判左界 `mid >= slice.start`（右端不封顶，兼容音轨略长于视频流的常见情况）**。

### 3.2 防上下文撑爆账本

| 阶段 | 单次请求负载 | 估算 Token | 防爆保障 |
|---|---|---|---|
| **Map（逐片读懂）** | 当前 1 片的 **2 张 1280px 图** + 该片字幕 | 约 `2,500 – 9,000` | 图片随请求结束即丢弃，永不跨片累积 |
| **Reduce（汇总成文）** | 全部切片纯文本笔记（`<= 18` 片，无图） | 约 `2,000 – 3,500` | 纯文本体量极小 |
| **Review（1 轮只读审稿）** | 全部切片纯文本笔记 + 报告初稿（无图） | 约 `3,500 – 5,000` | 固定 1 次调用，仅返回极简 JSON `{passed, issues}` |

### 3.3 失败容错与兜底规格（必实现，约 40 行基础代码）

1. **`parse_json_safe(raw_text)`**：先用正则移除 `<think>...</think>` 思考块 → 剥离 ```` ```json ... ``` ```` 代码围栏 → 截取首个 `{` 至末个 `}` → `json.loads()`；若目标 API 支持，可在 `config.json` 开启 `response_format={"type": "json_object"}`。
2. **单片失败降级**：网络超时或 JSON 解析失败时重试 `1` 次；仍失败则该片记录 `ok=false`、`visual=""`、`text_on_screen=""`、`summary="未观察到（调用失败）"`、`error="<简短原因>"`，继续跑下一片不中断。
3. **全局中止保护**：Map 阶段结束后，若失败切片比例 `> 50%`（典型原因：API Key 填错、网络断开、模型未启动），直接中止并向界面弹出清晰报错，绝不拿一堆“未观察到”瞎编假报告。
4. **Whisper 无声幻觉过滤**：开启 `vad_filter=True`；转写完成后若整片仅剩经典 Whisper 幻觉短句（如孤立的“感谢观看”、“谢谢观看”、“字幕由…提供”）或总有效字数 `< 8` 字，视为无有效语音并自动降级为纯视觉模式。
5. **友好报错提示**：捕获 `CUDA out of memory`（提示可释放显存或将 `asr.device` 切为 `cpu`）、连接拒绝（提示检查网络或本地 Ollama 是否启动）、`401/429`（提示检查 Key 或限流），在界面清晰展示。
6. **答辩现场三重兜底**：① 界面「打开历史结果」直接秒开已跑完的真实报告；② 提前录制 2 分钟演示视频防现场彻底断网；③ 可选本机 Ollama 纯离线运行。

---

## 4. 单点路径配置与分层产物目录（轻松换盘、互不覆盖）

所有路径收口至 `config.json`，未来换盘或换机只改这 1 个文件；**Gradio 上传目录独立于 `_tmp/`**，绝不写 C 盘且不与 `verify.py` 冲突：

```json
{
  "paths": {
    "work_dir": "D:/graduation project/out",
    "temp_dir": "D:/graduation project/_tmp",
    "gradio_temp_dir": "D:/graduation project/_gradio",
    "ffmpeg": "bin/ffmpeg.exe",
    "ffprobe": "bin/ffprobe.exe"
  },
  "slice": {
    "max_frames": 36,
    "frames_per_slice": 2,
    "scene_threshold": 0.15,
    "min_slice_sec": 8,
    "image_width": 1280
  },
  "asr": {
    "engine": "faster_whisper",
    "model": "large-v3-turbo",
    "device": "auto",
    "compute_type": "int8_float16",
    "vad_filter": true,
    "external_python": "F:/dshwork/models/asr-shootout/venv/Scripts/python.exe"
  },
  "api": {
    "base_url": "",
    "api_key_env": "VLM_API_KEY",
    "model": "dsflash-1017",
    "use_json_mode": false,
    "timeout_cloud": 90,
    "timeout_local": 180,
    "retries": 1
  },
  "review": {
    "enabled": true,
    "auto_rewrite": false
  }
}
```

> **防 C 盘与防缓存堆积实现**：
> - `src/app.py` 最顶部（**必须在 `import gradio` 之前**）设置 `os.environ["GRADIO_TEMP_DIR"] = config["paths"]["gradio_temp_dir"]`；
> - `gr.Blocks(delete_cache=(3600, 3600))` 开启 Gradio 自动定时清理上传副本；`demo.launch(allowed_paths=[config["paths"]["work_dir"]])` 放行本地帧图目录；
> - `pipeline.py` 在第 3 步抽帧完成后立即删除 `_tmp/` 下自己复制的临时视频文件。

### 项目目录与上下游分层产物布局

```text
D:\graduation project\
├─ PLAN.md                      v1.0 旧版归档
├─ PLAN_v2.md                   本文件（v2.2 最终施工定稿版）
├─ config.json                  全局单点配置（相对路径自动按项目根目录解析）
├─ bin\                         项目自带 FFmpeg 目录（本地含 ffmpeg.exe/ffprobe.exe，Git 忽略 .exe）
│   └─ README.md                换机获取说明
├─ prompts\
│   ├─ slice_note.md            逐片音画消化提示词
│   ├─ report_general.md        通用结构化视频介绍与分部分讲解提示词
│   └─ review.md                固定 1 轮只读证据审稿提示词
├─ src\
│   ├─ config.py                加载 config.json、解析相对路径、生成缓存 key（约 40 行）
│   ├─ probe.py                 ffprobe 读元数据（约 50 行）
│   ├─ asr.py                   ASR 统一调度（自动扫描插件 + 归一化与幻觉过滤，约 45 行）
│   ├─ asr_engines\             约定式热插拔 ASR 插件目录（统一纯函数契约 transcribe）
│   │   └─ faster_whisper.py    MVP 内置默认引擎（VAD + 释放显存；后期可丢入 firered/moss 零改主程序）
│   ├─ slice.py                 一维 cuts 切片 + 快跳抽帧 + 中点字幕对齐（约 130 行）
│   ├─ vlm.py                   OpenAI 兼容串行调用 + parse_json_safe + usage 统计（约 110 行）
│   ├─ report.py                汇总生成初稿 + Python 拼接统计与核查结论（约 80 行）
│   ├─ review.py                6 行正则时间越界检查 + 1 轮审稿 + 可选手动修订（约 70 行）
│   ├─ pipeline.py              串行编排、分层缓存读写与 _tmp 清理（约 90 行）
│   └─ app.py                   Gradio 界面（历史结果秒开 + Gallery 缩略图 + 可选修订按钮，约 140 行）
├─ samples\                     4 支本地测试样本（1–10 分钟）
├─ out\                         产物根目录（上下游分层，换模型绝不覆盖！）
│   └─ <slice_cache_key>\       ★ 上游共用缓存（key 含：截断安全名 + 文件哈希前8位 + max_frames + enable_asr/asr_engine + scene_threshold + frames_per_slice）
│       ├─ meta.json
│       ├─ asr.json
│       ├─ slices.json
│       ├─ frames\              1280px 关键帧 JPEG
│       └─ runs\                ★ 下游模型产物按模型名隔离
│           ├─ dsflash-1017\
│           │   ├─ slice_notes.json
│           │   ├─ report.md
│           │   └─ report_revised.md   （仅在用户手动点击修订后生成）
│           └─ qwen3.5-9b\
│               ├─ slice_notes.json
│               └─ report.md
├─ _tmp\                        程序自身 ASCII 中转目录（切完即清空）
├─ _gradio\                     Gradio 独立上传缓存（定时自动清理，绝不写 C 盘）
└─ tools\
    ├─ test_day0.py             Day 0 摸底脚本
    └─ verify.py                自动验收断言脚本（50 行内）
```

### 核心数据契约

- **`slices.json`**：
```json
{
  "video_name": "demo_course.mp4",
  "slice_cache_key": "demo_course_a1b2c3d4_f36_asr1_faster_whisper_t15_p2",
  "duration": 245.6,
  "has_audio": true,
  "asr_used": true,
  "total_frames": 16,
  "slices": [
    {
      "slice_id": 1,
      "start": 0.0,
      "end": 32.4,
      "frames": [
        {"id": "s01_f1", "t": 8.1, "file": "frames/s01_f1_00081.jpg"},
        {"id": "s01_f2", "t": 24.3, "file": "frames/s01_f2_00243.jpg"}
      ],
      "subtitles": [
        {"start": 1.2, "end": 6.8, "text": "大家好，这节课我们来讲解神经网络的基本结构"}
      ],
      "subtitle_text": "[00:01-00:06] 大家好，这节课我们来讲解神经网络的基本结构"
    }
  ]
}
```

- **`slice_notes.json`**：
```json
[
  {
    "slice_id": 1,
    "start": 0.0,
    "end": 32.4,
    "visual": "讲师展示白底神经网络三层结构示意图。",
    "text_on_screen": "Input Layer / Hidden Layer / Output Layer",
    "summary": "开篇引入神经网络主题，结合示意图说明输入层、隐藏层和输出层。",
    "ok": true,
    "error": null,
    "elapsed_sec": 3.4,
    "usage": {"prompt_tokens": 2840, "completion_tokens": 112}
  }
]
```

- **喂给第 5 步的 `{all_slice_notes_text}` 统一格式（每条必带精确时间戳）**：
```text
[片段 1 | 00:00–00:32] 画面：讲师展示白底神经网络三层结构示意图。｜ 屏幕文字：Input Layer / Hidden Layer / Output Layer ｜ 内容：开篇引入神经网络主题，结合示意图说明输入层、隐藏层和输出层。
[片段 2 | 00:32–01:10] 画面：未观察到（调用失败）｜ 屏幕文字：无 ｜ 内容：未观察到（调用失败）
```

---

## 5. 提示词原文（v2.2 定稿）

### 5.1 逐片消化 `prompts/slice_note.md`

```text
你是专业的视频内容分析助手。下面是视频的第 {slice_id} 个切片（时间：{start_str}–{end_str}）。
系统提供了该时间段的 {frame_count} 张关键帧画面，以及该时间段的语音转写字幕。

【该片段语音字幕】
{subtitle_text_or_none}

【任务】
结合画面与字幕，客观提取该切片内容，只输出合法 JSON（不要加任何多余解释文字）：
{
  "visual": "一句话概括画面中展示了什么场景、人物、操作或图表",
  "text_on_screen": "画面中清晰可见的标题、术语或关键文字；看不清或没有就留空字符串",
  "summary": "结合画面与字幕，用 1–2 句中文说清这一段讲了什么或发生了什么"
}

【规则】
1. 若语音字幕中的英文术语或数字与画面清晰文字不一致（同音错字），以画面文字为准。
2. 看不清的小字直接留空，严禁猜测编造。
```

### 5.2 汇总成文 `prompts/report_general.md`

```text
你是专业的视频讲解整理助手。下面是一支完整视频按时间顺序整理的各切片笔记（视频名：{video_name}，总时长：{duration_str}，共 {slice_count} 个切片）。

请根据这些笔记整理成一份清晰通顺的视频分析报告，严格包含以下两大板块（纯 Markdown 输出，不要输出统计信息）：

## 视频介绍
- **视频类型**：自动判断该视频属于什么类型（如知识课程、软件实操教程、影视解说、产品评测、生活 Vlog、纯画面演示等）。
- **全局概括**：用 100–180 字讲清视频整体讲了什么、核心脉络和主要结论。

## 视频内容
按内容主题逻辑将相邻切片合并，划分为若干部分（部分数量由内容决定，不得超过切片总数 {slice_count}），格式如下：
### 第 1 部分（起止时间，如 00:00–01:25）：本部分小标题
用流畅的中文讲解这一部分的核心内容、关键画面信息或操作步骤（课程类侧重知识点与步骤，解说/叙事类侧重情节推进与画面变化）。

【硬性约束】
1. 只能依据下方切片笔记归纳，严禁编造笔记中未出现的情节、术语、数据或结论。
2. 所有时间范围必须严格来自下方切片起止时间，不可超出总时长 {duration_str}。
3. 若个别切片标记为「未观察到」，不得凭空补全，如实略过或简要说明。

【全片切片笔记】
{all_slice_notes_text}
```

### 5.3 轻量证据审稿 `prompts/review.md`（固定 1 轮只读，绝不嵌长文）

```text
你是严谨的内容核查员。下面提供两份材料：
1. 【原始证据】：视频全部切片的逐段笔记（含时间戳）；
2. 【报告初稿】：根据原始证据生成的视频介绍与分部分讲解。

请对照原始证据逐项核查：
1. 报告初稿是否遗漏了原始证据中的重要切片主题？
2. 报告初稿是否编造了原始证据中完全找不到的专有名词、数字或结论？
3. 报告中标注的时间范围是否明显超出原始证据的时间跨度？

只输出极简合法 JSON（不要输出修订全文，不要加多余解释）：
{
  "passed": true或false,
  "issues": ["问题1（简洁描述；若无问题则返回空数组）"]
}
```

> **结果装配规则（Python 硬编码执行，不由模型生成）**：
> - 程序先用正则 `re.findall(r"\b\d{1,2}:\d{2}\b", draft)` 检查初稿中的时间戳是否超过 `duration + 1` 秒；超界项直接并入 `issues`。
> - `report.md` 末尾由 Python 固定追加两块：`## 核查结论`（通过或列出 `issues`）以及 `--- 统计：模型 <model> ｜ 共 X 个切片 / 成功 Y 个 / 字幕 Z 条 / 耗时 T 秒 / Token 用量 P+C ｜ 核查状态：通过/发现 K 项提示`。
> - 若用户在界面点击**「按核查意见修订一版」**（可选手动触发），单独发 1 次纯 Markdown 请求（将 `issues` 附在 `report_general.md` 后）生成 `report_revised.md`，不覆盖原 `report.md`。

---

## 6. 6 周务实排期（产品优先，论文同步推进）

| 阶段 | 周次 | 本周任务 | 完成判据 | 论文同步进度 |
|---|---|---|---|---|
| **Day 0 摸底** | W1 前 1–2 天 | 找齐 4 支样本 + 跑 `tools/test_day0.py` | ① `dsflash 1017` **两张无关 1280px 图同请求真伪测试**通过（确认两图都被看懂、JSON 合法、记清 `usage` 与官方正式名）；② 测 PPT 与剪辑样本在 `scene=0.05/0.08/0.10/0.20/0.30` 下的切点数 + 测 `-ss` 前置抽帧速度；③ 测 Python 调 `faster-whisper` 正常转写并释放显存；④ 填入 `ffmpeg.exe` / `ffprobe.exe` 绝对路径 | 留存阈值实测数据表 |
| **保底 MVP** | **W1** | `config.py` + `probe.py` + `asr.py` + `slice.py` | 命令行输入中文名视频 → 生成 `out/<key>/slices.json`：一维 `cuts` 切片完整、帧图存在、字幕中点归属不重不漏、`_tmp/` 已清空 | 收集架构与流程图素材 |
| **保底 MVP** | **W2** | `vlm.py` + `report.py` + `pipeline.py` + 提示词打磨 | 调 `dsflash 1017` 逐片读懂并落盘 `runs/<model>/report.md`；跑通 4 支样本（含无声视频自动降级）；验证 50% 失败中止逻辑 | 起草论文第 1–2 章 |
| **保底 MVP** | **W3** | `app.py`（Gradio + 原生 `Gallery` 缩略图 +「打开历史结果」）+ `verify.py` | 拖入视频 → 出图文报告与切片字幕明细 → 一键下载 `.md`；不写 C 盘；`verify.py` 全绿（**★ 保底可交毕设成品完成**） | **完成论文第 1–3 章初稿** |
| **完善与缓冲** | **W4** | `review.py`（正则查越界 + 1 轮只读审稿 + 可选手动修订按钮）+ **整周排坑缓冲** | 报告附带核查结论与运行统计；实测手动修订按钮正常且不覆盖初稿；故意断网/错 Key 验证友好报错提示（若有兴趣可顺手补 1–2 个风格模板 `.md`，不做也不影响） | 完成论文第 4 章实现与截图 |
| **收尾测试** | **W5** | **项目收尾顺手跑双模型表现测试**：直接用本软件复用 `slices.json` 缓存，切本机 Ollama `qwen3.5:9b` 跑 3 支样本收集数据 | `runs/dsflash-1017/` 与 `runs/qwen3.5-9b/` 报告并存可切换；整理两模型耗时、token/费用、画面文字核对（每片核约 10 处、共 30 处，按对/部分对/错三级记录）与可读性对比表 | **完成论文第 5–6 章初稿** |
| **答辩收官** | **W6** | 论文排版查重 + 答辩 PPT + 2 分钟录屏保底 + 答辩演练 | 说明书格式规范、图表齐全；验证「打开历史结果」秒开双模型对比；演练高频答辩问答 | 定稿提交 |

---

## 7. 界面控件与 4 支本地样本

### 7.1 Gradio 界面控件（简洁直观）
1. **上传本地视频** + **「打开历史结果」下拉选择**（支持直接切换同一视频不同模型的历史报告，答辩秒开）
2. **API 配置区**：`base_url` / `api_key` / `model`（预设快捷填入：云端 `dsflash 1017` / 本机 Ollama）
3. **最大抽帧数（`max_frames`）**：滑块 `12–48`，默认 `36`
4. **启用本地语音字幕（`enable_asr`）** + **语音转写引擎（`asr_engine`）**：默认开，下拉选项由 `asr.list_engines()` 自动扫描 `src/asr_engines/` 动态生成（MVP 默认 `faster_whisper`）
5. **启用 1 轮证据核查（`enable_review`）**：默认开
6. **复用本地切片缓存（`reuse_cache`）**：默认开（自动校验完整 `slice_cache_key`）
7. **「按核查意见修订一版」按钮**（结果区下方，发现 `issues` 时可选手动触发）

### 7.2 4 支本地样本（1–10 分钟）
1. **调试短样本（1–2 分钟）**：清晰科普或软件操作短视频。
2. **课程/PPT 样本（4–6 分钟）**：带 PPT/屏幕代码与讲解的教学视频。
3. **影视解说/剪辑样本（5–8 分钟）**：镜头切换频繁的解说视频。
4. **纯无声/纯 BGM 样本（1–2 分钟）**：无人声画面视频（验幻觉过滤与纯视觉降级）。

---

## 8. 自动验收断言（`tools/verify.py`，50 行内）

对指定的 `out/<slice_cache_key>/` 与其下某次 `runs/<model>/` 检查：
1. 上游 `meta.json`、`slices.json` 及下游 `slice_notes.json`、`report.md` 均存在且非空。
2. `1 <= total_frames <= max_frames`，所有帧 JPEG 文件在磁盘真实存在且文件大小 `> 0`。
3. 切片时间严格递增、首尾无缝相接（容差 `0.1 s`）、总覆盖 `[0, duration]`。
4. 若 `asr_used=true`，所有切片内字幕条数之和与 `asr.json` 中非空字幕总数**严格相等**（首尾开区间保护下不重不漏）。
5. `report.md` 包含 `## 视频介绍`、`## 视频内容` 与 Python 拼接的底部统计行；程序自建中转目录 `_tmp/` 下无残留视频副本（不检查独立目录 `_gradio/`）。

---

## 9. 本机环境现状与测试期注意事项（不写入业务代码）

| 项目 | 本机现状 | 注意事项 |
|---|---|---|
| 硬件与存储 | Windows，NVIDIA 12 GB GPU，D 盘剩余约 **1,276 GB**（原 F 盘剩 149 GB） | 路径全由 `config.json` 收口至 D 盘项目目录，日后换盘只改配置 |
| FFmpeg / ffprobe | **已内置于 `D:\graduation project\bin\`**（`n8.1.2` 静态完整版，实测支持 `scdet`/`showinfo`/`select`/`-fps_mode`） | `config.json` 写项目内相对路径 `bin/ffmpeg.exe`；`.gitignore` 忽略 `bin/*.exe` 避开 GitHub 100 MB 限制 |
| Python 与本地 ASR | **`F:\anconda\envs\graduationproject\python.exe`**（独立 conda Python `3.11.18`，已装齐 `openai 3.66`、`gradio 6.33`、`faster-whisper 1.2.1`、`ctranslate2 4.9.2`、`Pillow`、`numpy`） | `faster_whisper` 插件跑完 `del model; gc.collect()`；未装 `nvidia-cudnn` pip 包，Day 0 实测 GPU 跑 Whisper 核验是否缺 cuDNN；后期如需接 `FireRed / MOSS`，经独立环境 `F:\dshwork\models\asr-shootout\venv\Scripts\python.exe` 跨进程调用，严禁硬合入主环境 |
| 首批本地样本 | `samples/` 已就位 3 支（吴恩达英文课 5.33m、范小勤竖屏 BGM 1.38m、黑马中文课 10.20m） | 开发调试期完全够用；收尾测试 `S13` 时再用 FFmpeg 补 1 条 30 秒彻底无音轨短片 |
| 主力云端模型 | `dsflash 1017`（OpenAI 兼容识图接口） | Day 0 跑双无关图真伪测试，确认官方型号名与 `usage` |
| 本机 Ollama 对照环境（**仅 W5 测试时注意，不污染业务代码**） | `qwen3.5:9b`（6.2 GB，当前服务未启动） | 跑本地对比测试前注意 3 件环境操作：① 用 `Modelfile` 固化 `PARAMETER num_ctx 16384`（或设用户环境变量 `OLLAMA_CONTEXT_LENGTH=16384` 后重启 Ollama 并用 `ollama ps` 核实）；② 确认关闭思考模式；③ 12G 显存下如连续跑新视频遇显存紧张，先停/卸载 Ollama 跑完 Whisper（或先用缓存好的 `slices.json` 直接跳过 Whisper！）再调 Ollama |

---

## 10. 变更记录

| 日期 | 版本 | 核心变更 |
|---|---|---|
| 2026-10-21 | v1.0 | 初始方案（见 `PLAN.md`）：纯视觉分段流水线、无 ASR 主干、含 pHash 与 3 并发 |
| 2026-12-09 | v2.0 | 回归「视频介绍 + 分部分讲解」产品形态；本机 `faster-whisper` 请回主干；补 Map-Reduce 与 6 周排期 |
| 2026-12-09 | v2.1 | 吸收首次交叉复审：复核改极简 JSON、字幕改中点归属、增加历史秒开与路径收口、论文前移 W3 |
| 2026-12-09 | v2.2（施工定稿） | 吸收三方复查排坑并定案 3 项取舍：① 上下游产物分层（`runs/<model>/`）+ 补全 `slice_cache_key` 彻底防覆盖与脏读；② 字幕首尾开区间放开防末句丢失；③ 一维 `cuts` 列表均分长段 + FFmpeg `-ss` 前置快跳；④ `_gradio` 移出 `_tmp` 消除验收冲突；⑤ 补齐失败容错、JSON 去 `<think>` 剥壳与 `{all_slice_notes_text}` 契约；⑥ 复核定案为默认只读卡片 + 可选手动修订按钮，产品代码不为论文/本地显存调度增加冗余复杂度 |
| 2026-12-14 | v2.2.1（ASR 插件化与内置 FFmpeg 增补） | 吸收 ASR 调研结论与内置 FFmpeg 方案：① 项目内建 `bin/` 存放 `ffmpeg.exe`/`ffprobe.exe`（`.gitignore` 忽略 `.exe`），`config.json` 写相对路径并由 `src/config.py` 自动解析；② `src/asr.py` 拆为统一调度 + `src/asr_engines/` 约定式热插拔目录（MVP 仅落盘 `faster_whisper.py`，后期可零改主程序接入 `firered`/`moss`）；③ `slice_cache_key` 纳入 `asr_engine` 防切换引擎脏读缓存；④ 同步最新独立 conda Python 3.11.18 与 3 支样本现状 |

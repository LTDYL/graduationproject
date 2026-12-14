# 项目进度记忆与交接白板（PROGRESS.md）

> **用途**：① 防止长会话上下文压缩导致遗忘或跑偏；② 作为全项目顺序线性施工清单；③ 作为跨窗口答疑/接力的唯一交接文档。
> **维护规则**：每完成一个线性步骤（或中途停顿准备开新窗口前），必须先更新本文件顶部快照与步骤勾选状态。**严禁在本文件写入明文 API Key。**

---

## 0. 30 秒交接快照（新窗口 / 压缩恢复先读这里）

| 项 | 当前值 |
|---|---|
| **项目目录** | `D:\graduation project`（远程：`https://github.com/LTDYL/graduationproject.git`，分支 `main`） |
| **施工总蓝图** | `docs/PLAN_v2.md`（v2.2.1 施工定稿版：已增补项目内置 `bin/` FFmpeg 与 `src/asr_engines/` 插件化方案） |
| **当前阶段** | `S01` 环境与内置工具已全部就绪，准备进入 `S02` Day 0 摸底实测 |
| **刚完成步骤** | `S01` 集成内置 `bin/` FFmpeg、同步 `config.json` 与 `PLAN_v2.md`、全绿验收通过 |
| **下一步唯一目标** | `S02` 编写并运行 `tools/test_day0.py`（先讲思路：摸底 `dsflash 1017` 双图能力、FFmpeg 场景阈值、本机 `faster_whisper` 跑 3 支样本与 GPU/cuDNN 检查） |
| **当前停顿/疑问点** | 无（待学生确认后开启 `S02` 第 1 拍） |

### 已确认的本机环境现状（随实测持续更新）
- **操作系统与磁盘**：Windows，12 GB NVIDIA GPU，D 盘剩余约 `1,276 GB`；项目路径 `D:\graduation project` 含空格（纯 ASCII），代码调用外部命令统一使用 Python 列表参数。
- **Python（主环境）**：`F:\anconda\envs\graduationproject\python.exe`（Python `3.11.18`，已装齐 `openai 3.66.0`、`gradio 6.33.0`、`faster_whisper 1.2.1`、`ctranslate2 4.9.2` [识别 1 块 CUDA GPU]、`Pillow 13.0.0`、`numpy 2.4.6`）。注：未装 `torch` 与 `nvidia-cudnn` pip 包，留 `S02` 实测 GPU 跑 Whisper 核验。
- **FFmpeg / ffprobe**：已复制集成至项目内 `D:\graduation project\bin\ffmpeg.exe` 与 `ffprobe.exe`（`n8.1.2-44-20260822` 静态完整版，实测支持 `scdet`/`showinfo`/`select`/`-fps_mode`）；`config.json` 写相对路径 `bin/ffmpeg.exe`，`.gitignore` 已忽略 `bin/*.exe`。
- **首批本地样本（`samples/`）**：已就位 3 支（`.gitignore` 已忽略）：① 吴恩达机器学习（`5.33m`，1620×1080，英音+中字）；② 范小勤版沉浸式跑步（`1.38m`，1080×1920 竖屏，纯动作+BGM）；③ 黑马机器学习（`10.20m`，1920×1080，中文课+超长带符号文件名）。
- **本机高阶 ASR 独立环境（仅 MVP 后可选热插拔）**：`F:\dshwork\models\asr-shootout\venv\Scripts\python.exe`（Python 3.12.4，含 `FireRedASR2-AED` / `MOSS` 权重），严禁合入主环境，后期经插件 `subprocess.run` 跨进程调用。
- **主力视觉 API**：`dsflash 1017`（OpenAI 兼容识图接口，官方型号与双图能力待 `S02` 实测填入）。
- **本地对照模型**：Ollama + `qwen3.5:9b`（在 F 盘，当前未启动，收尾测试阶段再启用）。

---

## 1. 协作铁律与单步“四拍”节奏（所有新窗口必须遵守）

本项目是**高职专科《人工智能技术应用》毕业设计**，学生把 LLM/ASR 当黑箱调用，要求**跟着一步步亲手看懂每个文件**。任何接手本项目的 Agent 必须遵守：

1. **严格线性推进，严禁跳步**：按下方 `S00 → S14` 顺序推进，**每次只聚焦 1 个步骤（通常仅新建 1 个文件）**，禁止一口气批量生成多个业务模块。
2. **每步固定走“四拍”教学节奏**：
   - **第 1 拍 · 先讲思路**：先用大白话讲清本步文件干嘛用、输入/输出是什么、核心函数逻辑是什么（先不动文件）；
   - **第 2 拍 · 确认后落盘**：学生看懂点头（或问完疑惑）后，再写入代码，并保持清晰中文注释；
   - **第 3 拍 · 当场验收**：给一条可立刻执行的验证命令，亲眼看到真实输出通过后再进入下一步；
   - **第 4 拍 · 更新白板打卡**：勾掉本步 `[x]`、记录实测数据、提醒学生可做一次小 `git commit`。
3. **坚守代码简单性红线**：纯同步串行、基础函数 `def` + 列表字典 + `for/if`；**禁止引入**异步 `async/await`、多线程并发池、手写 pHash/光流/差分曲线、复杂类继承框架、跨进程显存调度逻辑。
4. **随时允许停顿答疑**：学生只要对某段代码或概念有疑问，立刻暂停推进，在下方“第 4 节停顿便签”记下坐标，先讲透再继续。

---

## 2. 全项目顺序线性施工总表（S00 → S14）

> 图例：`[x]` 已完成 ｜ `[>]` 进行中 ｜ `[ ]` 未开始

| 编号 | 状态 | 阶段 | 本步新建/修改文件 | 前置 | 本步唯一目标（一句话） | 当场验收判据 |
|---|---|---|---|---|---|---|
| **S00** | `[x]` | 准备 | `docs/PROGRESS.md` | 仓库同步 | 建好进度记忆、协作规矩与线性路线 | 双方确认规矩 |
| **S01** | `[x]` | Day 0 | `bin/` + `.gitignore` + `config.json` + `PLAN_v2.md` | S00 | 内置 FFmpeg 到 `bin/`（Git 忽略 `.exe`）；配置 `bin/` 相对路径与 `asr.engine`；核验新环境依赖与 3 支样本 | `bin/ffmpeg -version` 及 `graduationproject` Python 6 项核心库导入全绿（已通过） |
| **S02** | `[ ]` | Day 0 | `tools/test_day0.py` | S01 | 摸底三件事：① `dsflash 1017` 双无关图同请求真伪与 `usage`；② 真实样本 `scene` 阈值 `0.05–0.30` 切点数 + `-ss` 快跳抽帧；③ 本机 `faster_whisper` 跑 3 支样本与 GPU/cuDNN 检查 | 脚本跑通，实测参数填回 `config.json` 与本文件第 3 节 |
| **S03** | `[ ]` | W1 基础 | `src/config.py` | S02 | 读取 `config.json`、相对路径按项目根目录解析、创建必要目录、生成含 `asr_engine` 且截断长名的 `slice_cache_key` | 命令行测试打印解析后路径与 key 无报错 |
| **S04** | `[ ]` | W1 探查 | `src/probe.py` | S03 | 调 `ffprobe` 读时长、分辨率、有无音轨 → 写 `meta.json` | 对 `samples/` 视频输出正确 `meta.json` |
| **S05** | `[ ]` | W1 听觉 | `src/asr.py` + `src/asr_engines/faster_whisper.py` | S04 | 拆分 ASR 统一调度（`list_engines()` + 动态加载 + 归一化/幻觉过滤）与首个插件 `faster_whisper`（VAD + `del model; gc.collect()`）→ 写 `asr.json` | 有声视频出带时间字幕；无声/纯BGM 正常过滤或跳过 |
| **S06** | `[ ]` | W1 切片 | `src/slice.py` | S04, S05 | 一维 `cuts` 切片（场景检测+防碎+长段均分吸附字幕+封顶）+ 快跳抽帧 + 字幕中点唯一归属 → `slices.json` | 帧图真实存在、时间无缝、字幕条数与 `asr.json` 严格一致 |
| **S07** | `[ ]` | W2 视觉 | `src/vlm.py` | S03, S06 | OpenAI 兼容串行读片 + `parse_json_safe` + 重试降级 + `>50%` 失败中止 + `usage` 统计 → `runs/<model>/slice_notes.json` | 单支样本完整产出 `slice_notes.json` |
| **S08** | `[ ]` | W2 成文 | `src/report.py` | S07 | 拼接 `{all_slice_notes_text}` → 调 `report_general.md` 出【视频介绍+视频内容】→ Python 拼尾部统计 → `runs/<model>/report.md` | 打开 `report.md` 结构完整、阅读通顺 |
| **S09** | `[ ]` | W2 编排 | `src/pipeline.py` | S03–S08 | 串联全流程 + 复制到 `_tmp/` 跑完即清理 + 上下游分层缓存复用 + 进度回调 | 命令行一键跑完有声与无声样本，`_tmp/` 无残留 |
| **S10** | `[ ]` | W3 验收 | `tools/verify.py` | S09 | 50 行内 5 条硬断言（产物/帧数/时间连续/字幕不重不漏/报告结构与 `_tmp` 清空） | 对产物运行 `verify.py` 退出码 0 |
| **S11** | `[ ]` | W3 界面 | `src/app.py` | S09, S10 | Gradio 界面（顶部设 `GRADIO_TEMP_DIR`、上传、`asr_engine` 自动发现下拉框、API 配置、进度、图文报告、`Gallery` 缩略图、下载、`打开历史结果`） | **★ 保底 MVP 达成**：浏览器全流程跑通且不写 C 盘（同步启动论文第 1–3 章；MVP 后可按需加 `firered`/`moss` 热插拔插件） |
| **S12** | `[ ]` | W4 核查 | `src/review.py` + 接入 `pipeline.py`/`app.py` | S11 | Python 正则查时间越界 + 1 轮只读审稿卡片 + 可选手动按钮「按核查意见修订一版」（存 `report_revised.md` 不覆写初稿） | 报告附核查结论；手动修订与友好报错提示实测通过 |
| **S13** | `[ ]` | W5 收尾测试 | 运行测试（不改核心代码） | S12 | 跑齐 4 支样本；复用 `slices.json` 切本地 Ollama `qwen3.5:9b` 顺手记录耗时/用量/30 处屏幕文字对比数据 | `runs/dsflash/` 与 `runs/qwen/` 并存可切换，完成论文第 4–6 章 |
| **S14** | `[ ]` | W6 答辩 | 论文整理 + 录屏 + 问答稿 | S13 | 整理截图/图表、录 2 分钟软件保底演示视频、核查仓库整洁度与高频答辩演练 | 作品与毕业设计说明书全部定稿 |

---

## 3. 实测参数与关键决策账本（Day 0 起持续补充）

| 日期 | 步骤 | 实测事实 / 拍板决策 | 影响位置 |
|---|---|---|---|
| 2026-12-10 | S00 | 确定项目根目录 `D:\graduation project`（远程 `LTDYL/graduationproject.git`） | `config.json`、`docs/PLAN_v2.md` |
| 2026-12-14 | S01 | ① 切换独立主环境 `F:\anconda\envs\graduationproject\python.exe`（Py 3.11.18，6 项核心库齐备）；② 将 FFmpeg `n8.1.2` 复制集成至 `bin/`（`.gitignore` 忽略 `.exe`，`config.json` 用相对路径）；③ 采纳 ASR 插件化热插拔方案（`src/asr_engines/`，MVP 仅落盘 `faster_whisper.py`，`slice_cache_key` 含 `asr_engine`，`firered`/`moss` 放 MVP 后可选扩展） | `bin/`、`.gitignore`、`config.json`、`docs/PLAN_v2.md`、`src/config.py`、`src/asr.py`、`src/app.py` |
| *待填* | S02 | `dsflash 1017` 官方正式型号、是否支持双图与 `json_object`、单片耗时 | `config.json`、论文第 5 章 |
| *待填* | S02 | PPT/影视样本 `scene=0.05/0.08/0.10/0.20/0.30` 实测切点数及最终定值 | `config.json`、论文第 5 章 |

---

## 4. 停顿记录与新窗口交接模板

### 当前停顿便签（有疑惑停下时填写）
- **停在步骤**：暂无
- **卡住的文件/行号**：暂无
- **具体疑惑**：暂无

### 模板 A：中途看不懂代码，开新窗口单独答疑时复制
```text
我正在做高职专科《人工智能技术应用》毕业设计，项目路径在 D:\graduation project。
请你先只读 D:\graduation project\docs\PROGRESS.md（只需看第 0–2 节），不要修改任何文件、不要擅自重构架构。
我现在停在步骤【填编号，如 S06】，对文件【填路径，如 src/slice.py】里的【某段逻辑/某几个概念】没完全看懂：
（这里写你的具体问题）
请用零基础大白话 + 小例子给我讲明白，讲完我再回去继续写下一步。
```

### 模板 B：上下文太长，开新窗口接力继续开发时复制
```text
我正在做高职专科《人工智能技术应用》毕业设计，项目路径在 D:\graduation project。
请你先依次阅读：
1. D:\graduation project\docs\PROGRESS.md（当前进度、协作铁律与单步四拍节奏）
2. D:\graduation project\docs\PLAN_v2.md（只查阅当前步骤对应的规格小节）

请严格遵守 PROGRESS.md 第 1 节的协作规矩：只推进当前“下一步唯一目标”这 1 个步骤，先用大白话给我讲清本步思路，等我点头后再写代码并带我当场验收，完成后更新 PROGRESS.md。
```

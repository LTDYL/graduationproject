# 基于语音识别与多模态大模型的本地视频内容分析系统设计与实现

《人工智能技术应用》毕业设计项目。

## 项目定位

拖入本地视频文件 → 自动完成音画切片与字幕时间戳对齐 → 通过多模态视觉模型（Map-Reduce 分段消化防上下文撑爆）输出结构化视频讲解报告与切片明细的 Gradio 桌面工具。

- **输入**：本地视频文件（1–10 分钟常见 MP4/MOV/MKV，支持有声与无声视频）
- **核心能力**：
  1. 本地音轨转写（`faster-whisper`，开启 VAD 过滤静音与无声幻觉）
  2. 自动化通用切片（FFmpeg 场景检测 + 一维 `cuts` 护栏 + 字幕中点唯一归属）
  3. Map-Reduce 逐片看图记笔记 → 纯文本汇总成文（【视频介绍】+【分部分视频内容】）
  4. 固定 1 轮只读证据核查（Python 时间越界校验 + 模型独立审稿，附可选手动修订）
  5. 上下游产物分层缓存（`out/<slice_cache_key>/runs/<model>/`），支持云端 API 与本机 Ollama 公平对比
- **完整施工规格书**：见 [docs/PLAN_v2.md](docs/PLAN_v2.md)
- **实时进度与交接白板**：见 [docs/PROGRESS.md](docs/PROGRESS.md)

## 目录结构

```text
graduation project/
├─ config.json          全局单点路径、切片、ASR 与 API 配置（不含明文 Key）
├─ requirements.txt     Python 依赖清单
├─ docs/
│  └─ PLAN_v2.md        v2.2 施工定稿版计划书
├─ prompts/             逐片消化 / 汇总成文 / 证据审稿提示词模板
├─ src/                 主干源码包（probe / asr / slice / vlm / report / review / pipeline / app）
├─ tools/               Day 0 摸底脚本与自动验收脚本 verify.py
├─ samples/             本地测试样本视频目录（视频文件不入库）
├─ out/                 运行产物与分层缓存（不入库）
├─ _tmp/                程序临时中转目录（跑完自动清理，不入库）
└─ _gradio/             Gradio 独立上传缓存目录（不入库）
```

## 当前阶段

- [x] 仓库主干目录与配置文件初始化
- [ ] Day 0 环境与接口摸底验证（`tools/test_day0.py`）
- [ ] W1–W3 核心 MVP 流水线与 Gradio 界面
- [ ] W4 轻量证据核查与排坑完善
- [ ] W5–W6 收尾测试、双模型数据记录与论文答辩

# 本机多媒体工具目录 (`bin/`)

本目录用于存放项目运行所需的独立版 FFmpeg 可执行文件，使本项目脱离外部软件目录独立运行：

- `ffmpeg.exe`
- `ffprobe.exe`

## 为什么不在 Git 仓库中直接提交 `.exe`？

完整版 `ffmpeg.exe` 与 `ffprobe.exe` 单文件体积均超过 **100 MB**，超出 GitHub 普通仓库单文件大小限制，因此 `.gitignore` 已忽略 `bin/*.exe`。

## 换机部署获取方式

如在其他 Windows 电脑上克隆本仓库运行，只需下载 FFmpeg 完整版（Full Build，需包含 `scdet` / `showinfo` 滤镜，可从 [Gyan.dev FFmpeg Builds](https://www.gyan.dev/ffmpeg/builds/) 或 BtbN Release 获取），解压后将 `ffmpeg.exe` 与 `ffprobe.exe` 放入本目录即可，无需修改 `config.json`。

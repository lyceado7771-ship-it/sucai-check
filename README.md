# SucaiCheck · 素材体检

剪辑前先给素材做个体检，提前发现那些剪到一半才暴露的问题：

- **码率太低、画面发糊** —— 按分辨率和帧率换算 bits-per-pixel 判断，而不是只看文件大小
- **没有音轨** —— 分清是故意拍的无声素材，还是漏拷了声音
- **帧率不常见** —— 混剪时和序列帧率对不齐的素材提前标出来
- **奇数分辨率、时长不足 1 秒、文件过大** 等常见坑

一次扫描整个素材文件夹，输出终端报告，也可以导出 CSV / JSON / HTML，方便发给同事或甲方核对。

## 为什么做这个

做视频的人都遇到过：素材看着是 4K，剪出来却糊成一团——问题往往不在分辨率，而在码率被压缩得太低。等成片导出才发现，已经来不及重拍或向甲方要源文件了。SucaiCheck 把这类检查提前到导入素材之前，几秒钟扫完一整个文件夹。

## 安装

需要 Python 3.9+ 和 FFmpeg（提供 `ffprobe`）：

```bash
# macOS
brew install ffmpeg

# Windows：从 https://ffmpeg.org 下载并把 bin 目录加入 PATH
# Ubuntu/Debian
sudo apt install ffmpeg
```

然后下载本仓库，直接运行，不需要安装任何 Python 包：

```bash
git clone https://github.com/lyceado7771-ship-it/sucai-check.git
cd sucai-check
python3 sucai_check.py ~/你的素材文件夹
```

## 用法

```bash
# 检查整个文件夹（默认递归子文件夹）
python3 sucai_check.py ~/素材

# 检查单个文件或多个路径
python3 sucai_check.py a.mp4 b.mov ~/更多素材

# 只看第一层，不递归
python3 sucai_check.py ~/素材 --no-recursive

# 导出报告
python3 sucai_check.py ~/素材 --csv report.csv --html report.html --json report.json

# 有提醒时返回退出码 2（适合脚本/CI）
python3 sucai_check.py ~/素材 --fail-on-warning
```

示例输出：

```text
素材体检完成：3 个文件，总时长 2:41，总大小 412.5 MB
其中 1 个文件有提醒。

A10181.mov
  3840×2160 · 25.00fps · 48.2 Mbps · 1:12 · 433.1 MB · 音频 pcm_s16le 2ch
甲方素材合集.mp4
  4096×1712 · 25.00fps · 9.8 Mbps · 0:10 · 11.7 MB · 音频 aac 2ch
  ⚠ 码率偏低（约 0.056 bpp），画面可能偏软，放大/裁切时要小心
竖屏花絮.mp4
  1080×1920 · 30.00fps · 16.0 Mbps · 0:19 · 38.0 MB · 音频 aac 2ch
```

## 判断标准

| 检查项 | 标准 |
| --- | --- |
| 码率明显偏低 | bits-per-pixel < 0.05 |
| 码率偏低 | bits-per-pixel < 0.10 |
| 帧率不常见 | 不在 23.976 / 24 / 25 / 29.97 / 30 / 48 / 50 / 59.94 / 60 / 120 之列 |
| 奇数分辨率 | 宽或高为奇数 |
| 时长异常 | 不足 1 秒 |
| 文件过大 | 超过 2 GB |

bits-per-pixel = 视频码率 ÷（宽 × 高 × 帧率）。同样是 10 Mbps，放在 1080p 上够用，放在 4K 上就会发糊——这正是只看分辨率会漏掉的问题。

## 支持格式

视频：mp4 / mov / mkv / avi / webm / m4v / mpg / mpeg / mts / m2ts / ts / wmv / flv / 3gp
音频：mp3 / wav / m4a / aac / flac / ogg / opus

## 路线图

- [ ] 重复素材检测（同大小+同时长提示，可选哈希确认）
- [ ] 响度检查（LUFS），标出音量忽大忽小的素材
- [ ] 黑帧 / 冻结帧检测
- [ ] 和 Premiere / 剪映工程文件对照，找出工程里引用但已丢失的素材
- [ ] 图形界面（拖拽文件夹即可）

## 参与贡献

欢迎提 Issue 和 PR。报告问题时请附上：操作系统、Python 版本、出错文件的格式（不需要发原文件），以及完整的报错输出。详见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

[MIT](LICENSE)

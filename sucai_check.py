#!/usr/bin/env python3
"""SucaiCheck · 素材体检

Scan a folder of video/audio footage before editing and flag the problems
editors usually discover too late: low bitrate (soft/blurry picture),
missing audio, unusual frame rates, odd dimensions and oversized files.

Requires Python 3.9+ and ffprobe (part of FFmpeg) on PATH.
No third-party Python packages are needed.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Optional

__version__ = "0.1.0"

MEDIA_EXTENSIONS = {
    ".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".mpg", ".mpeg",
    ".mts", ".m2ts", ".ts", ".wmv", ".flv", ".3gp",
    ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus",
}

COMMON_FPS = [23.976, 24, 25, 29.97, 30, 48, 50, 59.94, 60, 120]

# Bits per pixel per frame below this usually looks soft for camera footage.
LOW_BPP = 0.05
SOFT_BPP = 0.10
HUGE_FILE_BYTES = 2 * 1024 ** 3


@dataclass
class MediaInfo:
    path: str
    name: str
    size_bytes: int = 0
    duration_s: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None
    fps: Optional[float] = None
    video_codec: Optional[str] = None
    video_bitrate: Optional[int] = None
    audio_codec: Optional[str] = None
    audio_channels: Optional[int] = None
    has_audio: bool = False
    orientation: Optional[str] = None
    warnings: list = field(default_factory=list)
    error: Optional[str] = None

    @property
    def bits_per_pixel(self) -> Optional[float]:
        if self.video_bitrate and self.width and self.height and self.fps:
            return self.video_bitrate / (self.width * self.height * self.fps)
        return None


def parse_fps(value: Optional[str]) -> Optional[float]:
    """Parse ffprobe frame-rate strings such as '30000/1001' or '25/1'."""
    if not value:
        return None
    try:
        if "/" in value:
            num, den = value.split("/", 1)
            den_f = float(den)
            if den_f == 0:
                return None
            fps = float(num) / den_f
        else:
            fps = float(value)
    except (ValueError, ZeroDivisionError):
        return None
    return fps if fps > 0 else None


def _to_int(value) -> Optional[int]:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _to_float(value) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def analyse(info: MediaInfo) -> MediaInfo:
    """Attach human-readable warnings to a probed file."""
    if info.error:
        info.warnings.append(f"无法读取：{info.error}")
        return info

    if info.width and info.height:
        if info.height > info.width:
            info.orientation = "竖屏"
        elif info.width > info.height:
            info.orientation = "横屏"
        else:
            info.orientation = "方形"

        if info.width % 2 or info.height % 2:
            info.warnings.append(
                f"分辨率是奇数边（{info.width}×{info.height}），部分编码器/平台会拒绝或自动裁切"
            )

        bpp = info.bits_per_pixel
        if bpp is not None:
            if bpp < LOW_BPP:
                info.warnings.append(
                    f"码率明显偏低（约 {bpp:.3f} bpp），画面大概率发糊，锐化也救不回来"
                )
            elif bpp < SOFT_BPP:
                info.warnings.append(
                    f"码率偏低（约 {bpp:.3f} bpp），画面可能偏软，放大/裁切时要小心"
                )

        if not info.has_audio:
            info.warnings.append("没有音轨：确认这是故意拍的无声素材，还是漏拷了声音")

        if info.fps and not any(abs(info.fps - c) < 0.05 for c in COMMON_FPS):
            info.warnings.append(
                f"帧率不常见（{info.fps:.3f} fps），混剪时注意和序列帧率对齐"
            )

    if info.duration_s is not None and info.duration_s < 1:
        info.warnings.append(f"时长不足 1 秒（{info.duration_s:.2f}s），可能是误录或截断文件")

    if info.size_bytes > HUGE_FILE_BYTES:
        info.warnings.append(
            f"文件很大（{format_size(info.size_bytes)}），传输/备份前确认是否需要转码代理"
        )

    return info


def probe_file(path: Path, ffprobe: str = "ffprobe") -> MediaInfo:
    info = MediaInfo(path=str(path), name=path.name)
    try:
        info.size_bytes = path.stat().st_size
    except OSError as exc:
        info.error = str(exc)
        return analyse(info)

    cmd = [
        ffprobe, "-v", "error",
        "-show_streams", "-show_format",
        "-of", "json", str(path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        info.error = f"ffprobe 运行失败：{exc}"
        return analyse(info)

    if proc.returncode != 0:
        info.error = (proc.stderr or "ffprobe 无法解析这个文件").strip().splitlines()[-1]
        return analyse(info)

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        info.error = "ffprobe 输出无法解析"
        return analyse(info)

    fmt = data.get("format", {})
    info.duration_s = _to_float(fmt.get("duration"))
    format_bitrate = _to_int(fmt.get("bit_rate"))

    for stream in data.get("streams", []):
        kind = stream.get("codec_type")
        if kind == "video" and info.width is None:
            # Skip attached cover art (common in mp3/m4a files).
            if stream.get("disposition", {}).get("attached_pic"):
                continue
            info.width = _to_int(stream.get("width"))
            info.height = _to_int(stream.get("height"))
            info.video_codec = stream.get("codec_name")
            info.video_bitrate = _to_int(stream.get("bit_rate")) or format_bitrate
            info.fps = parse_fps(stream.get("avg_frame_rate")) or parse_fps(
                stream.get("r_frame_rate")
            )
            if info.duration_s is None:
                info.duration_s = _to_float(stream.get("duration"))
        elif kind == "audio" and not info.has_audio:
            info.has_audio = True
            info.audio_codec = stream.get("codec_name")
            info.audio_channels = _to_int(stream.get("channels"))

    return analyse(info)


def collect_files(paths: Iterable[Path], recursive: bool = True) -> list:
    files: list = []
    seen = set()
    for raw in paths:
        path = Path(raw).expanduser()
        if path.is_file():
            candidates = [path]
        elif path.is_dir():
            pattern = "**/*" if recursive else "*"
            candidates = sorted(
                p for p in path.glob(pattern)
                if p.is_file() and p.suffix.lower() in MEDIA_EXTENSIONS
            )
        else:
            print(f"跳过不存在的路径：{path}", file=sys.stderr)
            continue
        for candidate in candidates:
            key = str(candidate.resolve())
            if key not in seen:
                seen.add(key)
                files.append(candidate)
    return files


def format_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} TB"


def format_duration(seconds: Optional[float]) -> str:
    if seconds is None:
        return "-"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_bitrate(bitrate: Optional[int]) -> str:
    if not bitrate:
        return "-"
    if bitrate >= 1_000_000:
        return f"{bitrate / 1_000_000:.1f} Mbps"
    return f"{bitrate / 1000:.0f} kbps"


def resolution_text(info: MediaInfo) -> str:
    if info.width and info.height:
        return f"{info.width}×{info.height}"
    return "纯音频" if info.has_audio else "-"


def print_report(items: list) -> None:
    total_size = sum(i.size_bytes for i in items)
    total_duration = sum(i.duration_s or 0 for i in items)
    flagged = [i for i in items if i.warnings]

    print(f"\n素材体检完成：{len(items)} 个文件，"
          f"总时长 {format_duration(total_duration)}，总大小 {format_size(total_size)}")
    print(f"其中 {len(flagged)} 个文件有提醒。\n")

    for info in items:
        fps_text = f"{info.fps:.2f}fps" if info.fps else "-"
        audio_text = (
            f"{info.audio_codec or '有'}"
            + (f" {info.audio_channels}ch" if info.audio_channels else "")
            if info.has_audio else "无音轨"
        )
        print(f"{info.name}")
        print(f"  {resolution_text(info)} · {fps_text} · "
              f"{format_bitrate(info.video_bitrate)} · "
              f"{format_duration(info.duration_s)} · {format_size(info.size_bytes)} · "
              f"音频 {audio_text}")
        for warning in info.warnings:
            print(f"  ⚠ {warning}")
    print()


CSV_FIELDS = [
    "name", "path", "size_bytes", "duration_s", "width", "height", "fps",
    "video_codec", "video_bitrate", "audio_codec", "audio_channels",
    "has_audio", "orientation", "warnings", "error",
]


def write_csv(items: list, out: Path) -> None:
    with out.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for info in items:
            row = asdict(info)
            row["warnings"] = "；".join(info.warnings)
            writer.writerow({key: row.get(key) for key in CSV_FIELDS})


def write_json(items: list, out: Path) -> None:
    payload = {
        "tool": "SucaiCheck",
        "version": __version__,
        "files": [asdict(i) for i in items],
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_html(items: list, out: Path) -> None:
    flagged = sum(1 for i in items if i.warnings)
    rows = []
    for info in items:
        warnings = "<br>".join(html.escape(w) for w in info.warnings) or "—"
        cls = ' class="warn"' if info.warnings else ""
        rows.append(
            f"<tr{cls}><td>{html.escape(info.name)}</td>"
            f"<td>{resolution_text(info)}</td>"
            f"<td>{f'{info.fps:.2f}' if info.fps else '-'}</td>"
            f"<td>{format_bitrate(info.video_bitrate)}</td>"
            f"<td>{format_duration(info.duration_s)}</td>"
            f"<td>{format_size(info.size_bytes)}</td>"
            f"<td>{'有' if info.has_audio else '无'}</td>"
            f"<td>{warnings}</td></tr>"
        )
    page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>SucaiCheck 素材体检报告</title>
<style>
body{{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;margin:24px;color:#222}}
table{{border-collapse:collapse;width:100%;font-size:14px}}
th,td{{border:1px solid #ddd;padding:8px;text-align:left;vertical-align:top}}
th{{background:#f5f5f5}} tr.warn td{{background:#fff8e6}}
</style></head><body>
<h1>SucaiCheck · 素材体检报告</h1>
<p>共 {len(items)} 个文件，其中 {flagged} 个有提醒。</p>
<table><thead><tr><th>文件</th><th>分辨率</th><th>fps</th><th>码率</th>
<th>时长</th><th>大小</th><th>音轨</th><th>提醒</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
</body></html>"""
    out.write_text(page, encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sucai-check",
        description="SucaiCheck · 素材体检：剪辑前批量检查视频/音频素材的码率、帧率、音轨等问题。",
    )
    parser.add_argument("paths", nargs="+", help="素材文件或文件夹，可传多个")
    parser.add_argument("--no-recursive", action="store_true",
                        help="只检查文件夹第一层，不递归子文件夹")
    parser.add_argument("--csv", metavar="FILE", help="同时导出 CSV 报告")
    parser.add_argument("--json", metavar="FILE", help="同时导出 JSON 报告")
    parser.add_argument("--html", metavar="FILE", help="同时导出 HTML 报告")
    parser.add_argument("--fail-on-warning", action="store_true",
                        help="有任何提醒时以退出码 2 结束（方便脚本/CI 使用）")
    parser.add_argument("--version", action="version", version=f"SucaiCheck {__version__}")
    return parser


def main(argv: Optional[list] = None) -> int:
    args = build_parser().parse_args(argv)

    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        print("找不到 ffprobe。请先安装 FFmpeg：macOS 可用 `brew install ffmpeg`，"
              "Windows 可从 ffmpeg.org 下载。", file=sys.stderr)
        return 1

    files = collect_files([Path(p) for p in args.paths],
                          recursive=not args.no_recursive)
    if not files:
        print("没有找到可检查的素材文件。", file=sys.stderr)
        return 1

    items = [probe_file(path, ffprobe) for path in files]
    print_report(items)

    if args.csv:
        write_csv(items, Path(args.csv))
        print(f"CSV 报告已保存：{args.csv}")
    if args.json:
        write_json(items, Path(args.json))
        print(f"JSON 报告已保存：{args.json}")
    if args.html:
        write_html(items, Path(args.html))
        print(f"HTML 报告已保存：{args.html}")

    if args.fail_on_warning and any(i.warnings for i in items):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

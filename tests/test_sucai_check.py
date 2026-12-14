import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sucai_check import (  # noqa: E402
    MediaInfo,
    analyse,
    format_duration,
    format_size,
    parse_fps,
)


class ParseFpsTest(unittest.TestCase):
    def test_fraction(self):
        self.assertAlmostEqual(parse_fps("30000/1001"), 29.97, places=2)

    def test_integer_rate(self):
        self.assertEqual(parse_fps("25/1"), 25.0)

    def test_invalid(self):
        self.assertIsNone(parse_fps("0/0"))
        self.assertIsNone(parse_fps(None))
        self.assertIsNone(parse_fps("abc"))


class AnalyseTest(unittest.TestCase):
    def make(self, **kwargs):
        defaults = dict(
            path="/tmp/a.mp4", name="a.mp4", size_bytes=10_000_000,
            duration_s=30.0, width=1920, height=1080, fps=25.0,
            video_codec="h264", video_bitrate=20_000_000,
            audio_codec="aac", audio_channels=2, has_audio=True,
        )
        defaults.update(kwargs)
        return analyse(MediaInfo(**defaults))

    def test_healthy_file_has_no_warnings(self):
        self.assertEqual(self.make().warnings, [])

    def test_low_bitrate_4k_warns(self):
        info = self.make(width=4096, height=1712, video_bitrate=9_800_000)
        # 9.8 Mbps at 4096×1712/25fps is ~0.056 bpp: flagged as low.
        self.assertTrue(any("码率偏低" in w for w in info.warnings))

    def test_missing_audio_warns(self):
        info = self.make(has_audio=False, audio_codec=None, audio_channels=None)
        self.assertTrue(any("没有音轨" in w for w in info.warnings))

    def test_unusual_fps_warns(self):
        info = self.make(fps=17.5)
        self.assertTrue(any("帧率不常见" in w for w in info.warnings))

    def test_orientation(self):
        self.assertEqual(self.make(width=1080, height=1920).orientation, "竖屏")
        self.assertEqual(self.make().orientation, "横屏")


class FormatTest(unittest.TestCase):
    def test_duration(self):
        self.assertEqual(format_duration(65), "1:05")
        self.assertEqual(format_duration(3661), "1:01:01")
        self.assertEqual(format_duration(None), "-")

    def test_size(self):
        self.assertEqual(format_size(512), "512 B")
        self.assertEqual(format_size(1536), "1.5 KB")


if __name__ == "__main__":
    unittest.main()

"""gifkit 回归测试：解析、改延时、卡体积重编码。"""

import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageSequence  # noqa: E402

from gifkit import gifmeta  # noqa: E402
from gifkit.dups import scan as scan_dups, seam_length  # noqa: E402
from gifkit.encoder import Options, find_gifsicle, normalize  # noqa: E402


def build_gif(path: Path, delays=(100, 200, 100, 100), size=(160, 120), noise=True) -> None:
    rnd = random.Random(7)
    frames = []
    for i in range(len(delays)):
        img = Image.new("RGB", size, (250, 250, 250))
        draw = ImageDraw.Draw(img)
        draw.rectangle([10 + i * 6, 20, 70 + i * 6, 90], fill=(200, 60, 60))
        if noise:
            for _ in range(500):
                x, y = rnd.randrange(size[0]), rnd.randrange(size[1])
                value = rnd.randrange(256)
                draw.point((x, y), fill=(value, value, value))
        frames.append(img)
    frames[0].save(path, save_all=True, append_images=frames[1:],
                   duration=list(delays), loop=0)


def build_gif_with_duplicate_frame(path: Path, gifsicle: str,
                                   order=(0, 1, 1, 2)) -> None:
    """按 order 重新拼帧，默认让第 2、3 帧完全相同：重编码时会被合成一帧。"""
    source = path.with_name("dup_source.gif")
    build_gif(source, delays=(100, 200, 200, 100), size=(320, 240), noise=False)
    runs = []
    for index in order:
        runs += [str(source), f"#{index}"]
    subprocess.run([gifsicle, "-O1", *runs, "-o", str(path)], check=True)


def build_gif_loop(path: Path, delays=(70, 140, 70)) -> None:
    """首尾同一张图的循环接缝 GIF：中间一帧不同，末帧回到首帧。"""
    size = (160, 120)
    first = Image.new("RGB", size, (250, 250, 250))
    ImageDraw.Draw(first).rectangle([10, 20, 70, 90], fill=(200, 60, 60))
    middle = Image.new("RGB", size, (250, 250, 250))
    ImageDraw.Draw(middle).rectangle([60, 20, 120, 90], fill=(30, 120, 200))
    frames = [first, middle, first]
    frames[0].save(path, save_all=True, append_images=frames[1:],
                   duration=list(delays), loop=0)


def frames_of(path: Path) -> list[Image.Image]:
    with Image.open(path) as image:
        return [frame.convert("RGB") for frame in ImageSequence.Iterator(image)]


def gifsicle_or_skip() -> str:
    try:
        return find_gifsicle()
    except FileNotFoundError:
        raise unittest.SkipTest("没有 gifsicle")


class TestGifMeta(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="gifkit_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_target_delays_maps_normal_and_hold_frames(self) -> None:
        self.assertEqual(gifmeta.target_delays([50, 60, 70, 80, 90, 100, 120, 130, 140, 200, 280, 320]),
                         [70, 70, 70, 70, 70, 70, 140, 140, 140, 140, 140, 140])

    def test_target_delays_keeps_existing_hold_value(self) -> None:
        self.assertEqual(gifmeta.target_delays([70, 70, 140], base=70, hold=140), [70, 70, 140])

    def test_feasible_delays_covers_merged_frames(self) -> None:
        allowed = gifmeta.feasible_delays(70, 140, frames=3)
        self.assertTrue({70, 140, 210, 280, 350, 420} <= allowed)
        self.assertNotIn(50, allowed)
        self.assertNotIn(0, allowed)

    def test_scan_reports_size_frames_and_delays(self) -> None:
        path = self.tmp / "a.gif"
        build_gif(path)
        info = gifmeta.scan(path)
        self.assertEqual((info.width, info.height), (160, 120))
        self.assertEqual(info.frames, 4)
        self.assertEqual(info.delays, [100, 200, 100, 100])
        self.assertEqual(info.nbytes, path.stat().st_size)

    def test_loop_count_reads_netscape_extension(self) -> None:
        path = self.tmp / "loop.gif"
        build_gif(path)
        self.assertEqual(gifmeta.loop_count(path), 0)

    def test_patch_delays_changes_only_delay_bytes(self) -> None:
        path = self.tmp / "b.gif"
        build_gif(path)
        before_bytes = path.read_bytes()
        before_frames = frames_of(path)

        gifmeta.patch_delays(path, [70, 140, 70, 70])

        after_bytes = path.read_bytes()
        self.assertEqual(len(after_bytes), len(before_bytes))
        changed = sum(1 for x, y in zip(before_bytes, after_bytes) if x != y)
        self.assertLessEqual(changed, 2 * 4)
        self.assertEqual(gifmeta.scan(path).delays, [70, 140, 70, 70])
        for frame_before, frame_after in zip(before_frames, frames_of(path)):
            self.assertEqual(frame_before.tobytes(), frame_after.tobytes())

    def test_apply_timing_drops_seam_frames_and_keeps_total(self) -> None:
        path = self.tmp / "seam.gif"
        build_gif_loop(path)
        before = frames_of(path)

        gifmeta.apply_timing(path, [70, 140, 70], seam=1)

        info = gifmeta.scan(path)
        self.assertEqual(info.frames, 2)
        self.assertEqual(info.delays, [140, 140])  # 首帧 70+70，中间帧 140
        self.assertEqual(gifmeta.loop_count(path), 0)
        after = frames_of(path)
        self.assertEqual(after[0].tobytes(), before[0].tobytes())
        self.assertEqual(after[1].tobytes(), before[1].tobytes())

    def test_patch_delays_rejects_wrong_count(self) -> None:
        path = self.tmp / "c.gif"
        build_gif(path)
        with self.assertRaises(ValueError):
            gifmeta.patch_delays(path, [70, 70])


class TestNormalize(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="gifkit_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_small_file_is_patched_not_reencoded(self) -> None:
        path = self.tmp / "small.gif"
        build_gif(path, delays=(100, 200, 100, 100))
        before = path.stat().st_size
        record = normalize(path, Options(limit=10 ** 9), gifsicle=None, tmpdir=self.tmp)
        self.assertEqual(record["action"], "patch")
        self.assertEqual(path.stat().st_size, before)
        self.assertEqual(gifmeta.scan(path).delays, [70, 140, 70, 70])
        self.assertEqual(gifmeta.loop_count(path), 0)

    def test_compliant_file_is_left_untouched(self) -> None:
        path = self.tmp / "ok.gif"
        build_gif(path, delays=(70, 140, 70))
        before = path.read_bytes()
        record = normalize(path, Options(limit=10 ** 9), gifsicle=None, tmpdir=self.tmp)
        self.assertEqual(record["action"], "skip")
        self.assertEqual(path.read_bytes(), before)

    def test_seam_frames_are_merged_even_with_compliant_delays(self) -> None:
        path = self.tmp / "seam.gif"
        build_gif_loop(path)
        record = normalize(path, Options(limit=10 ** 9), gifsicle=None, tmpdir=self.tmp)

        self.assertEqual(record["action"], "patch")
        self.assertEqual(record["seam"], 1)
        info = gifmeta.scan(path)
        self.assertEqual(info.frames, 2)
        self.assertEqual(info.delays, [140, 140])
        self.assertEqual(sum(info.delays), 280)

    def test_oversized_file_is_reencoded_under_limit(self) -> None:
        gifsicle = gifsicle_or_skip()
        path = self.tmp / "big.gif"
        build_gif(path, delays=(100, 200, 100, 100, 100), size=(320, 240))
        limit = path.stat().st_size // 2
        opts = Options(limit=limit)
        record = normalize(path, opts, gifsicle=gifsicle, tmpdir=self.tmp)

        self.assertEqual(record["action"], "encode")
        info = gifmeta.scan(path)
        self.assertLess(info.nbytes, limit)
        self.assertLessEqual(info.width, 320)
        self.assertEqual(info.frames, 5)
        self.assertTrue(set(info.delays) <= {70, 140})
        self.assertEqual(gifmeta.loop_count(path), 0)

    def test_duplicate_frames_are_merged_with_summed_delay(self) -> None:
        gifsicle = gifsicle_or_skip()
        path = self.tmp / "dup.gif"
        build_gif_with_duplicate_frame(path, gifsicle)
        before = gifmeta.scan(path)
        self.assertEqual(before.frames, 4)

        record = normalize(path, Options(limit=path.stat().st_size - 1),
                           gifsicle=gifsicle, tmpdir=self.tmp)

        self.assertEqual(record["action"], "encode")
        after = gifmeta.scan(path)
        self.assertEqual(after.frames, 3)
        self.assertEqual(record["frames_after"], 3)
        self.assertEqual(sum(after.delays), sum(gifmeta.target_delays(before.delays)))
        self.assertEqual(gifmeta.loop_count(path), 0)

    def test_never_upscales(self) -> None:
        gifsicle = gifsicle_or_skip()
        path = self.tmp / "wide.gif"
        build_gif(path, delays=(100, 100, 100), size=(320, 200))
        limit = path.stat().st_size - 2000 if path.stat().st_size > 4000 else path.stat().st_size // 2
        record = normalize(path, Options(limit=limit), gifsicle=gifsicle, tmpdir=self.tmp)
        self.assertLessEqual(gifmeta.scan(path).width, 320)
        self.assertGreater(record["after"], 0)


class TestDups(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="gifkit_dups_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_distinct_frames_are_not_duplicates(self) -> None:
        path = self.tmp / "plain.gif"
        build_gif(path, delays=(100, 100, 100))
        report = scan_dups(path)
        self.assertEqual(report.frames, 3)
        self.assertEqual(report.adjacent, [])
        self.assertEqual(report.repeats, [])
        self.assertEqual(report.near, [])
        self.assertEqual(seam_length(path), 0)

    def test_seam_length_finds_loop_duplicate(self) -> None:
        path = self.tmp / "loop.gif"
        build_gif_loop(path)
        self.assertEqual(seam_length(path), 1)

    def test_adjacent_duplicate_is_reported(self) -> None:
        gifsicle = gifsicle_or_skip()
        path = self.tmp / "dup.gif"
        build_gif_with_duplicate_frame(path, gifsicle)
        report = scan_dups(path)
        self.assertEqual(report.frames, 4)
        self.assertEqual(report.adjacent, [2])
        self.assertEqual(report.repeats, [])

    def test_loop_seam_is_reported_as_repeat(self) -> None:
        gifsicle = gifsicle_or_skip()
        path = self.tmp / "seam.gif"
        build_gif_with_duplicate_frame(path, gifsicle, order=(0, 1, 1, 0))
        report = scan_dups(path)
        self.assertEqual(report.adjacent, [2])
        self.assertEqual(report.repeats, [(0, 3)])


class TestCommandLine(unittest.TestCase):
    def test_plan_and_verify_run(self) -> None:
        from gifkit.cli import main

        tmp = Path(tempfile.mkdtemp(prefix="gifkit_cli_"))
        try:
            build_gif(tmp / "a.gif", delays=(100, 200, 100))
            self.assertEqual(main(["plan", "--root", str(tmp), "--limit", "100000000"]), 0)
            self.assertEqual(main(["run", "--root", str(tmp), "--limit", "100000000"]), 0)
            self.assertEqual(main(["verify", "--root", str(tmp), "--limit", "100000000"]), 0)
            self.assertEqual(main(["dups", "--root", str(tmp)]), 0)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""调用 gifsicle 重编码，并按体积上限搜索最大宽度。

gifsicle 的 ``-O3`` 会做帧差裁切与透明优化，``--resize-colors`` 让缩放时补出
中间色（比单纯缩到原调色板里更接近原图），``--lossy`` 是最后的体积旋钮。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import gifmeta
from .dups import seam_length

GIFSICLE_NAME = "gifsicle.exe" if os.name == "nt" else "gifsicle"
DEFAULT_LOSSY_LADDER = (20, 40, 60, 100, 160)


@dataclass
class Options:
    limit: int = 2_000_000
    base_delay: int = 70
    hold_delay: int = 140
    hold_threshold: int = 110
    max_width: int | None = None
    resize_colors: int = 256
    lossy_ladder: tuple[int, ...] = DEFAULT_LOSSY_LADDER


def find_gifsicle() -> str:
    env = os.environ.get("GIFSICLE")
    if env and Path(env).is_file():
        return env
    project = Path(__file__).resolve().parent.parent
    for candidate in (project / "bin" / "imports" / "gifsicle" / GIFSICLE_NAME,
                      project / "tools" / GIFSICLE_NAME):
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("gifsicle")
    if found:
        return found
    raise FileNotFoundError(
        "找不到 gifsicle：放到 bin/imports/gifsicle/ 下，或设置环境变量 GIFSICLE")


def encode(gifsicle: str, src: str | os.PathLike, out: str | os.PathLike, *,
           width: int | None = None, lossy: int | None = None,
           resize_colors: int = 256) -> int:
    """按指定宽度重编码，返回输出字节数。"""
    args = [gifsicle, "-O3", "--resize-method", "lanczos3"]
    if resize_colors:
        args += ["--resize-colors", str(resize_colors)]
    if width:
        args += ["--resize-fit-width", str(width)]
    if lossy:
        args += [f"--lossy={lossy}"]
    args += [str(src), "-o", str(out)]
    result = subprocess.run(args, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(f"gifsicle 失败：{result.stderr.decode('utf-8', 'replace')}")
    return os.path.getsize(out)


def fit_width(gifsicle: str, src: str | os.PathLike, max_width: int, limit: int,
              tmpdir: str | os.PathLike, log: list[tuple[int, int]] | None = None
              ) -> tuple[int, int, dict[int, int]]:
    """在不超过 max_width 的宽度里，找最宽的、体积仍小于 limit 的那一档。

    体积随宽度基本单调，先试上限，再二分，最后往上补几档确认没有更好的。
    """
    cache: dict[int, int] = {}
    probe = Path(tmpdir) / "probe.gif"

    def size_at(width: int) -> int:
        if width not in cache:
            cache[width] = encode(gifsicle, src, probe, width=width)
            if log is not None:
                log.append((width, cache[width]))
        return cache[width]

    if size_at(max_width) < limit:
        return max_width, cache[max_width], cache

    low = 160
    while size_at(low) >= limit and low > 60:
        low = max(60, int(low * 0.75))
    if size_at(low) >= limit:
        return low, cache[low], cache

    high = max_width
    while high - low > 4:
        middle = (low + high) // 2
        if size_at(middle) < limit:
            low = middle
        else:
            high = middle

    best = low
    for width in range(low + 1, min(low + 5, max_width) + 1):
        if size_at(width) < limit:
            best = width
        else:
            break
    return best, cache[best], cache


def seam_of(path: str | os.PathLike, frames: int) -> int:
    """要合并的循环接缝帧数；不足三帧谈不上首尾重复。"""
    return seam_length(path) if frames >= 3 else 0


def decide(path: str | os.PathLike, opts: Options) -> tuple[str, gifmeta.GifInfo,
                                                          list[int], int]:
    """这个文件该走哪条路：skip / patch / encode，外加接缝要删的帧数。"""
    info = gifmeta.scan(path)
    wanted = gifmeta.target_delays(info.delays, opts.base_delay, opts.hold_delay,
                                   opts.hold_threshold)
    seam = seam_of(path, info.frames)
    if info.nbytes >= opts.limit:
        return "encode", info, wanted, seam
    return ("patch" if seam or info.delays != wanted else "skip"), info, wanted, seam


def normalize(path: str | os.PathLike, opts: Options, gifsicle: str | None = None,
              tmpdir: str | os.PathLike | None = None) -> dict:
    """按体积上限与帧延时规则处理单个文件，返回处理记录。

    小于上限的文件只动延时字段（图像数据不动），尾部重复首部的接缝帧顺手删掉、
    时长并到首帧；超过上限的才重编码，重编码前先把目标延时写进副本，
    内容相同的相邻帧由 gifsicle 合并、延时自动相加。
    """
    path = Path(path)
    action, info, wanted, seam = decide(path, opts)
    record = {
        "file": str(path),
        "frames": info.frames,
        "w": info.width,
        "h": info.height,
        "before": info.nbytes,
        "delays_before": info.delay_set,
        "seam": seam,
    }

    if action == "skip":
        record.update(action="skip", after=info.nbytes, width=info.width,
                      delays=info.delay_set, frames_after=info.frames)
        return record

    if action == "patch":
        gifmeta.apply_timing(path, wanted, seam)
        after = gifmeta.scan(path)
        record.update(action="patch", after=after.nbytes, width=after.width,
                      delays=after.delay_set, frames_after=after.frames)
        return record

    gifsicle = gifsicle or find_gifsicle()
    max_width = info.width if opts.max_width is None else min(info.width, opts.max_width)
    with tempfile.TemporaryDirectory(dir=tmpdir, prefix="gifkit_") as work:
        # 先把目标延时写进副本、把接缝帧删掉，再交给 gifsicle：
        # 它合并内容相同的相邻帧时会把延时相加，合成一帧的停留时间等于原来几帧之和。
        staged = Path(work) / "staged.gif"
        shutil.copyfile(path, staged)
        gifmeta.apply_timing(staged, wanted, seam)
        expected = info.frames - seam

        log: list[tuple[int, int]] = []
        best, size, _ = fit_width(gifsicle, staged, max_width, opts.limit, work, log)
        out = Path(work) / "out.gif"
        lossy = None
        if size >= opts.limit:
            for level in opts.lossy_ladder:
                lossy = level
                size = encode(gifsicle, staged, out, width=best, lossy=level,
                              resize_colors=opts.resize_colors)
                if size < opts.limit:
                    break
        else:
            encode(gifsicle, staged, out, width=best, resize_colors=opts.resize_colors)
        after = gifmeta.scan(out)
        if after.frames > expected:
            raise RuntimeError(f"帧数变多：{path}（{expected} -> {after.frames}）")
        shutil.copyfile(out, path)

    record.update(action="encode", after=after.nbytes, width=after.width,
                  height=after.height, delays=after.delay_set, lossy=lossy,
                  frames_after=after.frames, probes=sorted(set(log)))
    return record

"""查重复帧：哪些帧内容一模一样、哪些只差一点点。

判断用的是解码后的画面，不是图像块的字节：同一帧可能换了调色板、换了透明索引，
画出来却一模一样，这种才算重复。相邻且完全相同的那几帧可以无损合并
（见 ``encoder.normalize`` 的重编码路径），非相邻的重复多半是循环接缝。
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_NEAR = 3


@dataclass
class DupReport:
    path: Path
    frames: int = 0
    # 第 i 帧与第 i-1 帧画面完全相同，可以合并
    adjacent: list[int] = field(default_factory=list)
    # 和第 first 帧相同、但不相邻的帧：多为循环接缝（末帧回到首帧）
    repeats: list[tuple[int, int]] = field(default_factory=list)
    # 相邻但只差一点点的帧：(帧号, 单像素最大通道差)
    near: list[tuple[int, int]] = field(default_factory=list)
    # 最接近的一对相邻帧
    closest: tuple[int, int] | None = None


def frame_digests(path: str | os.PathLike) -> list[bytes]:
    """按帧解码后取指纹，用来判断两帧画面是否完全一样。"""
    from PIL import Image, ImageSequence

    digests = []
    with Image.open(path) as image:
        for frame in ImageSequence.Iterator(image):
            digests.append(hashlib.blake2b(frame.convert("RGB").tobytes(),
                                           digest_size=16).digest())
    return digests


def seam_length(path: str | os.PathLike, max_frames: int | None = None) -> int:
    """尾部连续多少帧与首部逐帧相同：这是循环接缝。

    这几帧和首部画面一样，循环播放时本来就贴在首帧前面，删掉不会丢画面，
    把它们的时长加到对应首帧上就行。最多认到总帧数的一半，免得把整条动画吃光。
    """
    digests = frame_digests(path)
    count = len(digests)
    limit = count // 2 if max_frames is None else min(max_frames, count // 2)
    for size in range(limit, 0, -1):
        if digests[count - size:] == digests[:size]:
            return size
    return 0


def scan(path: str | os.PathLike, near_max: int = DEFAULT_NEAR) -> DupReport:
    from PIL import Image, ImageChops, ImageSequence

    path = Path(path)
    report = DupReport(path=path)
    digests: list[bytes] = []
    previous = None
    with Image.open(path) as image:
        for index, frame in enumerate(ImageSequence.Iterator(image)):
            current = frame.convert("RGB")
            digest = hashlib.blake2b(current.tobytes(), digest_size=16).digest()
            digests.append(digest)
            if previous is not None:
                if digest == digests[index - 1]:
                    report.adjacent.append(index)
                else:
                    diff = ImageChops.difference(previous, current)
                    peak = max(high for _low, high in diff.getextrema())
                    if peak <= near_max:
                        report.near.append((index, peak))
                    if report.closest is None or peak < report.closest[1]:
                        report.closest = (index, peak)
            previous = current
            report.frames = index + 1

    first_seen: dict[bytes, int] = {}
    for index, digest in enumerate(digests):
        if digest in first_seen:
            if index - first_seen[digest] > 1:
                report.repeats.append((first_seen[digest], index))
        else:
            first_seen[digest] = index
    return report

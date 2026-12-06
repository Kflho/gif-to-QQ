"""GIF 元信息读取与帧延时改写。

GIF 的帧延时就藏在每帧的 Graphic Control Extension（GCE）里，宽度两个字节、
单位是 1/100 秒。只改这个字段时，图像数据一个字节都不用动，属于无损改写。
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field

HEADER = 13
EXT_INTRODUCER = 0x21
EXT_GRAPHICS_CONTROL = 0xF9
IMAGE_SEPARATOR = 0x2C
TRAILER = 0x3B


@dataclass
class GifInfo:
    width: int
    height: int
    frames: int
    delays: list[int] = field(default_factory=list)
    transparent_frames: list[bool] = field(default_factory=list)
    nbytes: int = 0

    @property
    def delay_set(self) -> list[int]:
        return sorted(set(self.delays))


def _skip_sub_blocks(data: bytes, pos: int) -> int:
    """跳过一串长度为前缀的子块，返回结束位置。"""
    while True:
        size = data[pos]
        pos += 1 + size
        if size == 0:
            return pos


def _read(path: str | os.PathLike) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def scan(path: str | os.PathLike) -> GifInfo:
    """读取宽高、帧数与每帧延时，不解码像素。"""
    data = _read(path)
    if data[:3] != b"GIF":
        raise ValueError(f"不是 GIF 文件：{path}")
    width, height = struct.unpack("<HH", data[6:10])
    pos = HEADER
    packed = data[10]
    if packed & 0x80:  # 全局调色板
        pos += 3 * (2 ** ((packed & 7) + 1))

    info = GifInfo(width=width, height=height, frames=0, nbytes=len(data))
    while pos < len(data):
        block = data[pos]
        if block == EXT_INTRODUCER:
            label = data[pos + 1]
            if label == EXT_GRAPHICS_CONTROL:
                size = data[pos + 2]
                payload = data[pos + 3:pos + 3 + size]
                info.delays.append(struct.unpack("<H", payload[1:3])[0] * 10)
                info.transparent_frames.append(bool(payload[0] & 0x01))
                pos += 3 + size + 1
            else:
                pos = _skip_sub_blocks(data, pos + 2)
        elif block == IMAGE_SEPARATOR:
            flags = data[pos + 9]
            pos += 10
            if flags & 0x80:  # 局部调色板
                pos += 3 * (2 ** ((flags & 7) + 1))
            pos = _skip_sub_blocks(data, pos + 1)  # +1 跳过 LZW 最小码长
            info.frames += 1
        elif block == TRAILER:
            break
        else:
            break

    if len(info.delays) != info.frames:
        raise ValueError(f"帧数与延时数不一致：{path}（{info.frames} 帧，{len(info.delays)} 个延时）")
    return info


def loop_count(path: str | os.PathLike) -> int | None:
    """读 NETSCAPE2.0 循环扩展；0 表示无限循环，没有扩展返回 None。"""
    data = _read(path)
    marker = b"NETSCAPE2.0"
    at = data.find(marker)
    if at < 0:
        return None
    pos = at + len(marker)
    if data[pos] != 3 or pos + 4 >= len(data):
        return None
    return struct.unpack("<H", data[pos + 2:pos + 4])[0]


def target_delays(delays: list[int], base: int = 70, hold: int = 140,
                  hold_threshold: int = 110) -> list[int]:
    """普通帧统一到 base，长帧统一到 hold。

    长帧的判据是原始延时达到 hold_threshold：常见的 100ms 基准帧对应 base，
    200ms 的停顿帧对应 hold，已经取到 hold 的保持帧不会被压回去。
    """
    return [hold if delay >= hold_threshold else base for delay in delays]


def feasible_delays(base: int = 70, hold: int = 140, frames: int = 1) -> set[int]:
    """列出一份成品里可能出现的延时。

    重编码会把内容相同的相邻帧合并，合并后的延时是几帧之和，所以除了 base/hold，
    还要把最多 frames 帧相加的所有组合算进来。
    """
    reachable = {0}
    for _ in range(max(frames, 1)):
        reachable |= {total + base for total in reachable}
        reachable |= {total + hold for total in reachable}
    reachable.discard(0)
    return reachable


def patch_delays(path: str | os.PathLike, delays: list[int]) -> None:
    """原地重写每帧延时，其余字节不动。"""
    apply_timing(path, delays)


def apply_timing(path: str | os.PathLike, delays: list[int], seam: int = 0) -> None:
    """重写每帧延时；``seam`` > 0 时顺带删掉尾部几帧。

    尾部那几帧与首部同样帧的画面完全相同，循环播放时它们本来就跟在首帧前面，
    所以删掉、把时长加到对应首帧上，节奏一点不变，还省下这几帧的体积。
    """
    data = bytearray(_read(path))
    pos = HEADER
    packed = data[10]
    if packed & 0x80:
        pos += 3 * (2 ** ((packed & 7) + 1))

    spans: list[tuple[int, int, int]] = []  # (帧起始, 帧结束, 延时字段偏移)
    pending: tuple[int, int] | None = None
    while pos < len(data):
        block = data[pos]
        if block == EXT_INTRODUCER:
            label = data[pos + 1]
            if label == EXT_GRAPHICS_CONTROL:
                pending = (pos, pos + 4)
                pos += 3 + data[pos + 2] + 1
            else:
                pos = _skip_sub_blocks(data, pos + 2)
        elif block == IMAGE_SEPARATOR:
            image = pos
            flags = data[pos + 9]
            pos += 10
            if flags & 0x80:  # 局部调色板
                pos += 3 * (2 ** ((flags & 7) + 1))
            pos = _skip_sub_blocks(data, pos + 1)  # +1 跳过 LZW 最小码长
            if pending is None:
                raise ValueError(f"第 {len(spans) + 1} 帧没有 GCE，改不了延时：{path}")
            spans.append((pending[0], pos, pending[1]))
            pending = None
        elif block == TRAILER:
            break
        else:
            break

    if len(spans) != len(delays):
        raise ValueError(f"GCE 数量与延时数量不一致：{path}（{len(spans)} 个 GCE，{len(delays)} 个延时）")
    if not 0 <= seam < len(spans):
        raise ValueError(f"要删的尾帧数越界：{path}（{seam} / {len(spans)} 帧）")

    targets = list(delays)
    for index in range(seam):
        targets[index] += targets[len(targets) - seam + index]

    keep = len(spans) - seam
    for index, (_start, _end, offset) in enumerate(spans[:keep]):
        data[offset:offset + 2] = struct.pack("<H", targets[index] // 10)

    out = bytes(data) if seam == 0 else bytes(data[:spans[keep][0]] + data[spans[-1][1]:])
    tmp = f"{path}.tmp"
    with open(tmp, "wb") as handle:
        handle.write(out)
    os.replace(tmp, path)

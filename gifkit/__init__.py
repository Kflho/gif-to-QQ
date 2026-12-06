"""GIF 处理工具箱：读结构、改帧延时、按体积上限重编码。"""

from .gifmeta import GifInfo, loop_count, patch_delays, scan, target_delays

__all__ = ["GifInfo", "loop_count", "patch_delays", "scan", "target_delays"]

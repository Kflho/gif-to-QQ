"""命令行入口：plan 出计划、run 执行、verify 验收。"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

from . import gifmeta
from .dups import scan as scan_dups
from .encoder import Options, decide, find_gifsicle, normalize


def iter_gifs(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.suffix.lower() == ".gif")


def describe(path: Path, root: Path) -> str:
    return str(path.relative_to(root)) if path.is_relative_to(root) else str(path)


def cmd_plan(args: argparse.Namespace) -> int:
    root, opts = Path(args.root), _options(args)
    print(f"{'act':<7}{'file':<34}{'size':<12}{'frames':<7}{'seam':<6}{'MB':>7}  delays")
    for path in iter_gifs(root):
        action, info, _, seam = decide(path, opts)
        print(f"{action:<7}{describe(path, root):<34}"
              f"{f'{info.width}x{info.height}':<12}{info.frames:<7}{seam:<6}"
              f"{info.nbytes/1e6:7.2f}  {info.delay_set}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    root, opts = Path(args.root), _options(args)
    files = iter_gifs(root)
    backup = Path(args.backup) if args.backup else None
    if backup and not backup.exists():
        print(f"备份 -> {backup}")
        for path in files:
            target = backup / path.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)

    gifsicle = find_gifsicle()
    reports = []
    for path in files:
        started = time.time()
        record = normalize(path, opts, gifsicle)
        record["seconds"] = round(time.time() - started, 1)
        record["file"] = describe(path, root)
        reports.append(record)
        frames_after = record.get("frames_after", record["frames"])
        seam = record.get("seam", 0)
        merged = (f"  {record['frames']}->{frames_after}帧"
                  + (f"（接缝 {seam}）" if seam else "")
                  if frames_after != record["frames"] else "")
        print(f"{record['action']:<7}{record['file']:<34}"
              f"{record['w']}x{record['h']} -> {record['width']}x"
              f"{record.get('height', record['h'])}  "
              f"{record['before']/1e6:6.2f} -> {record['after']/1e6:5.2f}MB  "
              f"{record['delays']}{merged}  {record['seconds']}s", flush=True)

    if args.report:
        Path(args.report).write_text(json.dumps(reports, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    total_before = sum(r["before"] for r in reports)
    total_after = sum(r["after"] for r in reports)
    print(f"\n{len(reports)} 个文件  {total_before/1e6:.1f}MB -> {total_after/1e6:.1f}MB")
    return 0


def _pairwise_error(original: Path, current: Path) -> float | None:
    try:
        from PIL import Image, ImageChops, ImageSequence, ImageStat
    except ImportError:
        return None
    errors = []
    source = [f.convert("RGB") for f in ImageSequence.Iterator(Image.open(original))]
    target = [f.convert("RGB") for f in ImageSequence.Iterator(Image.open(current))]
    for frame_a, frame_b in zip(source, target):
        if frame_a.size != frame_b.size:
            frame_a = frame_a.resize(frame_b.size, Image.LANCZOS)
        errors.append(sum(ImageStat.Stat(ImageChops.difference(frame_a, frame_b)).mean) / 3)
    return sum(errors) / len(errors) if errors else None


def cmd_dups(args: argparse.Namespace) -> int:
    root = Path(args.root)
    rows = []
    total_adjacent = 0
    total_repeats = 0
    print(f"{'file':<34}{'frames':<8}{'adj':<6}{'repeat':<8}{'near':<6}closest")
    for path in iter_gifs(root):
        report = scan_dups(path, args.near)
        total_adjacent += len(report.adjacent)
        total_repeats += len(report.repeats)
        closest = ("-" if report.closest is None
                   else f"#{report.closest[0]} peak={report.closest[1]}")
        rows.append({
            "file": describe(path, root),
            "frames": report.frames,
            "adjacent": report.adjacent,
            "repeats": report.repeats,
            "near": report.near,
            "closest": report.closest,
        })
        print(f"{describe(path, root):<34}{report.frames:<8}{len(report.adjacent):<6}"
              f"{len(report.repeats):<8}{len(report.near):<6}{closest}")

    if args.report:
        Path(args.report).write_text(json.dumps(rows, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    print(f"\n{len(rows)} 个文件，可合并的相邻重复帧 {total_adjacent} 个，"
          f"非相邻重复 {total_repeats} 处（多为循环接缝）")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    root, opts = Path(args.root), _options(args)
    backup = Path(args.backup) if args.backup else None
    failures = []
    rows = []
    print(f"{'file':<34}{'WxH':<12}{'frames':<8}{'merged':<8}{'MB':<8}{'loop':<6}"
          f"{'delays':<12}{'MAE':<6}ok")
    for path in iter_gifs(root):
        info = gifmeta.scan(path)
        loop = gifmeta.loop_count(path)
        original = None
        before = None
        if backup:
            original = backup / path.relative_to(root)
            if original.exists():
                before = gifmeta.scan(original)
        merged = None if before is None else before.frames - info.frames

        problems = []
        if info.nbytes >= opts.limit:
            problems.append("超体积")
        allowed = gifmeta.feasible_delays(opts.base_delay, opts.hold_delay,
                                          max(info.frames, before.frames if before else 1))
        if not set(info.delays) <= allowed:
            problems.append("延时越界")
        if loop != 0:
            problems.append("循环异常")
        mae = None
        if before:
            if info.frames > before.frames:
                problems.append("帧数变多")
            if info.width > before.width:
                problems.append("被放大")
            wanted = gifmeta.target_delays(before.delays, opts.base_delay,
                                           opts.hold_delay, opts.hold_threshold)
            if sum(info.delays) != sum(wanted):
                problems.append("总时长变化")
            mae = _pairwise_error(original, path)
            if mae is not None and mae >= args.max_error:
                problems.append("画质")
        rows.append({
            "file": describe(path, root),
            "width": info.width,
            "height": info.height,
            "width_before": before.width if before else None,
            "frames": info.frames,
            "frames_before": before.frames if before else None,
            "bytes": info.nbytes,
            "loop": loop,
            "delays": info.delay_set,
            "mae": None if mae is None else round(mae, 2),
            "problems": problems,
        })
        if problems:
            failures.append((str(path), problems))
        status = "OK" if not problems else "FAIL " + ",".join(problems)
        print(f"{describe(path, root):<34}{f'{info.width}x{info.height}':<12}"
              f"{info.frames:<8}{('-' if merged is None else merged):<8}"
              f"{info.nbytes/1e6:<8.2f}{str(loop):<6}"
              f"{str(info.delay_set):<12}"
              f"{(f'{mae:.2f}' if mae is not None else '-'):<6}{status}")

    if args.report:
        Path(args.report).write_text(json.dumps(rows, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    if failures:
        print(f"\n失败 {len(failures)} 个：")
        for name, problems in failures:
            print(f"  {name}: {','.join(problems)}")
        return 1
    print("\n全部通过")
    return 0


def _options(args: argparse.Namespace) -> Options:
    return Options(limit=args.limit, base_delay=args.delay, hold_delay=args.hold,
                   hold_threshold=args.hold_threshold, max_width=args.max_width)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gifkit", description="批量统一 GIF 帧延时并按体积上限卡线")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--root", required=True, help="要处理的目录（递归）")
        p.add_argument("--limit", type=int, default=2_000_000, help="体积上限，单位字节")
        p.add_argument("--delay", type=int, default=70, help="普通帧延时，单位毫秒")
        p.add_argument("--hold", type=int, default=140, help="长帧延时，单位毫秒")
        p.add_argument("--hold-threshold", type=int, default=110, help="判为长帧的最短原始延时")
        p.add_argument("--max-width", type=int, default=None, help="可选宽度上限，默认只降不升")

    plan = sub.add_parser("plan", help="列出每个文件会怎么处理")
    add_common(plan)
    plan.set_defaults(func=cmd_plan)

    dups = sub.add_parser("dups", help="列出重复帧：相邻可合并的、循环接缝、近重复")
    dups.add_argument("--root", required=True, help="要检查的目录（递归）")
    dups.add_argument("--near", type=int, default=3,
                      help="近重复的门槛：相邻帧单像素最大通道差，默认 3")
    dups.add_argument("--report", default=None, help="检查结果写到哪里（JSON）")
    dups.set_defaults(func=cmd_dups)

    run = sub.add_parser("run", help="执行处理")
    add_common(run)
    run.add_argument("--backup", default=None, help="处理前把原文件复制到这个目录")
    run.add_argument("--report", default=None, help="处理记录写到哪里（JSON）")
    run.set_defaults(func=cmd_run)

    verify = sub.add_parser("verify", help="按上限、延时、帧数、循环、画质逐项验收")
    add_common(verify)
    verify.add_argument("--backup", default=None, help="原文件目录，用于对比")
    verify.add_argument("--max-error", type=float, default=8.0, help="允许的平均逐帧误差")
    verify.add_argument("--report", default=None, help="验收结果写到哪里（JSON）")
    verify.set_defaults(func=cmd_verify)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    max_width = getattr(args, "max_width", None)
    if max_width is not None and max_width <= 0:
        print("--max-width 必须为正数", file=sys.stderr)
        return 2
    return args.func(args)

# sc_04 —— gif-to-QQ

GIF 批量处理工具（`gifkit`）加一层终端命令封装（`giftoqq` / `gtq`）。
用途：把一目录的表情包动图统一帧延时、压到体积上限、合并重复帧与循环接缝。

上游仓库：<https://github.com/Kflho/gif-to-QQ>

## 命令

```powershell
# 日常：装好的终端命令（新开终端才认）
gtq "<目录>"                 # 计划 → 确认 → 执行 → 验收
gtq "<目录>" -n              # 只看计划
gtq plan|run|verify|dups …   # 直通底层子命令

# 不想走封装，直接调
.venv\Scripts\python.exe -m gifkit plan   --root "<目录>"
.venv\Scripts\python.exe -m gifkit run    --root "<目录>" --report data\report.json
.venv\Scripts\python.exe -m gifkit verify --root "<目录>" --backup "<备份目录>"
.venv\Scripts\python.exe -m gifkit dups   --root "<目录>"

# 测试与安装
.venv\Scripts\python.exe tests\test_gifkit.py
shell\install.cmd
```

`verify` 有失败项时退出码为 1，可以直接当闸门。

## 目录职责

| 路径 | 放什么 |
|---|---|
| `gifkit/` | 代码：解析与延时改写（`gifmeta.py`）、查重与接缝（`dups.py`）、重编码（`encoder.py`）、命令行（`cli.py`） |
| `shell/` | 终端命令：`giftoqq-impl.ps1` 模板、`giftoqq.cmd`、`gtq.cmd`、`install.ps1` |
| `tests/` | 用例 19 条，自己造小 GIF，不依赖外部素材 |
| `bin/imports/gifsicle/` | 外部程序 gifsicle.exe（不进仓库，按 README 下载） |
| `data/` | 运行记录 JSON（不进仓库） |
| `.venv/` | 指向共享虚拟环境的 junction（不进仓库） |

## 约定

- 帧延时：普通帧 70ms，原始 ≥110ms 的停顿帧 140ms；
- 尾部和首部逐帧相同的帧是循环接缝：删尾、把时长加到对应首帧，字节级操作不重编码；
- 重编码前先把目标延时写进副本，gifsicle 合并相同相邻帧时延时相加，总时长不变；
- 体积上限默认 2000000 字节，按「不放大」找最大宽度；
- 体积上限内的文件只改写延时字段，图像数据不动（可逐字节比对）。

## 改文件前必看

| 文件 | 要求 | 原因 |
|---|---|---|
| `*.cmd` | 纯 ASCII | cmd 按 OEM 代码页读批处理，UTF-8 中文会被拆行 |
| `*.ps1` | UTF-8 **带 BOM** | Windows PowerShell 5.1 读无 BOM 的 UTF-8 会当 ANSI，中文乱码→语法错误 |

提交时 `.gitattributes` 已固定：`.cmd` 用 CRLF，`.ps1` 保持原样（BOM 别动）。

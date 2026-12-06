# gif-to-QQ

把一堆 GIF 表情包**统一帧延时**、**压到体积上限**（默认 2,000,000 字节，两种"2MB"算法都算过线），
顺手**合并重复帧与循环接缝**，终端一条命令跑完「计划 → 执行 → 验收」。

```
gtq "D:\表情包\动图"
```

## 实测效果

| 文件 | 处理前 | 处理后 | 说明 |
|---|---|---|---|
| 嘴里有人.gif | 9.00MB / 31 帧 / 1220×1079 | 1.99MB / 30 帧 / 744×658 | 一对相同帧合并成 1 帧、延时相加；逐帧误差 0.28 |
| 穗乃香大狗嚼.gif | 0.64MB / 7 帧 | 0.51MB / 6 帧 | 末帧等于首帧（循环接缝），删尾、时长并回首帧；画面零误差 |
| 居中闪亮.gif | 0.27MB / 2 帧 | 原样 | 体积已达标、延时也合规 → 一个字节都不动 |

## 安装

**依赖**

| 需要 | 说明 |
|---|---|
| Windows | 用系统自带的 Windows PowerShell 5.1，不用装 PowerShell 7 |
| Python 3.8+ 带 Pillow | `pip install pillow`；用来解码比较帧、算画质误差 |
| gifsicle（可选） | 只有「体积超上限要重编码」时才用；GPLv2，**本仓库不附带二进制**，去 [kohler/gifsicle releases](https://github.com/kohler/gifsicle/releases) 下 Windows 版，解出 `gifsicle.exe` 放到 `bin/imports/gifsicle/` |

**三步装好命令**

```powershell
git clone https://github.com/Kflho/gif-to-QQ.git
cd gif-to-QQ
powershell -ExecutionPolicy Bypass -File shell\install.ps1
```

然后**新开一个终端窗口**（PATH 才会刷新），敲 `gtq -h` 有输出就成功了。

安装脚本干的事：找到 Python → 把 `shell\giftoqq-impl.ps1` 里的两个路径占位符换成真实路径 →
写到 `%LOCALAPPDATA%\Programs\bin\` → 把这个目录加进**用户 PATH** → 跑一遍自检。

**可选参数**

```powershell
# 指定解释器（不在 .venv 里时）
powershell -ExecutionPolicy Bypass -File shell\install.ps1 -Python "C:\Python312\python.exe"

# 换安装目录
... -Bin "D:\tools\bin"

# 只装文件、不动 PATH（自己管 PATH 的场合）
... -NoPath
```

> 安装脚本会把**当前仓库位置**写死进安装出来的脚本。仓库挪了位置、换了 Python，重跑一次安装即可。

**卸载**：删掉 `%LOCALAPPDATA%\Programs\bin\` 下的 `giftoqq-impl.ps1`、`giftoqq.cmd`、`gtq.cmd`，
再把这个目录从「用户环境变量 Path」里去掉。

## 用法

```powershell
gtq "<目录>"                     # 计划 → 回车确认 → 执行 → 验收
gtq "<目录>" -n                  # 只看计划，不动文件
gtq "<目录>" -y                  # 跳过回车确认
gtq "<目录>" --limit 1900000     # 换体积上限（字节）
gtq "<目录>" --max-width 1200    # 额外宽度上限（只降不升）
gtq "<目录>" --backup "<目录>"   # 处理前备份原件，验收时还能比帧数/时长/画质
giftoqq plan "<目录>"            # 以子命令开头时直通底层命令（目录会自动补成 --root）
giftoqq dups "<目录>"            # 查重复帧：相邻重复、循环接缝、近重复
giftoqq -h
```

**退出码**：`0` 成功、`1` 验收没过、`2` 参数或目录有问题，可以直接当脚本闸门：

```powershell
gtq "D:\表情包\动图" -y; if ($LASTEXITCODE -ne 0) { "有文件没过验收" }
```

## `gtq` 是怎么被认出来的

终端（PowerShell / cmd / Windows Terminal 都一样）拿到一个词，先看别名和内建命令，**没有就去 PATH
里每个目录找同名文件**，按 `PATHEXT`（`.COM;.EXE;.BAT;.CMD;...`）补扩展名，找到第一个就执行它。

所以这里的「缩写」不是什么语法糖，就是**同一个目录下另一个真实存在的文件**：

| 文件 | 内容 |
|---|---|
| `giftoqq.cmd` | 入口：定位同目录的 `giftoqq-impl.ps1`，用 `powershell -File` 跑起来，把参数（`%*`）和退出码原样带回 |
| `gtq.cmd` | 三行：`call "%~dp0giftoqq.cmd" %*` |
| `giftoqq-impl.ps1` | 真逻辑：串 plan / run / verify、写报告、传退出码 |

于是 `gtq` 和 `giftoqq` 在系统看来是两个并列的独立命令，实际都走同一份实现。
**想再加个更短的名字**，把 `gtq.cmd` 复制成 `abc.cmd` 就行，内容一个字都不用改。

为什么不用 PowerShell 的 `alias` 或 `$PROFILE` 函数：

- `New-Alias gtq giftoqq` 只活在**当前这个** PowerShell 会话里，一关窗口就没了；
- 写进 `$PROFILE` 只在 PowerShell 里有效，`cmd.exe`、Windows Terminal 里跑 cmd、资源管理器地址栏、VS Code 任务都认不到；
- PATH 里的 `.cmd` 是系统级入口，上面这些地方**都认**，也能被别的脚本调用。

## 它到底做了什么

GIF 是一串「块」：

```
文件头 "GIF89a" + 逻辑屏幕描述符 + 全局调色板
  ├ 0x21 0xF9  Graphic Control Extension：2 字节帧延时（单位 1/100 秒）
  ├ 0x2C       图像描述符 + 局部调色板 + LZW 像素数据   ← 一帧画面
  ├ 0x21 0xFF  NETSCAPE2.0：循环次数
  └ 0x3B       文件结束
```

命令按这个顺序干活：

1. **计划**：只解析块结构，读出体积、帧数、每帧延时、循环次数，给每个文件定动作：
   - 体积达标 + 延时合规 → `skip`（逐字节不动）
   - 体积达标但延时不合规 → `patch`（只重写延时的 2 个字节，画面无损）
   - 体积超上限 → `encode`（gifsicle 重编码）
2. **执行**
   - `patch`：把每帧延时统一成 70ms / 140ms（原始 ≥110ms 的算停顿帧）。顺带处理**循环接缝**：
     逐帧解码算画面指纹，尾部连续几帧如果和首部逐帧相同（循环一圈又回到开头那种重复），
     删掉尾部图像块、把时长加到对应首帧——循环播放看起来完全一样，体积却降了。
   - `encode`：把目标延时写进副本后交给 gifsicle（`-O3` + lanczos3 + `--resize-colors 256`），
     分辨率用**二分**找「还塞得下的最大宽度」；gifsicle 合并相同相邻帧时会自动把延时相加，节奏不丢。
3. **验收**：重新解析成品，核对体积 < 上限、延时都在允许集合（含合帧产生的 210/280…）、
   帧数没变多、循环仍是无限、总时长等于目标之和、逐帧平均误差 < 8。

## 目录结构

```text
gif-to-QQ/
  gifkit/
    gifmeta.py      解析 GIF 块结构、读写帧延时、删接缝帧、读循环次数
    dups.py         逐帧解码比画面：相邻重复、循环接缝、近重复
    encoder.py      gifsicle 调用、宽度二分、单文件处理
    cli.py          plan / run / verify / dups 四个子命令
  tests/
    test_gifkit.py  19 条用例，自己造小 GIF，不依赖外部素材
  shell/
    giftoqq-impl.ps1 模板（@PROJECT_DIR@ / @PYTHON@ 由安装脚本填入）
    giftoqq.cmd      入口（纯 ASCII）
    gtq.cmd          缩写别名
    install.ps1      注册脚本
    install.cmd      双击/命令行启动 install.ps1
  bin/imports/gifsicle/   自行放 gifsicle.exe（不进仓库）
  data/                   运行记录 JSON（不进仓库）
```

## 改脚本前必看：两个编码坑

| 文件 | 要求 | 为什么 |
|---|---|---|
| `*.cmd` | **纯 ASCII** | cmd.exe 按 OEM 代码页读批处理，UTF-8 中文会被误读、行被拆断，报 `'xxx' 不是内部或外部命令` |
| `*.ps1` | **UTF-8 带 BOM** | Windows PowerShell 5.1 读无 BOM 的 UTF-8 会当 ANSI/GBK，中文乱码导致语法错误（`Missing expression after unary operator`） |

## 测试

```powershell
python tests\test_gifkit.py
```

没装 gifsicle 时，涉及重编码的用例会自动跳过。

## 为什么重编码交给 gifsicle

同一份 `运镜.gif` 缩到 800 宽，三条路线的实测对比：

| 方案 | 体积 | 逐帧平均误差 |
|---|---|---|
| Pillow 重采样 + median-cut 调色板 + 帧差优化 | 2.99MB | 1.83 |
| gifsicle `-O3 --resize-method lanczos3` | 1.23MB | 1.18 |
| gifsicle 加 `--resize-colors 256` | 1.79MB | 0.87 |

gifsicle 直接沿用原调色板缩放，没有重新量化的噪声，LZW 反而更好压；`--resize-colors` 补中间色后
误差最低，体积还比 Pillow 小四成。所以重编码交给 gifsicle，帧延时这种它不擅长的按帧控制，
用字节级改写补上。

## 许可

本仓库代码随意取用。`gifsicle` 是 GPLv2 的第三方程序，请从上游获取。

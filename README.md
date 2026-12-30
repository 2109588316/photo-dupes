# photo-dupes

一个只读的重复照片扫描小工具：递归扫描你指定的照片文件夹，按文件内容找出完全相同的照片，分组列出并标出建议保留的那一份。

**它只列出结果，不会删除、移动、改名或修改任何文件。**

## 功能与安全保证

- **完全只读**：没有任何删除、移动或写入参数；不会改动你的照片，也不会在照片目录里创建文件。
- **精确判重**：先按文件大小分组，再对大小相同的文件计算完整内容的 SHA-256；只有大小和 SHA-256 都相同才算重复。
- **递归扫描多个文件夹**：可以同时传手机备份、电脑备份等多个目录；重复传入或互相包含的目录会自动去重，每个文件只扫描一次。
- **给出保留建议**：每组里把修改时间最早的一份标为“建议保留”，其余标为“重复副本”；修改时间相同则按路径排序。这只是建议，工具不会替你操作。
- **跳过特殊项**：隐藏文件和隐藏目录（`.` 开头）、符号链接、0 字节文件、非照片文件不参与扫描。
- **出错不中断**：个别文件或目录无法读取时，会在标准错误里提醒并跳过，其余文件继续扫描。
- **零第三方运行时依赖**：只需要 Python 3.10 或更高版本。

## 支持的照片格式

按扩展名识别，不区分大小写：

`.jpg` `.jpeg` `.jfif` `.png` `.gif` `.webp` `.bmp` `.tif` `.tiff` `.heic` `.heif` `.avif` `.dng` `.cr2` `.nef` `.arw` `.raf` `.orf` `.rw2`

其他类型的文件（文档、视频、压缩包等）会被忽略。

## 重复是怎么判定的

- 只认**内容完全相同**的照片：文件名、所在文件夹、扩展名可以不同，只要字节内容和大小完全一致，就会归入同一组。
- 文件大小相同但内容不同，不算重复；连拍、截图、修过的照片只是相似，不会被当成重复。
- 本工具不做“相似图片”识别，只做精确重复检测。
- 重复组按“多余副本合计大小”从大到小排序；大小相同再按单份大小和哈希排序。
- 每组文件按“修改时间从早到晚、路径字典序”排列，排在第一的标为“建议保留”。

## 安装

需要 Python 3.10 或更高版本。

```bash
git clone https://github.com/2109588316/photo-dupes.git
cd photo-dupes

python3 -m venv .venv
source .venv/bin/activate  # Windows 使用 .venv\Scripts\activate

python -m pip install -e .
```

安装完成后可以直接使用 `photo-dupes` 命令，也可以用 `python -m photo_dupes`。如果只想安装而不改动源码，把 `python -m pip install -e .` 换成 `python -m pip install .` 即可。

## 使用方法

```bash
photo-dupes ~/Pictures                              # 扫描一个文件夹
photo-dupes ~/Pictures ~/Backup/Phone               # 同时扫描多个文件夹
python -m photo_dupes ~/Pictures                    # 不安装命令时在仓库目录运行
```

### 命令行选项

| 参数 | 说明 |
| --- | --- |
| `FOLDER [FOLDER ...]` | 要扫描的文件夹，至少传一个；会递归扫描子文件夹。 |
| `-h`, `--help` | 显示帮助信息。 |

输出分两部分：扫描结果和重复组打印到标准输出（stdout），无法读取项目的提醒打印到标准错误（stderr）。退出码：扫描正常完成返回 `0`（即使有部分文件读取提醒）；文件夹不存在或路径不是文件夹返回 `1`；缺少参数由命令行解析返回 `2`。

## 真实例子

下面的例子只在临时目录里创建几个假照片文件，不会碰真实照片，命令可以直接复制执行。先准备临时目录：

```bash
export DEMO=$(mktemp -d)
python3 - <<'PY'
import os
from datetime import datetime
from pathlib import Path

root = Path(os.environ["DEMO"])
files = {
    "手机备份/IMG_0001.jpg": ("same-photo-content-A", datetime(2026, 12, 1, 10, 0)),
    "电脑备份/IMG_0001.jpg": ("same-photo-content-A", datetime(2026, 12, 2, 10, 0)),
    "电脑备份/旧照片/IMG_0001 (1).JPG": ("same-photo-content-A", datetime(2026, 12, 3, 10, 0)),
    "手机备份/IMG_0002.jpg": ("diff-photo-content-B", datetime(2026, 12, 4, 10, 0)),
    "手机备份/截图.png": ("other-photo-content", datetime(2026, 12, 5, 10, 0)),
}
for name, (content, moment) in files.items():
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    timestamp = moment.timestamp()
    os.utime(path, (timestamp, timestamp))
PY
```

运行扫描：

```bash
photo-dupes "$DEMO"
```

输出（`/tmp/...` 的临时路径会因机器而异）：

```text
重复照片扫描结果（只读，不会删除、移动或修改任何文件）
扫描文件夹：
  /tmp/photo-dupes-demo.bWUvm1
扫描照片：5 个（共 99 B）

发现 1 组重复照片：涉及 3 个文件，其中 2 个是多余副本，多余副本合计 40 B

第 1 组：3 份相同文件，每份 20 B
  SHA-256：177c9856a2546daa…
  [建议保留] /tmp/photo-dupes-demo.bWUvm1/手机备份/IMG_0001.jpg（修改时间 2026-12-01 10:00:00）
  [重复副本] /tmp/photo-dupes-demo.bWUvm1/电脑备份/IMG_0001.jpg（修改时间 2026-12-02 10:00:00）
  [重复副本] /tmp/photo-dupes-demo.bWUvm1/电脑备份/旧照片/IMG_0001 (1).JPG（修改时间 2026-12-03 10:00:00）

提示：本工具只读扫描，只列出重复组，不会删除、移动或修改任何文件。
```

结果说明：

- 共扫描 5 个照片文件。`手机备份/IMG_0001.jpg`、`电脑备份/IMG_0001.jpg`、`电脑备份/旧照片/IMG_0001 (1).JPG` 三份内容完全相同，归为第 1 组；最早修改的 `手机备份/IMG_0001.jpg` 被标为“建议保留”，另外两份是重复副本。
- `手机备份/IMG_0002.jpg` 和 `IMG_0001.jpg` 大小都是 20 字节，但内容不同，所以没有被误判为重复。
- `手机备份/截图.png` 只有一份，不是重复。
- 运行结束后，临时目录里的文件、内容和修改时间都没有任何变化。

`SHA-256` 一行只显示哈希前 16 位方便阅读；判重时内部比较的是完整 SHA-256。

## 开发与测试

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest
```

测试全部在临时目录中进行，不会读取真实照片。覆盖照片扩展名识别、递归扫描与重叠目录去重、隐藏项/符号链接/空文件跳过、精确重复与“同大小不同内容”区分、建议保留与分组排序、只读快照校验、读取失败提醒、CLI 输出、退出码和参数错误。当前测试结果：`37 passed`。

## 项目结构

```text
photo-dupes/
├── src/photo_dupes/
│   ├── __init__.py        # 包导出
│   ├── __main__.py        # python -m photo_dupes 入口
│   ├── cli.py             # 命令行参数、输出格式化
│   └── core.py            # 扫描、SHA-256 计算、重复分组
├── tests/
│   ├── test_cli.py
│   └── test_core.py
├── pyproject.toml
└── README.md
```

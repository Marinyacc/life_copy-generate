# 《人生副本》视频自动化合成系统：使用文档

## 1. 系统概述

本系统是一个 Python CLI 批量视频生成器：输入纯文本主题列表，自动完成
“AI 文案 -> 分镜规划 -> 分镜图片 -> 分镜旁白 -> 字幕/时间轴/背景音乐 -> FFmpeg 合成”，
输出适合 B 站/YouTube 的 1920x1080、30fps、H.264 + AAC 横屏成片。

每个主题输出：

```text
output/<slug>/<slug>.mp4
output/<slug>/<slug>.srt
```

成功主题的中间文件（分镜图片、分镜音频、ASS、临时视频片段）会在合成完成后自动清理。

## 2. 环境准备

### 2.1 依赖

- Python 3.14+
- venv + pip
- 无需安装系统 FFmpeg；FFmpeg 二进制由 `imageio-ffmpeg` 提供

### 2.2 安装

在项目根目录执行：

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/macOS

python -m pip install -r requirements.txt
python -m pip install -e .
```

### 2.3 API Key

系统通过 SiliconFlow 调用文案、图片、语音模型。API Key 只从环境变量或 `.env` 读取，
不允许写入代码、配置文件或仓库。

方式一：环境变量

```bash
set SILICONFLOW_API_KEY=sk-xxxx     # Windows CMD
$env:SILICONFLOW_API_KEY="sk-xxxx"  # PowerShell
```

方式二：项目根目录创建 `.env`

```text
SILICONFLOW_API_KEY=sk-xxxx
```

`.env.example` 已提供模板。未配置 API Key 时，所有命令启动即失败并返回退出码 `2`。

## 3. 配置

将示例配置复制为实际配置：

```bash
copy config.example.yaml config.yaml   # Windows
# cp config.example.yaml config.yaml   # Linux/macOS
```

主要配置项：

| 配置段 | 说明 |
| --- | --- |
| `app.output_dir` | 最终 MP4/SRT 输出根目录，默认 `output` |
| `app.runs_dir` | 运行状态和中间工作目录，默认 `.runs` |
| `app.run_id` | 显式指定 run id；缺省自动生成 `YYYYMMDD_001` |
| `siliconflow` | base URL、API Key 环境变量名、超时、阶段重试次数、指数退避参数 |
| `copy` | 文案模型列表、章节/字数/时长约束、字符速度估算 |
| `image` | 图片模型列表、`image_size`、风格前缀、下载超时 |
| `tts` | 语音模型列表、音色、采样率、语速、增益 |
| `render` | 分辨率、帧率、编码参数、分镜时长、转场、字幕、BGM、运镜参数 |
| `cost_limits` | 单主题文案 token、图片数量、TTS 字符数上限 |
| `safety` | 内容安全过滤开关和自定义敏感词文件 |

模型列表顺序即调用优先级，失败时按列表顺序自动切换；不要把模型名硬编码进命令行。

## 4. 输入文件

`topics.txt` 每行一个主题：

```text
# 整行注释会被忽略
如果人生可以重来一次

30 岁以后如何停止内耗
那些在深夜改变命运的选择
```

规则：

- 使用 UTF-8（自动忽略 BOM）
- 忽略空行和以 `#` 开头的整行注释
- 不解析行内 `#`，例如 `人生副本 #3` 是合法主题
- 保留输入顺序，不去重
- 单主题限制为 1-500 个 Unicode 字符，超长主题标记为 `skipped`

## 5. CLI 使用

### 5.1 generate

```bash
python -m life_copy generate topics.txt --out output --config config.yaml
```

参数：

- `topics.txt`：必填，主题列表文件
- `--out`：覆盖配置中的输出目录
- `--config`：配置文件路径，默认 `config.yaml`

流程：

1. 解析并安全过滤主题；
2. 为每个主题创建 `pending` 记录；
3. 顺序执行 `copy -> image -> tts -> render`；
4. 单主题失败不阻断其他主题；
5. 成功后清理中间文件。

### 5.2 resume

```bash
python -m life_copy resume --run-id 20260829_001
```

- 跳过 `succeeded` 和 `skipped` 的终态主题；
- 恢复 `pending`、`failed`、`running` 的主题；
- 按阶段复用已有 `script.json`、`shots.json`、图片和音频，避免重复付费生成；
- 不读取新的 `topics.txt`，只处理 manifest 中已有的主题。

### 5.3 status

```bash
python -m life_copy status --run-id 20260829_001
```

输出每个主题的最新状态，并打印汇总：

```text
total=3 succeeded=1 failed=1 skipped=1 running=0 pending=0
```

### 5.4 退出码

| 退出码 | 含义 |
| --- | --- |
| `0` | 全部成功，没有失败任务 |
| `1` | 未知错误 |
| `2` | 配置、输入或 CLI 参数错误 |
| `3` | 批处理完成，但存在失败任务 |

## 6. 状态与产物

任务状态：

```text
pending / running / succeeded / failed / skipped
```

阶段：

```text
copy（含 shot_planner） / image / tts / render
```

运行目录：

```text
.runs/<run_id>/
├── manifest.jsonl          # 追加写 UTF-8 JSONL 状态快照
├── provider_events.jsonl   # Provider 调用、模型切换、成本事件
└── work/
    └── <slug>/
        ├── script.json
        ├── shots.json
        ├── images/
        └── audio/
```

输出目录：

```text
output/
├── manifest.jsonl
└── <slug>/
    ├── <slug>.mp4
    └── <slug>.srt
```

## 7. 背景音乐

把无版权/已授权 BGM 放入 `assets/bgm/`，文件名格式：

```text
<mood>__<title>.<ext>
```

示例：

```text
calm__night.mp3
tense__threshold.wav
```

支持扩展名：`.mp3`、`.wav`、`.m4a`、`.aac`、`.ogg`、`.flac`。

首批 mood：

```text
calm tense mysterious uplifting sad warm epic
```

- 每个分镜按所属章节的 `bgm_mood` 选择素材；
- 同一 mood 有多个文件时按分镜序号轮询；
- 无匹配 mood 时从全局列表轮询；
- 没有 BGM 文件时视频仍可合成，只输出 warning；
- 旁白出现时通过 `sidechaincompress` 将 BGM 压到配置的 `bgm_duck_level_db`（默认 -20 dB）。

## 8. 内容安全

主题在调用任何 AI Provider 前执行本地规则过滤：

- 明显违法、极端暴力、敏感政治关键词；
- `safety.blocked_keywords_file` 可配置每行一个自定义敏感词/正则文件；
- 可通过 `block_violence`、`block_illegal`、`block_sensitive_politics` 关闭对应类别。

被拒绝主题：

- 不调用任何 AI 接口；
- manifest 状态为 `skipped`；
- `error` 字段写入拒绝原因；
- 不生成输出目录。

## 9. 成本控制

`cost_limits` 支持三类上限：

| 上限 | 默认值 | 触发阶段 |
| --- | --- | --- |
| `max_copy_tokens` | 6000 | 文案生成前/后 |
| `max_images` | 80 | 分镜规划后、图片生成前 |
| `max_tts_chars` | 20000 | 语音生成前 |

超限主题标记为 `failed`，`error` 写入 `cost_limit_exceeded` 及具体上限信息，不再进入后续阶段。

每次 Provider 调用、模型切换和成本都会追加到 `.runs/<run_id>/provider_events.jsonl`。

## 10. 测试

安装测试依赖后执行：

```bash
python -m pytest tests/unit -q
python -m pytest tests/integration -q
python -m pytest -q -m "not e2e"
```

真实 E2E 需要 `SILICONFLOW_API_KEY` 和网络，仅在明确需要时运行：

```bash
python -m pytest -m e2e
```

## 11. 常见问题

### API Key 缺失

```text
环境变量 SILICONFLOW_API_KEY 未设置
```

设置环境变量或在项目根目录创建 `.env` 后重试，命令返回退出码 `2`。

### FFmpeg 找不到

确认 `imageio-ffmpeg` 已安装。系统会通过 `imageio_ffmpeg.get_ffmpeg_exe()` 定位二进制，
不依赖系统 PATH。`imageio-ffmpeg 0.6.0` 不包含 ffprobe，媒体探测自动回退到解析
`ffmpeg -i` 输出。

### 单个主题失败导致整个批次中断

不会。每个主题独立捕获异常并写入 manifest，批次会继续处理后续主题，CLI 最终返回退出码 `3`。

### 中断后如何继续

执行 `resume --run-id <run_id>`。已完成图片/音频会复用，不会重复生成。

### 输出目录出现中间文件

成功主题默认执行 `cleanup_intermediates`，删除 `.runs/<run_id>/work/<slug>`。
若配置为 `false` 或主题失败，中间文件会保留用于排查。

## 12. 与设计文档的关系

- 需求与设计的唯一事实来源：`docs/`；
- 验收事实来源：`tests/`；
- 本项目实现以 `docs/01` 至 `docs/08` 为契约，所有可运行参数均来自 `config.yaml`。

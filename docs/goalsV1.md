# 《人生副本》类视频自动化合成系统需求文档

## 1. Summary

用 Python 实现一个命令行批量生成器：输入纯文本主题列表，自动完成“AI 文案 -> AI 分镜图片 -> AI 旁白 -> 字幕/背景音乐 -> 视频合成”，输出适合 B 站/YouTube 的横屏成片。

- 输出规格：16:9，1920x1080，30fps，H.264 + AAC，单条 5-8 分钟。
- 输入：`topics.txt`，每行一个主题，UTF-8，忽略空行和 `#` 注释。
- 交付：每个主题输出 `MP4` + 同名 `SRT`，中间文件自动清理。
- AI 服务：SiliconFlow 统一接入，优先免费/低价模型，受限时自动切换低价付费兜底。
- 当前环境：Python 3.14 可用，无系统 FFmpeg，无本地 GPU。

## 2. 核心流程

每个主题按以下阶段顺序执行，阶段产物进入临时工作目录，成功成片后只保留最终 MP4 和 SRT：

1. 读取主题，生成固定“人生副本”文案：进入副本、3-5 个章节、副本结算/金句。
2. 解析文案为结构化脚本，校验字数、章节数、图片提示词和预期时长，并规划 60-80 个约 5 秒的分镜。
3. 将每章旁白切分为约 5 秒的字幕分镜，每个分镜生成一张 16:9 概念插画，单条成片 60-80 张，只统一风格，不固定人物外观。
4. 每个分镜生成沉稳男声旁白，默认中文普通话。
5. 用分镜音频时长计算画面时长，加入短时缩放/平移运镜、转场、烧录字幕、背景音乐和片头片尾。
6. 合成 MP4，生成 SRT，写入清单，删除中间文件。

## 3. 功能与接口

### CLI

```text
python -m life_copy generate topics.txt --out output --config config.yaml
python -m life_copy resume --run-id <run_id>
python -m life_copy status --run-id <run_id>
```

### 脚本结构

```json
{
  "video_id": "topic_safe_slug",
  "title": "本期标题",
  "hook": "开场独白",
  "chapters": [
    {
      "index": 1,
      "heading": "章节标题",
      "narration": "本章旁白",
      "image_prompt": "本章图片提示词",
      "bgm_mood": "calm"
    }
  ],
  "ending": "结尾金句",
  "tags": ["人生副本"]
}
```

### 任务状态

```json
{
  "run_id": "20260829_001",
  "topic": "原始主题",
  "status": "pending|running|succeeded|failed|skipped",
  "stage": "copy|image|tts|render",
  "output_path": "output/topic_safe_slug/topic_safe_slug.mp4",
  "attempts": 2,
  "error": null,
  "updated_at": "2026-08-29T12:00:00Z"
}
```

## 4. AI Provider 与默认配置

统一通过 SiliconFlow 的 OpenAI-compatible 接口接入，模型名全部放入 `config.yaml`，不在代码中硬编码。默认优先级如下，失败时自动切换：

- 文案模型：`deepseek-ai/DeepSeek-V3`，兜底 `Qwen/Qwen2.5-7B-Instruct`。
- 图片模型：`black-forest-labs/FLUX.1-schnell`，兜底 `Kwai-Kolors/Kolors`。
- 语音模型：`fishaudio/fish-speech-1.5`，兜底 `IndexTeam/IndexTTS-2`。

限流或免费额度耗尽时，自动切到同平台低价付费模型，并记录本次 API 成本和切换原因。所有 API Key 从 `.env` 或环境变量读取，不进入代码或仓库。

## 5. 视频合成规则

- 每个分镜图片与对应字幕旁白对齐，目标约 5 秒，最短 4 秒，最长不超过音频时长 + 0.5 秒。
- 运镜：随机轻微缩放或平移，禁止镜头抖动，每个分镜独立短时运镜，统一转场为 0.4 秒淡入淡出。
- 字幕：画面底部居中，安全边距 8%，中文优先换行，单行最长 18 个中文字符；默认黑底白字描边，同时输出 SRT。
- 背景音乐：读取本地 `assets/bgm/`，文件名使用 `mood__title.ext`；按分镜所属章节的 `bgm_mood` 选择，无匹配时轮询选择，旁白出现时自动压到 -20 dB。
- 片头：黑底标题；片尾：黑底结束金句。
- FFmpeg 不依赖系统安装，使用 `imageio-ffmpeg` 或 Python 包内提供的 FFmpeg 二进制。

## 6. 错误处理与成本控制

- 每个主题独立失败，不阻断其他主题；状态持久化到 `.runs/<run_id>/manifest.jsonl`。
- API 调用指数退避重试，单阶段最多 3 次，全部失败则标记主题失败。
- 已成功主题在 `resume` 时自动跳过；`generate` 默认检测已有输出并跳过。
- 成本上限可配置：单视频最大文案 token、图片数量（默认 80）、TTS 字符数；超限停止当前主题。
- 生成前做基础内容安全过滤，拒绝违法、暴力、敏感政治等主题。
- 输出目录名使用主题的安全 slug，避免非法文件名字符。

## 7. 测试与验收

### 单元测试

- `topics.txt` 解析、注释和空行过滤。
- 文案 JSON 校验、章节数和时长估算，以及分镜规划校验。
- Provider 请求构造、模型切换、限流重试和成本统计。
- 分镜字幕、时间轴生成和文件名 slug。

### 集成测试

- Mock SiliconFlow 三个 Provider，跑通一条 60-80 分镜的短脚本并验证输出 MP4 和 SRT。
- 验证分辨率、帧率、音频采样率、分镜数量、字幕同步、BGM 压音和中间文件清理。
- 构造 API 失败，验证重试、模型兜底和失败状态写入。

### 端到端验收

- 提供 3 个主题的 `topics.txt`，全自动生成 3 个 MP4，每条 5-8 分钟，无需人工介入。
- 中断后执行 `resume`，已完成主题被跳过，失败主题继续处理。
- 输出目录只包含 MP4、SRT 和清单文件，没有中间图片或分镜音频残留；manifest 中图片数量为 60-80。
- 人工抽查文案结构、概念插画风格统一性、分镜数量与节奏、旁白自然度、字幕无遮挡和 BGM 响度。

## 8. 默认假设

- 文案、旁白、字幕均为简体中文。
- 用户无本地 GPU，所有 AI 能力走云端。
- 背景音乐来自用户维护的本地无版权/授权素材库，不接在线音乐服务。
- 只保留最终成片和字幕，不默认保留分镜资产。
- 首批仅做 16:9 横屏，不实现竖屏或多平台模板。

---
name: hunyuan-image
description: >-
  调用腾讯混元生图 API 根据文本描述生成高质量图片。
  支持单张生成、批量生成、自定义分辨率（竖版/横版/方形）、prompt 扩写、thinking 模式等。
  当用户提到"生成图片""画一张图""混元生图""文生图""AI生图""hunyuan image""generate image"
  "帮我配图""给我画""生成封面""做张海报"时，应使用此技能。
  也适用于其他 skill 需要图片生成能力时作为依赖调用。
  不适用于：图片编辑、图片识别、视频生成。
---

# 混元生图技能

## 概述

本技能封装了腾讯混元生图 API（`hunyuan-image-v3.0`），提供文本生成图片的能力。可作为独立技能使用，也可被其他技能（如视频生成）作为图片生成依赖调用。

**核心能力**：文字描述 → AI 生成高质量图片 → 保存到本地

## 前置依赖

| 依赖 | 用途 | 安装 |
|------|------|------|
| Python ≥3.10 | 脚本运行 | `python --version` |
| requests | HTTP 请求 | `pip install -r requirements.txt` |
| 混元 API Key | API 认证 | 配置到 `.env` 文件 |

## 环境配置

1. 复制 `.env.example` 为 `.env`
2. 填入你的 API Key：

```env
# 必填
HUNYUAN_API_KEY=你的APIKey

# 可选（有默认值）
HUNYUAN_API_ENDPOINT=https://hunyuanapi.woa.com
HUNYUAN_MODEL=hunyuan-image-v3.0-v1.0.4
```

3. 安装依赖：

```bash
cd hunyuan-image
pip install -r requirements.txt
```

## API 接口说明

| 项目 | 值 |
|------|---|
| 接口 | `POST /openapi/v1/images/ar/generations` |
| 认证 | `Authorization: Bearer {API_KEY}` |
| 响应 | 同步返回 `{ id, created, data: [{ url, revised_prompt }] }` |
| 图片有效期 | URL 有效 24 小时 |
| 建议超时 | 2 分钟（开启 revise 时 prompt 扩写耗时较长） |

### 分辨率约束（v3.0-v1.0.4）

- 宽高均在 **[512, 2048]** 像素范围内
- **宽 × 高 ≤ 1024 × 1024**（即面积不超过 1,048,576 像素）
- `size` 格式：`{宽}x{高}`，如 `768x1280`

常用尺寸：

| 用途 | 尺寸 | 比例 |
|------|------|------|
| 方形 | `1024x1024` | 1:1 |
| 竖版（抖音/小红书） | `768x1280` | 3:5 |
| 竖版（手机壁纸） | `720x1280` | 9:16 |
| 横版（公众号/B站封面） | `1280x720` | 16:9 |
| 横版 | `1024x768` | 4:3 |

### 请求参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `model` | string | 是 | 模型名称，默认 `hunyuan-image-v3.0-v1.0.4` |
| `prompt` | string | 是 | 文本描述，最长 8192 字符 |
| `size` | string | 否 | 格式 `宽x高`，默认 `1024x1024` |
| `seed` | int | 否 | 随机种子（仅生成1张时生效），范围 [1, 4294967295] |
| `footnote` | string | 否 | 水印文字，≤16 字符 |
| `revise` | object | 否 | `{"value": true/false}`，默认开启，扩写 prompt 提升效果，增加约 30s |
| `enable_thinking` | object | 否 | `{"value": true/false}`，开启 thinking 模式，效果更好但耗时最大 60s |

## 使用方式

### 单张生成

```bash
python scripts/generate_image.py \
  --prompt "赛博朋克风格的城市夜景，霓虹灯闪烁" \
  --output output/city.png

# 指定竖版尺寸
python scripts/generate_image.py \
  --prompt "电竞赛场，红色灯光，巨大LED屏幕" \
  --width 768 --height 1280 \
  --output output/esports.png

# 关闭扩写 + 固定种子
python scripts/generate_image.py \
  --prompt "一只橘猫在窗台上晒太阳" \
  --no-revise --seed 42 \
  --output output/cat.png
```

### 批量生成

```bash
# 从 JSON 文件批量生成
python scripts/generate_image.py \
  --batch input/prompts.json \
  --output-dir output/batch/ \
  --concurrency 2

# 指定统一尺寸
python scripts/generate_image.py \
  --batch input/prompts.json \
  --output-dir output/ \
  --width 768 --height 1280 \
  --concurrency 3
```

批量输入 JSON 格式：

```json
[
  { "prompt": "描述1", "filename": "scene-0.png" },
  { "prompt": "描述2", "filename": "scene-1.png" },
  { "prompt": "描述3", "filename": "cover.png" }
]
```

### 被其他 Skill 调用（Python API）

```python
import sys
sys.path.insert(0, 'path/to/hunyuan-image/scripts')
from generate_image import HunyuanImageClient

client = HunyuanImageClient()  # 自动从 .env 读取配置
result = client.generate(
    prompt="电竞赛场，红色霓虹灯",
    width=768, height=1280,
)
client.save_image(result, "output/scene.png")
```

## 文件结构

```
hunyuan-image/
├── SKILL.md                  # 本文件 — 技能说明
├── .env                      # 环境变量（不提交 Git）
├── .env.example              # 环境变量模板
├── .gitignore                # Git 忽略规则
├── requirements.txt          # Python 依赖
├── scripts/
│   └── generate_image.py     # 主脚本（CLI + Python API）
└── output/                   # 默认输出目录（自动创建）
```

## Prompt 写作技巧

- **中文描述效果好**：混元对中文理解能力强，推荐用中文写 prompt
- **开启 revise**：默认开启，模型会自动扩写丰富细节
- **场景化描述**：描述具体画面比抽象概念效果好
  - 好：`雨天的竹林小路，远处有一座古亭，雾气弥漫`
  - 差：`自然风景`
- **风格关键词**：`电影感`、`赛博朋克`、`水彩风`、`油画风`、`极简`、`扁平插画`
- **排除不想要的**：用 `不要文字`、`不要水印`、`不要人物` 等

## 常见问题

### API 返回 502
`hunyuanapi.woa.com` 是内网地址，需要在腾讯内网或 VPN 环境下访问。

### 图片 URL 过期
API 返回的图片 URL 有效期 24 小时。脚本会自动下载保存到本地，不用担心过期。

### 超时
开启 `revise` 约增加 30s，开启 `enable_thinking` 约增加 60s。脚本默认超时 2 分钟。

### 分辨率不支持
脚本会自动将用户指定的宽高调整到满足约束的最接近值（宽高 [512,2048]，面积 ≤ 1024×1024）。

## 快速参考

```bash
# 单张（默认 1024x1024）
python scripts/generate_image.py --prompt "描述" --output out.png

# 竖版 9:16
python scripts/generate_image.py --prompt "描述" -W 768 -H 1280 --output out.png

# 横版 16:9
python scripts/generate_image.py --prompt "描述" -W 1280 -H 720 --output out.png

# 批量
python scripts/generate_image.py --batch prompts.json --output-dir output/ -c 2

# 关闭扩写 + thinking 模式
python scripts/generate_image.py --prompt "描述" --no-revise --thinking --output out.png
```

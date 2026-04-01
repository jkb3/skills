#!/usr/bin/env python3
"""
混元生图脚本 — 调用腾讯混元生图 API 生成图片

接口: POST /openapi/v1/images/ar/generations
认证: Bearer Token
响应: 同步返回 { id, created, data: [{ url, revised_prompt }] }

支持:
  - 单张生成 (CLI)
  - 批量生成 (JSON 输入)
  - Python API 调用 (import HunyuanImageClient)
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# ─── 配置 ────────────────────────────────────────────────

SKILL_ROOT = Path(__file__).resolve().parent.parent

def load_env() -> None:
    """从 .env 文件加载环境变量"""
    env_path = SKILL_ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("\"'")
        if key and key not in os.environ:
            os.environ[key] = value

load_env()


@dataclass
class HunyuanConfig:
    api_key: str = field(default_factory=lambda: os.environ.get("HUNYUAN_API_KEY", ""))
    endpoint: str = field(default_factory=lambda: os.environ.get("HUNYUAN_API_ENDPOINT", "https://hunyuanapi.woa.com"))
    model: str = field(default_factory=lambda: os.environ.get("HUNYUAN_MODEL", "hunyuan-image-v3.0-v1.0.4"))
    timeout: int = 120  # 2 分钟


# ─── 分辨率校验 ──────────────────────────────────────────

MAX_AREA = 1024 * 1024
MIN_DIM = 512
MAX_DIM = 2048


def validate_size(width: int, height: int) -> tuple[int, int]:
    """校验并修正分辨率，满足 API 约束"""
    w = max(MIN_DIM, min(MAX_DIM, width))
    h = max(MIN_DIM, min(MAX_DIM, height))

    if w * h > MAX_AREA:
        scale = math.sqrt(MAX_AREA / (w * h))
        w = max(MIN_DIM, int(w * scale))
        h = max(MIN_DIM, int(h * scale))

    return w, h


# ─── HTTP 工具 ────────────────────────────────────────────

def _http_post(url: str, headers: dict[str, str], body: dict[str, Any], timeout: int) -> dict[str, Any]:
    """发送 POST 请求，返回解析后的 JSON"""
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp_data = resp.read().decode("utf-8")
            return json.loads(resp_data)
    except urllib.error.HTTPError as e:
        body_text = ""
        try:
            body_text = e.read().decode("utf-8")[:500]
        except Exception:
            pass
        raise RuntimeError(f"API 错误 (HTTP {e.code}): {body_text}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"网络错误: {e.reason}") from e


def _download_file(url: str, output_path: Path, timeout: int = 60) -> None:
    """下载文件到本地"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        with open(output_path, "wb") as f:
            while True:
                chunk = resp.read(8192)
                if not chunk:
                    break
                f.write(chunk)


# ─── 混元生图客户端 ──────────────────────────────────────

class HunyuanImageClient:
    """混元生图 API 客户端，支持单张和批量生成"""

    def __init__(self, config: HunyuanConfig | None = None) -> None:
        self.config = config or HunyuanConfig()
        if not self.config.api_key:
            raise ValueError(
                "未配置 HUNYUAN_API_KEY。\n"
                "请在 .env 文件中设置: HUNYUAN_API_KEY=你的APIKey\n"
                f"或设置环境变量: export HUNYUAN_API_KEY=你的APIKey"
            )

    @property
    def _url(self) -> str:
        return f"{self.config.endpoint}/openapi/v1/images/ar/generations"

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.config.api_key}",
        }

    def generate(
        self,
        prompt: str,
        width: int = 1024,
        height: int = 1024,
        seed: int | None = None,
        footnote: str | None = None,
        revise: bool = True,
        thinking: bool = False,
    ) -> dict[str, Any]:
        """
        生成图片，返回 API 原始响应。

        Returns:
            { "id": str, "created": int, "data": [{ "url": str, "revised_prompt": str }] }
        """
        w, h = validate_size(width, height)
        size = f"{w}x{h}"

        body: dict[str, Any] = {
            "model": self.config.model,
            "prompt": prompt,
            "size": size,
        }

        if seed is not None:
            body["seed"] = seed
        if footnote:
            body["footnote"] = footnote[:16]
        if not revise:
            body["revise"] = {"value": False}
        if thinking:
            body["enable_thinking"] = {"value": True}

        return _http_post(self._url, self._headers, body, self.config.timeout)

    def generate_and_save(
        self,
        prompt: str,
        output: str | Path,
        width: int = 1024,
        height: int = 1024,
        seed: int | None = None,
        footnote: str | None = None,
        revise: bool = True,
        thinking: bool = False,
    ) -> dict[str, Any]:
        """生成图片并保存到本地，返回 API 响应"""
        result = self.generate(
            prompt=prompt, width=width, height=height,
            seed=seed, footnote=footnote, revise=revise, thinking=thinking,
        )
        self.save_image(result, output)
        return result

    @staticmethod
    def save_image(result: dict[str, Any], output: str | Path) -> Path:
        """从 API 响应中提取图片 URL 并下载保存"""
        output = Path(output)
        data = result.get("data")
        if not data or not isinstance(data, list) or len(data) == 0:
            raise RuntimeError(f"API 响应中无图片数据: {json.dumps(result)[:500]}")

        url = data[0].get("url")
        if not url:
            raise RuntimeError(f"API 响应中无图片 URL: {json.dumps(data[0])[:500]}")

        _download_file(url, output)
        return output

    def batch_generate(
        self,
        tasks: list[dict[str, Any]],
        output_dir: str | Path,
        width: int = 1024,
        height: int = 1024,
        concurrency: int = 2,
        revise: bool = True,
        thinking: bool = False,
    ) -> dict[str, int]:
        """
        批量生成图片。

        Args:
            tasks: [{ "prompt": str, "filename": str }, ...]
            output_dir: 输出目录
            width, height: 统一尺寸（单个任务也可覆盖）
            concurrency: 并发数
            revise, thinking: 全局开关

        Returns:
            { "total": int, "success": int, "failed": int }
        """
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        total = len(tasks)
        success = 0
        failed = 0

        def _run_task(task: dict[str, Any]) -> tuple[str, bool, str]:
            filename = task.get("filename", f"image-{tasks.index(task)}.png")
            prompt = task["prompt"]
            w = task.get("width", width)
            h = task.get("height", height)
            output = output_dir / filename

            try:
                result = self.generate(
                    prompt=prompt, width=w, height=h,
                    seed=task.get("seed"), footnote=task.get("footnote"),
                    revise=revise, thinking=thinking,
                )
                self.save_image(result, output)
                revised = result.get("data", [{}])[0].get("revised_prompt", "")
                return filename, True, revised[:80] if revised else ""
            except Exception as e:
                return filename, False, str(e)

        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = {pool.submit(_run_task, task): task for task in tasks}
            for future in as_completed(futures):
                filename, ok, info = future.result()
                if ok:
                    success += 1
                    size_kb = (output_dir / filename).stat().st_size / 1024
                    print(f"  ✅ {filename} ({size_kb:.0f}KB)", flush=True)
                    if info:
                        print(f"     改写: {info}...", flush=True)
                else:
                    failed += 1
                    print(f"  ❌ {filename}: {info}", flush=True)

        return {"total": total, "success": success, "failed": failed}


# ─── CLI ──────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="混元生图 — 文本生成图片",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 单张生成
  python generate_image.py --prompt "赛博朋克城市" --output city.png

  # 竖版 9:16
  python generate_image.py --prompt "电竞赛场" -W 768 -H 1280 -o scene.png

  # 批量生成
  python generate_image.py --batch prompts.json --output-dir output/ -c 2
        """,
    )

    # 单张模式
    parser.add_argument("--prompt", "-p", type=str, help="图片描述（单张模式）")
    parser.add_argument("--output", "-o", type=str, help="输出路径（单张模式）")

    # 批量模式
    parser.add_argument("--batch", "-b", type=str, help="批量 JSON 文件路径")
    parser.add_argument("--output-dir", "-d", type=str, default="output", help="批量输出目录（默认 output/）")

    # 通用选项
    parser.add_argument("--width", "-W", type=int, default=1024, help="图片宽度（默认 1024）")
    parser.add_argument("--height", "-H", type=int, default=1024, help="图片高度（默认 1024）")
    parser.add_argument("--seed", "-s", type=int, default=None, help="随机种子")
    parser.add_argument("--footnote", type=str, default=None, help="水印文字（≤16字符）")
    parser.add_argument("--no-revise", action="store_true", help="关闭 prompt 扩写")
    parser.add_argument("--thinking", action="store_true", help="开启 thinking 模式（效果更好，耗时更长）")
    parser.add_argument("--concurrency", "-c", type=int, default=2, help="批量并发数（默认 2）")

    # 配置覆盖
    parser.add_argument("--api-key", type=str, default=None, help="覆盖 HUNYUAN_API_KEY")
    parser.add_argument("--endpoint", type=str, default=None, help="覆盖 HUNYUAN_API_ENDPOINT")
    parser.add_argument("--model", type=str, default=None, help="覆盖 HUNYUAN_MODEL")

    return parser.parse_args()


def main() -> None:
    args = parse_args()

    # 配置覆盖
    if args.api_key:
        os.environ["HUNYUAN_API_KEY"] = args.api_key
    if args.endpoint:
        os.environ["HUNYUAN_API_ENDPOINT"] = args.endpoint
    if args.model:
        os.environ["HUNYUAN_MODEL"] = args.model

    try:
        client = HunyuanImageClient()
    except ValueError as e:
        print(f"\n❌ {e}", file=sys.stderr)
        sys.exit(1)

    revise = not args.no_revise

    # ─── 批量模式 ─────────────────────────────────────
    if args.batch:
        batch_path = Path(args.batch)
        if not batch_path.exists():
            print(f"❌ 批量文件不存在: {batch_path}", file=sys.stderr)
            sys.exit(1)

        tasks = json.loads(batch_path.read_text(encoding="utf-8"))
        if not isinstance(tasks, list):
            print("❌ 批量文件格式错误，需要 JSON 数组", file=sys.stderr)
            sys.exit(1)

        w, h = validate_size(args.width, args.height)
        print(f"\n🎨 混元批量生图")
        print(f"   模型: {client.config.model}")
        print(f"   任务数: {len(tasks)}")
        print(f"   尺寸: {w}x{h}")
        print(f"   并发: {args.concurrency}")
        print(f"   输出: {args.output_dir}")
        print(f"   扩写: {'开启' if revise else '关闭'}")
        print(f"   thinking: {'开启' if args.thinking else '关闭'}")
        print()

        start = time.time()
        stats = client.batch_generate(
            tasks=tasks,
            output_dir=args.output_dir,
            width=args.width,
            height=args.height,
            concurrency=args.concurrency,
            revise=revise,
            thinking=args.thinking,
        )
        elapsed = time.time() - start

        print(f"\n{'═' * 45}")
        print(f"  批量生图完成: {stats['success']} 成功, {stats['failed']} 失败 (共 {stats['total']} 张)")
        print(f"  耗时: {elapsed:.1f}s")
        print(f"{'═' * 45}")
        return

    # ─── 单张模式 ─────────────────────────────────────
    if not args.prompt:
        print("❌ 请提供 --prompt 或 --batch 参数", file=sys.stderr)
        sys.exit(1)

    output = args.output or "output/image.png"
    w, h = validate_size(args.width, args.height)

    print(f"\n🎨 混元生图")
    print(f"   模型: {client.config.model}")
    print(f"   Prompt: {args.prompt[:100]}{'...' if len(args.prompt) > 100 else ''}")
    print(f"   尺寸: {w}x{h}")
    print(f"   输出: {output}")
    print(f"   扩写: {'开启' if revise else '关闭'}")
    print(f"   thinking: {'开启' if args.thinking else '关闭'}")

    start = time.time()
    try:
        result = client.generate_and_save(
            prompt=args.prompt,
            output=output,
            width=args.width,
            height=args.height,
            seed=args.seed,
            footnote=args.footnote,
            revise=revise,
            thinking=args.thinking,
        )
        elapsed = time.time() - start
        size_kb = Path(output).stat().st_size / 1024

        revised = result.get("data", [{}])[0].get("revised_prompt", "")
        print(f"   耗时: {elapsed:.1f}s")
        print(f"   大小: {size_kb:.0f}KB")
        if revised:
            print(f"   改写: {revised[:100]}...")
        print(f"\n✅ 生图完成: {output}")

    except Exception as e:
        print(f"\n❌ 生图失败: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

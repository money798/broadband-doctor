"""D0 连通性测试：确认 API key 能调通、模型能回中文。

用法：
    1. 复制 .env.example 为 .env
    2. 把 LLM_API_KEY 填成你自己的 key
    3. 运行：.\\venv\\Scripts\\python.exe hello_llm.py   （见 README 里的准确路径）

这个文件故意写得很啰嗦，是为了让你看懂"一次 LLM 调用"到底发生了什么：
读配置 -> 建客户端 -> 发 messages -> 拿 choices[0].message.content -> 记账。
"""

import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

# 只从项目根目录的 .env 读，避免读到系统里的其他变量
load_dotenv(Path(__file__).parent / ".env")


# Windows 控制台默认 GBK，强制 UTF-8 输出，避免中文/符号乱码
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001 - 老版本 Python 没有 reconfigure
    pass


def main() -> int:
    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "https://api.deepseek.com").strip()
    model = os.getenv("LLM_MODEL", "deepseek-chat").strip()

    if not api_key:
        print("❌ .env 里的 LLM_API_KEY 还是空的。")
        print(f"   当前读取的配置文件：{Path(__file__).parent / '.env'}")
        print("   做法：copy .env.example .env，然后把 key 粘进去（不要加引号、不要有空格）")
        return 1

    # 延迟导入，这样没装 openai 时也能先看到上面的友好提示
    from openai import OpenAI

    client = OpenAI(api_key=api_key, base_url=base_url, timeout=30.0)

    prompt = "用一句话解释：基站告警里的'驻波比异常'通常意味着什么？"
    print(f"→ base_url={base_url}  model={model}")
    print(f"→ 提问：{prompt}")

    t0 = time.time()
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=200,
        )
    except Exception as e:  # noqa: BLE001 - 演示用，需要把真实报错完整打出来
        print(f"\n❌ 调用失败：{type(e).__name__}: {e}")
        print("\n按这个顺序排查：")
        print("  1. key 是否复制完整（前后有没有空格/换行）")
        print("  2. 账户是否欠费 / key 是否被禁用")
        print("  3. base_url 和 key 的供应商是否匹配（DeepSeek: https://api.deepseek.com）")
        print("  4. 是否需要代理；公司网络可能拦截 api.deepseek.com")
        return 1

    print(f"\n✅ 成功，耗时 {time.time() - t0:.1f}s，模型返回名：{resp.model}")
    print("-" * 60)
    print(resp.choices[0].message.content)
    print("-" * 60)
    if resp.usage:
        print(
            f"tokens: 输入 {resp.usage.prompt_tokens} / 输出 {resp.usage.completion_tokens}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())

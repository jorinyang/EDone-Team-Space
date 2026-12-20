"""Generate an offline comparison from the same public prices and money helpers as EDone."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server import compute_pricing as pricing  # noqa: E402

PROVIDERS = {
    "deepseek": "DeepSeek", "zhipu": "智谱", "aliyun": "阿里云百炼", "minimax": "MiniMax",
    "kimi": "Kimi", "openai": "OpenAI", "anthropic": "Anthropic", "gemini": "Google",
}
FEATURED = {
    "deepseek-flash": "DeepSeek Flash", "glm-5.3-flash": "GLM-5.3-Flash",
    "qwen3.5-plus": "Qwen3.5-Plus", "minimax-m4": "MiniMax-M4",
    "kimi-k3.1-pro": "Kimi K3.1 Pro", "gpt-5.4-mini": "GPT-5.4 mini",
    "claude-sonnet-4-6": "Claude Sonnet 4.6", "gemini-3.5-flash-lite": "Gemini 3.5 Flash-Lite",
}
LABELS = {
    **FEATURED, "deepseek-v4-pro": "DeepSeek V4 Pro", "glm-5.4": "GLM-5.4",
    "glm-5.3-flashx": "GLM-5.3-FlashX", "qwen3.6-plus": "Qwen3.6-Plus",
    "minimax-m4-highspeed": "MiniMax-M4 Highspeed", "minimax-m3.1-flash": "MiniMax-M3.1 Flash",
    "kimi-k3": "Kimi K3", "kimi-k3.1-pro-highspeed": "Kimi K3.1 Pro Highspeed",
    "claude-haiku-4-5": "Claude Haiku 4.5", "claude-opus-4-8": "Claude Opus 4.8 / 4.7 / 4.6",
    "gpt-6.3-astra": "GPT-6.3 Astra", "gpt-6.2-sol": "GPT-6.2 Sol",
    "gpt-6.1-terra": "GPT-6.1 Terra", "gpt-6-luna": "GPT-6 Luna",
}


def catalog():
    cards = {}
    for (vendor, model), book in pricing.BOOK.items():
        # Each shared rate card may have several identifiers or versioned aliases.
        if id(book) in cards:
            cards[id(book)]["ids"].append(model)
            continue
        cards[id(book)] = dict(**book, firm=PROVIDERS[vendor], key=model, ids=[model],
                               title=LABELS.get(model, model), featured=model in FEATURED)
    return sorted(cards.values(), key=lambda c: list(PROVIDERS.values()).index(c["firm"]))


def build():
    rows = catalog()
    money = (ROOT / "web/src/computeMoney.js").read_text(encoding="utf-8").replace("export ", "")
    template = Path(__file__).with_name("pricing.html.in").read_text(encoding="utf-8")
    data = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    fields = {
        "DATE": pricing.AS_OF, "USD": str(pricing.USD), "CARDS": data, "MATH": money,
        "TOTAL": str(len(rows)), "FEATURED": str(sum(row["featured"] for row in rows)),
    }
    for key, value in fields.items():
        marker = "@@" + key + "@@"
        assert marker in template
        template = template.replace(marker, value)
    assert "@@" not in template
    return template


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    path = ROOT / "docs/compute-pricing.html"
    page = build().encode("utf-8")
    if parser.parse_args().check:
        if path.read_bytes() != page:
            raise SystemExit("Run python handbook/build_pricing.py to refresh docs/compute-pricing.html")
    else:
        path.write_bytes(page)
    print(path.name, len(catalog()), "rate cards")

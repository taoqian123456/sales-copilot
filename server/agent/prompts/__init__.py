"""Prompt 加载器：agent/prompts/*.md 单独成文件，调优不动代码（docs/01 D8）。"""
from pathlib import Path

_PROMPT_DIR = Path(__file__).resolve().parent

# 预编译缓存：懒加载
_CACHE: dict[str, str] = {}


def load_prompt(name: str) -> str:
    if name not in _CACHE:
        _CACHE[name] = (_PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8")
    return _CACHE[name]
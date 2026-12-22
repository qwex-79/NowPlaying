"""Temporary: results come back as annotations, the only CI output readable from the sandbox."""
import sys
sys.stdout.reconfigure(encoding="utf-8")


def notice(title: str, text: str, level: str = "notice") -> None:
    def escape(value: str) -> str:
        return value.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    text = text or "(пусто)"
    for part in range(0, len(text), 3400):
        name = escape(title).replace(":", "%3A").replace(",", "%2C")
        print(f"::{level} title={name} #{part // 3400}::{escape(text[part:part + 3400])}", flush=True)

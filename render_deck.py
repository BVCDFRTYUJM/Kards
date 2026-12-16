# -*- coding: utf-8 -*-
"""把卡组文本渲染成图片（命令行版）。

用法：
  python render_deck.py 卡组.txt [输出.png]
  或把卡组文本通过管道传入：echo ... | python render_deck.py
  也支持只贴 %% 开头的那行卡组编码（纯编码输入）。
"""
import os
import sys

import kards_lib as K

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
IMAGES_DIR = os.path.join(HERE, "images")
OUTPUT_DIR = os.path.join(HERE, "output")
CARDS_JSON = os.path.join(DATA_DIR, "cards.json")


def ensure_synced() -> None:
    if not os.path.exists(CARDS_JSON):
        print("首次运行，自动同步卡牌库…")
        K.sync_cards(CARDS_JSON)


def render(text: str, out_path: str) -> str:
    ensure_synced()
    _, name_index, card_by_id = K.load_cards(CARDS_JSON)
    deck = K.parse_deck(text)
    resolved, missing = K.resolve_deck_cards(deck, name_index, card_by_id)
    if not resolved:
        print("未能解析出任何卡牌。")
        if missing:
            print("未匹配的卡：")
            for m in missing:
                print(f"  - {m['name']}（{m['quantity']}x, {m['cost']}K, {m['nation']}）")
        sys.exit(1)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    K.render_deck_image(deck, resolved, IMAGES_DIR, out_path)
    print(f"已生成：{out_path}（{len(resolved)} 种卡）")
    if missing:
        print(f"⚠ {len(missing)} 张卡未匹配：")
        for m in missing:
            print(f"  - {m['name']}（{m['quantity']}x, {m['cost']}K, {m['nation']}）")
    return out_path


def main() -> None:
    args = sys.argv[1:]
    if args and os.path.exists(args[0]):
        with open(args[0], encoding="utf-8") as f:
            text = f.read()
        out = args[1] if len(args) > 1 else os.path.join(OUTPUT_DIR, "deck.png")
    else:
        text = sys.stdin.read()
        out = os.path.join(OUTPUT_DIR, "deck.png")
    if not text.strip():
        print("未提供卡组文本。用法：python render_deck.py 卡组.txt 或管道传入")
        sys.exit(1)
    render(text, out)


if __name__ == "__main__":
    main()

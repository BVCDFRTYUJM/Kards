# -*- coding: utf-8 -*-
"""爬取卡图：从官网下载卡面图（AVIF -> PNG）。

用法：
  python fetch_images.py            # 只下载「全量」卡图（默认全部）
  python fetch_images.py --deck 卡组.txt   # 按卡组下载所需的卡图
"""
import os
import sys

import kards_lib as K

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
IMAGES_DIR = os.path.join(HERE, "images")


def fetch_all() -> None:
    if not os.path.exists(os.path.join(DATA_DIR, "cards.json")):
        print("未找到 data/cards.json，请先运行 python sync.py")
        sys.exit(1)
    _, _, card_by_id = K.load_cards(os.path.join(DATA_DIR, "cards.json"))
    cards = list(card_by_id.values())
    ok = 0
    fail = 0
    for i, c in enumerate(cards, 1):
        png = K.fetch_card_image(c, IMAGES_DIR)
        if png:
            ok += 1
        else:
            fail += 1
        if i % 100 == 0 or i == len(cards):
            print(f"  进度 {i}/{len(cards)}：成功 {ok}，失败 {fail}")
    print(f"完成：成功 {ok}，失败 {fail}")


def fetch_for_deck(deck_text: str) -> None:
    _, name_index, card_by_id = K.load_cards(os.path.join(DATA_DIR, "cards.json"))
    deck = K.parse_deck(deck_text)
    resolved, missing = K.resolve_deck_cards(deck, name_index, card_by_id)
    for r in resolved:
        K.fetch_card_image(r["card"], IMAGES_DIR)
    if missing:
        print(f"  未解析到的卡 {len(missing)} 张：{', '.join(m['name'] for m in missing)}")


def main() -> None:
    args = sys.argv[1:]
    if "--deck" in args:
        idx = args.index("--deck")
        if idx + 1 >= len(args):
            print("请提供卡组文件路径：python fetch_images.py --deck 卡组.txt")
            sys.exit(1)
        with open(args[idx + 1], encoding="utf-8") as f:
            text = f.read()
        fetch_for_deck(text)
    else:
        fetch_all()


if __name__ == "__main__":
    main()

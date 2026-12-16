# -*- coding: utf-8 -*-
"""同步卡牌库：从 KARDS 官方接口拉取全量卡牌元数据 -> data/cards.json"""
import os
import sys

import kards_lib as K

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
CARDS_JSON = os.path.join(DATA_DIR, "cards.json")


def main() -> None:
    print("开始同步卡牌库（官方 GraphQL 接口）…")
    n = K.sync_cards(CARDS_JSON)
    print(f"完成：共 {n} 张卡已写入 {CARDS_JSON}")


if __name__ == "__main__":
    sys.exit(main())

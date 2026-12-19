# -*- coding: utf-8 -*-
"""KARDS 卡组图片生成器 —— 核心库。

功能：
1. sync_cards: 从官方 GraphQL 接口拉取全量卡牌元数据 -> data/cards.json
2. parse_deck: 解析 KARDS 卡组文本（游戏里「复制卡组」粘贴出的多行文本）
3. resolve_deck_cards: 把卡名查成卡牌 ID（数量/费用/阵营辅助消歧）
4. fetch_card_image: 下载卡图（AVIF -> PNG）
5. render_deck_image: 按费用从低到高合成网格图

依赖：仅 Pillow（已装）。HTTP 用标准库 urllib。
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import urllib.request

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------
API_URL = "https://herokuapi.kards.com/graphql"
SITE = "https://www.kards.com"
LANG = "zh"              # 简体中文（卡图目录 zh-Hans）
IMG_DIR = "zh-Hans"      # 卡图 URL 里的语言目录段
IMAGE_BASE = f"{SITE}/images/card/v55/{IMG_DIR}/"

HEADERS = {
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36",
    "Origin": SITE,
    "Referer": SITE + "/",
}

CARDS_QUERY = """\
query getCards($language: String, $first: Int, $offset: Int, $nationIds: [Int],
$kredits: [Int], $showSpawnables: Boolean, $showExiles: Boolean, $showReserved: Boolean) {
  cards(language: $language, first: $first, offset: $offset, nationIds: $nationIds,
        kredits: $kredits, showSpawnables: $showSpawnables,
        showExiles: $showExiles, showReserved: $showReserved) {
    pageInfo { count hasNextPage }
    edges {
      node {
        cardId
        importId
        imageUrl: image(language: $language)
        thumbUrl: image(type: thumb, language: $language)
        json
      }
    }
  }
}"""

# 阵营名 -> 中文（用于头图展示）
FACTION_CN = {
    "soviet": "苏联", "usa": "美国", "japan": "日本", "germany": "德国",
    "britain": "英国", "france": "法国", "italy": "意大利", "poland": "波兰",
    "finland": "芬兰", "anzac": "澳新军团", "neutral": "中立",
}

# 卡牌类型 -> 中文（仅备用）
TYPE_CN = {
    "infantry": "步兵", "tank": "坦克", "artillery": "炮兵", "air": "飞机",
    "order": "指令", "countermeasure": "反制", "unit": "单位",
}


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
def _http_json(url: str, payload: dict | None = None, timeout: int = 30) -> dict:
    data = None
    req = urllib.request.Request(url, headers=HEADERS)
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def gql(variables: dict) -> dict:
    payload = {"operationName": "getCards", "variables": variables, "query": CARDS_QUERY}
    return _http_json(API_URL, payload)


# ---------------------------------------------------------------------------
# 1. 同步卡牌库
# ---------------------------------------------------------------------------
def sync_cards(out_path: str, language: str = LANG, progress=print) -> int:
    """拉取全量卡牌元数据写入 out_path（JSON），返回卡牌总数。"""
    all_cards: list[dict] = []
    seen: set[str] = set()
    offset = 0
    page_size = 100
    while True:
        variables = {
            "language": language,
            "first": page_size,
            "offset": offset,
            "showSpawnables": True,
            "showExiles": True,
            "showReserved": True,
        }
        data = gql(variables)["data"]["cards"]
        edges = data.get("edges", [])
        for edge in edges:
            node = edge.get("node", {})
            card_id = node.get("cardId")
            if not card_id or card_id in seen:
                continue
            seen.add(card_id)
            j = node.get("json") or {}
            all_cards.append({
                "cardId": card_id,
                "importId": node.get("importId"),
                "image": j.get("image"),
                "faction": j.get("faction"),
                "cost": j.get("kredits", j.get("cost")),
                "type": j.get("type"),
                "rarity": j.get("rarity"),
                "attack": j.get("attack"),
                "defense": j.get("defense"),
                "attributes": j.get("attributes", []),
                "title": j.get("title", {}),
                "text": j.get("text", {}),
            })
        progress(f"  已拉取 {len(all_cards)} 张（offset={offset}）")
        if not data.get("pageInfo", {}).get("hasNextPage") or not edges:
            break
        offset += page_size

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"cards": all_cards}, f, ensure_ascii=False, indent=1)
    return len(all_cards)


# ---------------------------------------------------------------------------
# 2. 加载卡牌库 + 名字索引
# ---------------------------------------------------------------------------
def _normalize(s: str) -> str:
    if not s:
        return ""
    return re.sub(r"\s+", " ", s).strip().lower()


def load_cards(path: str) -> tuple[list[dict], dict[str, list[str]], dict[str, dict]]:
    """返回 (cards, name_index, card_by_id)。

    name_index: 归一化后的卡名（所有语言） -> [cardId, ...]
    card_by_id: cardId -> card dict
    """
    with open(path, "r", encoding="utf-8") as f:
        cards = json.load(f)["cards"]
    name_index: dict[str, list[str]] = {}
    card_by_id: dict[str, dict] = {}
    for c in cards:
        card_by_id[c["cardId"]] = c
        for lang, title in (c.get("title") or {}).items():
            norm = _normalize(title)
            if norm:
                name_index.setdefault(norm, []).append(c["cardId"])
    return cards, name_index, card_by_id


# ---------------------------------------------------------------------------
# 3. 解析卡组文本
# ---------------------------------------------------------------------------
CARD_LINE_RE = re.compile(r"^(\d+)x\s+\((\d+)K\)\s+(.+)$")
META_KEYS = {"major power": "major_power", "ally": "ally", "hq": "hq"}


def parse_deck(text: str) -> dict:
    """解析 KARDS 卡组文本，返回 deck dict。

    结构：
      {name, major_power, ally, hq, deck_code, cards:[{nation, name, quantity, cost}]}
    """
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n")]
    deck = {
        "name": None, "major_power": None, "ally": None, "hq": None,
        "deck_code": None, "cards": [],
    }
    current_nation = None
    for line in lines:
        if not line:
            continue
        if line.startswith("%%"):
            deck["deck_code"] = line.lstrip("%")
            continue
        # 元数据行：Major power: soviet / Ally: usa / HQ: xxx
        meta = False
        for label, key in META_KEYS.items():
            if line.lower().startswith(label + ":"):
                deck[key] = line.split(":", 1)[1].strip()
                meta = True
                break
        if meta:
            continue
        # 阵营小节头：soviet: / usa: ...
        if line.endswith(":") and " " not in line and "(" not in line:
            current_nation = line[:-1].lower()
            continue
        # 卡牌行：Nx (K) Name
        m = CARD_LINE_RE.match(line)
        if m and current_nation:
            deck["cards"].append({
                "nation": current_nation,
                "quantity": int(m.group(1)),
                "cost": int(m.group(2)),
                "name": m.group(3).strip(),
            })
            continue
        # 卡组名（第一行非结构内容）
        if deck["name"] is None:
            deck["name"] = line
    return deck


# ---------------------------------------------------------------------------
# 4b. %% 编码解码（纯编码输入）
# ---------------------------------------------------------------------------
def decode_deck_code(code: str) -> tuple[int | None, list[tuple[str, int]]]:
    """解码 KARDS 的 %% 卡组编码。

    格式：%%<盟国总张数>|<qty1 的 importId 拼接>;<qty2 的 importId 拼接>;
    <qty3>;<qty4>;  （第 n 段里的每张卡数量 = n，每张卡用 2 字符 importId 表示）
    返回 (ally_total, [(importId, quantity), ...])；ally_total 解析不了则为 None。
    """
    raw = code.lstrip("%")
    ally_total = None
    if "|" in raw:
        head, raw = raw.split("|", 1)
        try:
            ally_total = int(head)
        except ValueError:
            ally_total = None
    items: list[tuple[str, int]] = []
    for i, group in enumerate(raw.split(";")):
        qty = i + 1
        for j in range(0, len(group) - 1, 2):
            items.append((group[j:j + 2], qty))
    return ally_total, items


def _resolve_from_code(deck: dict, card_by_id: dict) -> tuple[list[dict], list[dict]]:
    """只有 %% 编码时：解码 -> 查卡 -> 反推主国/盟国。"""
    ally_total, items = decode_deck_code(deck["deck_code"])
    imp_map: dict[str, dict] = {}
    for c in card_by_id.values():
        if c.get("importId"):
            imp_map[c["importId"]] = c

    resolved, missing = [], []
    for imp, qty in items:
        card = imp_map.get(imp)
        if card is None:
            missing.append({"name": f"未知importId:{imp}", "quantity": qty, "cost": 0, "nation": ""})
            continue
        resolved.append({
            "card": card,
            "quantity": qty,
            "nation": (card.get("faction") or "").lower(),
            "cost": card.get("cost", 0),
            "name": (card.get("title") or {}).get("zh-Hans") or card.get("cardId"),
        })

    # 从解码出的卡反推主国/盟国
    totals: dict[str, int] = {}
    for r in resolved:
        f = (r["card"].get("faction") or "").lower()
        if f:
            totals[f] = totals.get(f, 0) + r["quantity"]
    if totals and not deck.get("major_power"):
        if ally_total and len(totals) > 1 and ally_total in totals.values():
            ally_f = next(f for f, t in totals.items() if t == ally_total)
            others = {f: t for f, t in totals.items() if f != ally_f}
            deck["major_power"] = max(others, key=others.get) if others else ally_f
            deck["ally"] = ally_f
        else:
            ranked = sorted(totals.items(), key=lambda kv: -kv[1])
            deck["major_power"] = ranked[0][0]
            if len(ranked) > 1:
                deck["ally"] = ranked[1][0]
    if not deck.get("name"):
        deck["name"] = "未命名卡组"
    return resolved, missing


# ---------------------------------------------------------------------------
# 4. 卡名 -> 卡牌 ID
# ---------------------------------------------------------------------------
def resolve_deck_cards(deck: dict, name_index: dict, card_by_id: dict) -> tuple[list[dict], list[dict]]:
    """把 deck['cards'] 里的卡名解析成卡牌 ID（只有 %% 编码时自动走解码）。"""
    if not deck.get("cards") and deck.get("deck_code"):
        return _resolve_from_code(deck, card_by_id)

    resolved, missing = [], []
    for entry in deck["cards"]:
        norm = _normalize(entry["name"])
        candidates = name_index.get(norm, [])
        # 有多个同名候选时，用费用+阵营消歧
        picked = _disambiguate(candidates, entry, card_by_id)
        if picked is None:
            # 模糊匹配：名字互为子串 + 费用/阵营
            picked = _fuzzy_match(norm, entry, card_by_id)
        if picked is None:
            missing.append(entry)
        else:
            resolved.append({
                "card": card_by_id[picked],
                "quantity": entry["quantity"],
                "nation": entry["nation"],
                "cost": entry["cost"],
                "name": entry["name"],
            })
    return resolved, missing


def _disambiguate(candidates: list[str], entry: dict, card_by_id: dict) -> str | None:
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    # 先按费用筛
    by_cost = [c for c in candidates if card_by_id[c].get("cost") == entry["cost"]]
    if by_cost:
        candidates = by_cost
    # 再按阵营筛
    faction = (entry.get("nation") or "").capitalize()
    by_faction = [c for c in candidates if (card_by_id[c].get("faction") or "").lower()
                  == (entry.get("nation") or "").lower()]
    if by_faction:
        candidates = by_faction
    return candidates[0]


def _fuzzy_match(norm: str, entry: dict, card_by_id: dict) -> str | None:
    """O(N) 兜底：卡名包含 / 被包含，配合费用与阵营。"""
    best = None
    for cid, c in card_by_id.items():
        for lang, title in (c.get("title") or {}).items():
            t = _normalize(title)
            if not t:
                continue
            if norm and (norm in t or t in norm):
                if c.get("cost") == entry["cost"] and (
                    (c.get("faction") or "").lower() == (entry.get("nation") or "").lower()
                ):
                    return cid
                if best is None:
                    best = cid
    return best


# ---------------------------------------------------------------------------
# 5. 下载卡图（AVIF -> PNG）
# ---------------------------------------------------------------------------
def fetch_card_image(card: dict, images_dir: str) -> str | None:
    """下载并转换卡图为 PNG，返回本地 PNG 路径；失败返回 None。"""
    image_name = card.get("image")
    card_id = card.get("cardId")
    if not image_name or not card_id:
        return None
    os.makedirs(images_dir, exist_ok=True)
    png_path = os.path.join(images_dir, card_id + ".png")
    if os.path.exists(png_path):
        return png_path
    url = IMAGE_BASE + image_name
    try:
        req = urllib.request.Request(url, headers={"User-Agent": HEADERS["User-Agent"],
                                                   "Referer": SITE + "/"})
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
        im = Image.open(io.BytesIO(raw))
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
        else:
            im = im.convert("RGB")
        im.save(png_path, "PNG")
        return png_path
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"  [图片下载失败] {card_id}: {e}\n")
        return None


# ---------------------------------------------------------------------------
# 6. 合成网格图
# ---------------------------------------------------------------------------
def _load_cjk_font(size: int) -> ImageFont.FreeTypeFont:
    """按优先级找一个支持中文的字体：项目自带 fonts/ -> 各系统字体 -> 兜底。"""
    candidates: list[str] = []
    # 1) 项目自带字体（最稳，Windows / Linux / 容器都能用）
    fonts_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
    if os.path.isdir(fonts_dir):
        for fn in sorted(os.listdir(fonts_dir)):
            if fn.lower().endswith((".otf", ".ttf", ".ttc")):
                candidates.append(os.path.join(fonts_dir, fn))
    # 2) 系统字体
    candidates += [
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/simsun.ttc",
        "C:/Windows/Fonts/Deng.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:  # noqa: BLE001
                continue
    return ImageFont.load_default()


def render_deck_image(
    deck: dict,
    resolved: list[dict],
    images_dir: str,
    out_path: str,
    cards_per_row: int | None = None,
    card_width: int = 240,
    background: tuple = (24, 25, 30),
) -> str:
    """把卡组渲染成一张图（默认自适应列数，尽量扁一点、宽 > 高）。

    头图 = 卡组名 + 大号主国/盟国 + 各费用含量柱状图；
    下方 = 卡面网格，**每张（含重复）各占一格**，按费用从低到高排列。
    "cards_per_row" 传整数可固定每行列数，传 None 则按目标宽高比自适应。
    """
    # 1) 展开重复卡：每张（含重复）各占一格
    expanded: list[dict] = []
    for r in resolved:
        for _ in range(max(1, int(r.get("quantity", 1)))):
            expanded.append(r)

    # 2) 按费用从低到高排序（费用 -> 类型 -> 卡名）
    def sort_key(r):
        c = r["card"]
        return (c.get("cost") if isinstance(c.get("cost"), int) else 99,
                c.get("type") or "", _normalize(r["name"]))

    ordered = sorted(expanded, key=sort_key)
    total = len(ordered)

    # 3) 费用含量：统计每个费用下的张数
    hist: dict[int, int] = {}
    for r in ordered:
        c = r["card"].get("cost")
        cost = c if isinstance(c, int) else 0
        hist[cost] = hist.get(cost, 0) + 1
    max_cost = max(hist.keys()) if hist else 7
    max_count = max(hist.values()) if hist else 1

    # 4) 加载卡面
    card_imgs: list[tuple[dict, Image.Image | None]] = []
    for r in ordered:
        png = fetch_card_image(r["card"], images_dir)
        card_imgs.append((r, Image.open(png) if png else None))

    # 5) 卡图比例
    first_img = next((im for _, im in card_imgs if im is not None), None)
    w0, h0 = first_img.size if first_img is not None else (500, 702)
    card_height = int(round(card_width * h0 / w0))

    # 6) 版面尺寸（头图 = 卡组名 + 大号阵营 + 柱状图）
    margin = 12
    pad = 20
    title_font = _load_cjk_font(26)
    faction_font = _load_cjk_font(46)
    small_font = _load_cjk_font(18)

    title_y = pad
    title_h = 34
    faction_y = title_y + title_h + 4          # 58
    faction_h = 58
    hist_gap = 12
    hist_top = faction_y + faction_h + hist_gap  # 128
    hist_bar_h = 120
    hist_label_h = 26
    baseline = hist_top + hist_bar_h            # 柱子底部线
    header_h = baseline + hist_label_h          # 头图总高
    grid_y = header_h + 14                      # 卡面起始 y

    n = len(card_imgs)

    def _grid_dims(cols: int):
        rows = (n + cols - 1) // cols if n else 1
        w = cols * card_width + (cols - 1) * margin + pad * 2
        h = grid_y + rows * card_height + (rows - 1) * margin + pad
        return rows, w, h

    if cards_per_row is None:
        # 自适应：让整张图偏扁（宽 > 高），在列数 1..n 里挑宽高比最接近 1.5 的
        if n:
            ncol, best_diff = 1, None
            for cols in range(1, n + 1):
                _, w, h = _grid_dims(cols)
                diff = abs(w / h - 1.5)
                if best_diff is None or diff < best_diff:
                    ncol, best_diff = cols, diff
        else:
            ncol = 5
    else:
        ncol = max(1, min(cards_per_row, n)) if n else cards_per_row

    nrow, img_w, img_h = _grid_dims(ncol)

    canvas = Image.new("RGB", (img_w, img_h), background)
    draw = ImageDraw.Draw(canvas)

    # 7) 头图：卡组名 + 大号主国/盟国
    title = deck.get("name") or "未命名卡组"
    draw.text((pad, title_y), title, fill=(240, 240, 240), font=title_font)

    faction_parts = []
    if deck.get("major_power"):
        faction_parts.append("主国：" + FACTION_CN.get(deck["major_power"].lower(), deck["major_power"]))
    if deck.get("ally"):
        faction_parts.append("盟国：" + FACTION_CN.get(deck["ally"].lower(), deck["ally"]))
    faction_line = "   ".join(faction_parts) or " "
    draw.text((pad, faction_y), faction_line, fill=(232, 235, 242), font=faction_font)

    # 总张数小字，跟在大号阵营右侧
    fb = draw.textbbox((0, 0), faction_line, font=faction_font)
    fw = fb[2] - fb[0]
    draw.text((pad + fw + 18, faction_y + faction_h - 24), f"共 {total} 张",
              fill=(150, 156, 168), font=small_font)

    # 8) 费用含量柱状图
    chart_w = img_w - pad * 2
    zone = chart_w / (max_cost + 1)
    bar_w = zone * 0.55
    draw.line([(pad, baseline), (pad + chart_w, baseline)], fill=(90, 95, 105), width=2)
    for cost in range(0, max_cost + 1):
        cnt = hist.get(cost, 0)
        cx = pad + zone * cost + zone / 2
        if cnt:
            bh = int(round((cnt / max_count) * hist_bar_h))
            bx0 = cx - bar_w / 2
            by0 = baseline - bh
            draw.rectangle([bx0, by0, bx0 + bar_w, baseline], fill=(198, 57, 58))
            draw.text((cx, by0 - 5), str(cnt), fill=(235, 238, 244),
                      font=small_font, anchor="ms")
        draw.text((cx, baseline + 6), f"{cost}K", fill=(150, 156, 168),
                  font=small_font, anchor="mt")

    # 9) 摆放卡面（每张一格里，无角标）
    x0, y0 = pad, grid_y
    for i, (r, im) in enumerate(card_imgs):
        col, row = i % ncol, i // ncol
        x = x0 + col * (card_width + margin)
        y = y0 + row * (card_height + margin)
        if im is not None:
            im2 = im.resize((card_width, card_height), Image.LANCZOS)
            if im2.mode == "RGBA":
                canvas.paste(im2, (x, y), im2)
            else:
                canvas.paste(im2, (x, y))
        else:
            draw.rectangle([x, y, x + card_width, y + card_height], fill=(40, 42, 48))
            draw.text((x + 10, y + 10), r["name"], fill=(200, 200, 200), font=small_font)

    canvas.save(out_path, "PNG")
    return out_path

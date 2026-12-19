# KARDS 卡组图片生成器

把游戏《KARDS》里「复制卡组」得到的那段多行文本，**或者只贴 `%%` 开头的那行卡组编码**，生成成一张卡牌网格图。

## 功能

1. **同步卡牌库**：从官方 GraphQL 接口拉取全量卡牌元数据（约 1745 张，含生成卡/放逐卡）
2. **爬取卡图**：从官网下载卡面图（AVIF 自动转 PNG，简中 `zh-Hans`）
3. **生成卡组图**：解析卡组 → 按费用从低到高铺成网格 → 输出 PNG
   - 同卡多张逐张列出（每张各占一格）
   - 顶部：卡组名 + 大字主国/盟国 + 费用含量柱状图
4. **两种输入都支持**：整段多行文本（含卡名），或纯 `%%` 编码（自动解码 + 反推主国/盟国）

## 依赖

- Python 3.10+（本机用 DSH 自带 Python，见下方说明）
- Pillow（已装，且带 AVIF 支持）

## 快速开始（网页版）

双击 `启动网页版.bat`，浏览器打开 `http://127.0.0.1:8765`：
1. 粘贴卡组文本（或只贴 `%%` 编码）
2. 点「生成图片」
3. 首次会自动同步卡牌库 + 按需下载卡图

## 命令行版

```bat
python sync.py                 :: 同步卡牌库（生成 data/cards.json）
python fetch_images.py         :: 爬取全部卡图（可选；不爬也能按需下载）
python render_deck.py 我的卡组.txt
```

> 本机 `python` 命令指向的系统 Python 3.10 的 `_ssl` 模块损坏，无法 HTTPS。
> 请用 DSH 自带的 Python 运行，路径：
> `C:\Users\Xichc\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe`
> （`启动网页版.bat` 已内置该路径，直接双击即可。）

## 卡组文本格式

```
我的卡组
Major power: soviet
Ally: usa
HQ: 斯大林格勒

soviet:
1x (1K) 步兵第 554 团
2x (3K) T-34

usa:
1x (4K) M4 SHERMAN

%%12|2Q2Z...;0l3h...;lK;
```

## `%%` 编码格式（已逆向）

```
%%<盟国总张数>|<数量1的卡>;<数量2的卡>;<数量3的卡>;<数量4的卡>;
```

- 每张卡用 2 字符的 `importId` 表示（唯一）。
- 第 n 段（`;` 分隔）里的卡，数量都是 n。
- 头部数字 = 盟国总张数，用来反推哪边是盟国。

例如 `%%12|2Q2Z...;0l3h...;lK;`：盟国 12 张，第 1 段是 1 张的卡、第 2 段是 2 张的卡、第 3 段是 3 张的卡。

## 公网部署

见 `DEPLOY.md`（Render 免费托管 / Docker / Fly.io 三种方式）。

## 并发限制

`app.py` 默认同时只处理 1 个生成/同步请求；超过上限的请求会排队最多 30 秒，
超时返回 429（提示「当前生成的人较多，请稍等几秒再试」）。可用环境变量调整：

- `MAX_CONCURRENT`：可同时处理的最大请求数，默认 1
- `QUEUE_TIMEOUT`：排队最多等待多少秒，默认 30

## 目录结构

```
kards-deck-image/
├── kards_lib.py      核心库（同步/解析/匹配/编解码/下载/渲染）
├── sync.py           同步卡牌库
├── fetch_images.py   爬取卡图
├── render_deck.py    命令行渲染
├── app.py            本地网页版
├── 启动网页版.bat     网页版启动器
├── fonts/            自带中文字体（避免 Linux 服务器上乱码）
├── requirements.txt  部署依赖
├── render.yaml       Render 部署配置
├── Dockerfile        容器配置
├── DEPLOY.md         部署说明
├── data/cards.json   卡牌元数据缓存（sync 生成）
├── images/           下载的卡图 PNG
└── output/           生成的卡组图
```

## 已知限制

- 卡名匹配基于官方卡名（支持全语言），极少数字符/标点差异会进模糊匹配兜底。
- `%%` 编码里 `importId` 是唯一的；若卡池大改导致 importId 变动，需在页面点一次
  「同步卡牌库」刷新 `data/cards.json`。

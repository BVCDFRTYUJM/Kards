# 部署成公网在线版（Render 免费托管 · 一步步照做）

目标是得到一个公网地址（形如 `https://kards-deck-image.onrender.com`），
手机/任何设备都能打开，不依赖你的电脑开机。

> 全程不需要你自己敲代码。按顺序点就行，大约 10 分钟。

---

## 准备

- 一个 **GitHub** 账号（免费注册：https://github.com）
- 一个 **Render** 账号（免费，直接选「Sign in with GitHub」最省事）
- 你已经拿到了本项目文件夹（含 `app.py` / `kards_lib.py` / `render.yaml` / `requirements.txt` 等）

> 不用上传 `data/`、`images/`、`output/` 这几个目录：它们是本地缓存/生成物，
> 服务器上首次使用时会自动重新生成（`data/`、`images/`、`output/` 已写进 `.gitignore`）。

---

## 第 1 步：把项目放到 GitHub

### 方式 A：用 Git 命令（推荐，若电脑装了 Git）

在项目文件夹里（`C:\Users\Xichc\.dsh\profiles\desktop\kards-deck-image`）打开终端，执行：

```bash
git init
git config user.name "你的名字"      # 首次用 git 才需要，配过可跳过
git config user.email "你的邮箱"     # 同上
git add .
git commit -m "init: kards deck image"
git branch -M main
```

然后：
1. 打开 https://github.com → 右上角 `+` → **New repository**
2. 仓库名填 `kards-deck-image`，选 Public 或 Private 都行，点 **Create repository**
3. 回到终端，把下面两行里的 `<你的用户名>` 换成你的 GitHub 用户名后执行：

```bash
git remote add origin https://github.com/<你的用户名>/kards-deck-image.git
git push -u origin main
```

推送时可能让你登录 GitHub（浏览器会弹窗授权，或输入用户名+密码/Token）。

### 方式 B：不用 Git，网页上传

1. 打开 https://github.com → 右上角 `+` → **New repository** → 仓库名 `kards-deck-image` → **Create repository**
2. 在新仓库页面点 **uploading an existing file**
3. 把项目里这些文件拖进去上传（**不要**传 `data/`、`images/`、`output/`、`__pycache__/`）：
   `app.py`、`kards_lib.py`、`sync.py`、`fetch_images.py`、`render_deck.py`、
   `requirements.txt`、`render.yaml`、`Dockerfile`、`DEPLOY.md`、`README.md`、`.gitignore`
4. 底部点 **Commit changes**

> 上传时如果 GitHub 网页不让一次传太多，可以分两次：代码文件一批。

---

## 第 2 步：在 Render 上一键部署

1. 打开 https://render.com → 用 GitHub 登录
2. 右上角 **New +** → **Blueprint**
3. 选你刚才的 `kards-deck-image` 仓库 → Render 会自动读到仓库里的 `render.yaml`
4. 它会让你填环境变量 **ACCESS_PASSWORD**：**填一个你自己定的访问口令**（别人要进你的网站得输这个）
5. 点 **Apply / Deploy**，等 1~2 分钟构建完成

完成后，Render 会给你一个公网地址，形如：

```
https://kards-deck-image.onrender.com
```

打开它 → 输入你刚设的访问口令 → 进入页面 → 粘贴卡组文本/`%%` 编码 → 生成图片。

> 如果 Render 没自动走 Blueprint，也可以手动：**New + → Web Service → 选仓库**，
> Build Command 填 `pip install -r requirements.txt`，Start Command 填 `python app.py`，
> 在 Environment 里加环境变量 `ACCESS_PASSWORD` = 你的口令，Package Manager 选 pip。

---

## 第 3 步：验证

- 打开公网地址，应看到「请输入访问口令」的登录框
- 输对口令 → 出现「KARDS 卡组图片生成器」页面
- 粘贴一段卡组（整段文本或 `%%` 编码）→ 点「生成图片」→ 出图
- 用手机也打开这个地址试一次（不需要你电脑开着）

---

## 几个要知道的点

- **免费套餐会休眠**：闲置 15 分钟后再打开，需要等几十秒冷启动。
- **首次生成会慢一点**：服务器第一次要同步卡牌库（`data/cards.json`）+ 下载所需卡图。
  之后有缓存就快了。容器磁盘是临时的，冷启动后会重新同步一次，属正常。
- **口令不要泄露**：知道口令的人都能用你的网站。想改口令，去 Render 面板
  Environment 改 `ACCESS_PASSWORD`，保存后会自动重新部署。
- **卡牌库更新**：游戏出新卡后，在页面点一次「同步卡牌库」即可拉到最新卡池。
- **版权**：KARDS 卡图归 1939 Games，请控制在小范围、非商用；公开大规模分发有版权风险。
- **换机器/换平台**：项目里还带了 `Dockerfile`，可就跑在任意支持 Docker 的服务器上
  （`docker build -t kards .` 然后 `docker run -d -p 8080:8080 kards`）。

---

## 口令是怎么工作的（给排查用）

- 环境变量 `ACCESS_PASSWORD` 设了口令 → 启用登录；不设 → 完全不拦截（本地用）。
- 登录成功后浏览器存一个 Cookie，之后 `/render`、`/sync` 都要带这个 Cookie。
- 想退出登录：访问 `你的域名/logout`。

# 部署清单（照着做，约 40 分钟）

> 目标：今天拿到一个公网链接，手机能打开，然后发给 3 个人。
> 卡住就把报错原文发我，不要自己硬试超过 10 分钟。

---

## 第 1 步：在 GitHub 建空仓库（5 分钟）

1. 打开 https://github.com ，右上角 `+` → **New repository**
2. 填写：
   - Repository name：`broadband-doctor`
   - 选 **Public**
   - **不要**勾 "Add a README file"、".gitignore"、license（要一个空仓库）
3. 点 **Create repository**
4. 复制页面上的仓库地址，形如：
   `https://github.com/你的用户名/broadband-doctor.git`

---

## 第 2 步：把代码推上去（10 分钟）

### 方案 A：用 VS Code（推荐，不用配 token）

1. VS Code 打开文件夹 `E:\agentXIANGMU`
2. 左侧点源代码管理图标（`Ctrl+Shift+G`）
3. 点 **Publish to GitHub**（如果没有，点 `...` → Remote → Add Remote，粘贴第 1 步的地址）
4. 弹出登录 → **Allow** → 浏览器里授权 GitHub
5. 选择 **public** repository，名字填 `broadband-doctor`
6. 完成后点 **Sync Changes / Push**

### 方案 B：命令行 + Token（A 卡住再用）

1. GitHub → 头像 → Settings → Developer settings → Personal access tokens → **Tokens (classic)** → Generate new token
2. 勾选 `repo`，生成后复制 token（只显示一次）
3. 在项目目录执行：

```powershell
git remote add origin https://github.com/你的用户名/broadband-doctor.git
git push -u origin main
```

4. 提示输入用户名和密码时：用户名填 GitHub 用户名，**密码粘贴 token**（不是登录密码）

### 验证

浏览器打开 `https://github.com/你的用户名/broadband-doctor`，能看到 `README.md`、`app/`、`src/` 就成功了。

> 确认 `.env` 没有出现在仓库里。如果出现了，立刻删仓库重建（key 已泄露）。

---

## 第 3 步：Streamlit Cloud 部署（15 分钟）

1. 打开 https://share.streamlit.io
2. 点 **Continue with GitHub** → 授权
3. 点 **Create app** → **Deploy a public app from GitHub**
4. 填写：
   - Repository：`你的用户名/broadband-doctor`
   - Branch：`main`
   - Main file path：`app/streamlit_app.py`
5. 点 **Advanced settings** → **Secrets**，粘贴（把 key 换成你自己的）：

```toml
LLM_API_KEY = "sk-你的key"
LLM_BASE_URL = "https://api.deepseek.com"
LLM_MODEL = "deepseek-chat"
```

6. 点 **Deploy**，等 2–3 分钟

### 部署后验证

- 页面能打开，出现"宽带医生"标题；
- 点左侧示例"光猫光信号灯变红了"，能出诊断报告；
- 点"报障话术"能复制。

---

## 第 4 步：手机验证 + 发给 3 个人（10 分钟）

### 手机验证

用 4G/5G 流量（不要连家里 WiFi）打开链接，完整跑一次。
重点看：按钮能不能点、报告会不会太长、话术能不能复制。

### 发给 3 个人（先 3 个，不要一次 10 个）

> "我在做一个查家里网为什么卡的小工具，你最近有没有遇到 WiFi 慢/掉线/某个房间没信号？帮我用它查一次，大概 3 分钟，最后有个评分。不用客气，难用就直接说。"

### 记录（复制这张表到 Excel 或直接填这里）

| 用户 | 运营商 | 真实问题 | 是否完成 | 评分(1-5) | 原话反馈 | 暴露的问题 |
|---|---|---|---|---|---|---|
| U01 |  |  |  |  |  |  |
| U02 |  |  |  |  |  |  |
| U03 |  |  |  |  |  |  |

---

## 常见错误对照

| 报错 | 原因 | 处理 |
|---|---|---|
| `ModuleNotFoundError: No module named 'netroot'` | 主文件路径填错 | 确认填的是 `app/streamlit_app.py` |
| `ModuleNotFoundError: rank_bm25` | `requirements.txt` 没被识别 | 确认仓库根目录有 `requirements.txt` |
| `KeyError: 'LLM_API_KEY'` 或启动即崩 | Secrets 没填/格式错 | 重新进 App Settings → Secrets，注意是 TOML 格式、key 要带引号 |
| `AuthenticationError 401` | key 错/欠费 | 在本地 `python run.py` 再验证一次 |
| 页面一直 "Your app is in the oven" | 首次构建慢 | 等 5 分钟；仍失败看 Logs |
| 手机打开很慢 | Streamlit 免费实例冷启动 | 面试前 30 分钟先打开一次"唤醒" |
| 推代码 403 | 用了登录密码 | 改用 token（方案 B） |

---

## 部署完之后（今天不做也行）

- 把公网链接填进 `README.md` 第 5 行；
- 在 GitHub 上换一个只充 10–20 元的 key（现在这个已经在对话里出现过）；
- 明天补到 10 个用户，反馈写进 `docs/user_feedback.md`。

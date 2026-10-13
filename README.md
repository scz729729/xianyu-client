# 闲鱼客户端（xianyu-client）

基于 [goofish-cli](https://github.com/scz729729/goofish-cli)（fork 自 [fancyboi999/goofish-cli](https://github.com/fancyboi999/goofish-cli)）的跨平台桌面客户端骨架。

技术栈：**React 18 + TypeScript + Vite + Ant Design 5** 前端 · **FastAPI + Uvicorn** 后端 · **Tauri 2** 桌面壳 · **PyInstaller** 打包 Python sidecar · **SQLite** 本地操作日志。

> 风险提示：闲鱼账号存在平台风控风险。所有写操作（发布 / 下架 / 上传）需人工确认；本客户端不会自动批量操作。请勿提交真实 Cookie 到仓库。

## 架构

```
Tauri 窗口
  ├─ React 前端  ──HTTP──►  FastAPI (localhost:8000)
  │                         ├─ 封装 goofish-cli 真实命令 API
  │                         ├─ SQLite 操作日志 (~/.xianyu-client/)
  │                         └─ 复用 goofish-cli Cookie (~/.goofish-cli/)
  └─ Rust：启动/停止 FastAPI sidecar（开发模式可接外部 uvicorn）
```

## Cookie 与数据目录

| 用途 | 路径 |
|------|------|
| Cookie / 限流 / 熔断（goofish-cli） | `~/.goofish-cli/`（`cookies.json`、`limiter.json`、`circuit.json`） |
| 客户端操作日志 | `~/.xianyu-client/logs.db` |

**不另造 Cookie 方案**，与 CLI 完全共用，避免双写冲突。

## 开发启动

### 0. 依赖

- Node 20+ / pnpm
- Python 3.11+（推荐 uv 或 venv）
- Rust（仅打包 / `tauri dev` 需要）

### 1. 安装后端

```bash
cd /path/to/xianyu-client
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
# 开发期也可 editable 安装本地 fork：
# pip install -e /path/to/goofish-cli
```

验证导入（M1）：

```bash
PYTHONPATH=. python backend/scripts/verify_import.py
```

### 2. 启动后端（M2）

```bash
source .venv/bin/activate
PYTHONPATH=. uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

冒烟：

```bash
curl -s http://127.0.0.1:8000/api/health | jq
curl -s http://127.0.0.1:8000/api/auth/status | jq
curl -s http://127.0.0.1:8000/api/guard/status | jq
```

无 Cookie 时 `auth/status` 应返回 `logged_in: false`，而不是 500。

### 3. 启动前端（M3）

```bash
pnpm install
pnpm --dir frontend install
pnpm --dir frontend dev
```

浏览器打开 http://localhost:5173 ，Vite 已将 `/api` 代理到 `8000`。

### 4. Tauri（M4，可选）

开发时建议外挂后端，避免 sidecar 未打包：

```bash
export XIANYU_EXTERNAL_BACKEND=1
# 另开终端跑 uvicorn
pnpm install   # 安装 @tauri-apps/cli
pnpm tauri:dev
```

打包 sidecar：

```bash
./scripts/build-sidecar.sh
# 产物命名约定（放入 src-tauri/binaries/）：
#   fastapi-server-x86_64-apple-darwin
#   fastapi-server-aarch64-apple-darwin
#   fastapi-server-x86_64-pc-windows-msvc.exe
#   fastapi-server-x86_64-unknown-linux-gnu
# tauri.conf.json externalBin: ["binaries/fastapi-server"]
```

## 目标平台

仅维护 **Windows** 与 **macOS**。Linux 不维护、不提供官方安装包。

## GitHub Actions 打包（macOS）

仓库已配置 `.github/workflows/build-macos.yml`（`workflow_dispatch` + tag `v*`）。

手动触发一次 macOS 构建：

1. 打开 [Actions → Build macOS](https://github.com/scz729729/xianyu-client/actions/workflows/build-macos.yml)
2. 点击 **Run workflow** → 选择 `main` → Run
3. 或用 CLI：`gh workflow run build-macos.yml --repo scz729729/xianyu-client`
4. 构建完成后在该 run 的 **Artifacts** 下载 `xianyu-client-macos`（内含 `.dmg` / `.app`）

说明：

- 未做 Apple 签名/公证时，本机首次打开可能被 Gatekeeper 拦截。可先清隔离标记再打开：
  ```bash
  xattr -cr "/Applications/Xianyu Client.app"
  ```
  或在「系统设置 → 隐私与安全性」里点「仍要打开」。
- **扫码登录**依赖本机已安装 **Google Chrome**（goofish-cli 使用 `channel="chrome"`）。安装包内置 Playwright Python 包与驱动，**不**附带完整 Chromium。也可用 Cookie / 浏览器导入登录。
- 首次 CI 编译会较慢；sidecar 因纳入 Playwright 驱动，体积会比旧版更大。

本地打包仍可用：

```bash
./scripts/build-sidecar.sh
pnpm install && pnpm --dir frontend install
pnpm tauri:build
```

## API 一览

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/health` | 健康检查 + goofish-cli 可用性 |
| GET | `/api/auth/status` | 登录态（启动时也会探测） |
| POST | `/api/auth/login` | Cookie 字符串 / JSON / 路径 / 浏览器导入 |
| POST | `/api/auth/login/upload` | 上传 cookies.json |
| POST | `/api/auth/login/qr` | 扫码登录（阻塞；需本机 Google Chrome + 内置 Playwright） |
| POST | `/api/auth/reset-guard` | 重置本机熔断 |
| GET | `/api/items` | 商品列表 |
| GET | `/api/items/{id}` | 商品详情 |
| POST | `/api/items/publish` | 发布（写前检查 guard） |
| DELETE | `/api/items/{id}` | 下架 |
| POST | `/api/media/upload` | 图片上传 |
| GET | `/api/guard/status` | 限流 / 熔断状态 |
| GET | `/api/logs` | 操作日志（分页） |

统一错误 JSON：`{ ok, error, error_type, hint?, retry_after?, detail? }`。

## 前端页面

- **登录**：状态展示、粘贴 Cookie、上传文件、浏览器导入、扫码入口
- **商品**：表格 + 下架确认
- **发布**：标题/描述/价格/图片 + 发布确认 + 限流剩余
- **日志**：操作历史 + guard 状态 + 重置熔断

## 相对原方案的完善

详见 [docs/IMPLEMENTATION.md](docs/IMPLEMENTATION.md)。

## License

本仓库代码以 Apache-2.0 许可；上游 `goofish-cli` 亦为 Apache-2.0，请遵守其 NOTICE。

## 搜索（v0.3.0，只读）
- 「搜索」页：关键词、价格区间、排除词、页数（≤3）、排序（综合/价格↑↓，价格/排除/排序为客户端过滤）。
- 后端 `POST /api/search` 启动异步任务，`GET /api/search/{task_id}` 轮询；同一时间只允许一个浏览器任务（与扫码登录互斥），两次搜索至少间隔 10s，单次硬超时 150s，熔断时拒绝。
- 默认弹出 Chrome 窗口（goofish-cli 默认 headful，无头模式更易触发风控），可在页面打开「后台运行」。

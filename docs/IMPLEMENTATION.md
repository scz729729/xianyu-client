# 相对原实施方案的完善记录

原方案见用户提供的「闲鱼客户端二次开发实施方案 v1.0」。本仓库在落地时做了如下修正与增强。

## 1. 对照真实 goofish-cli API（禁止占位函数名）

| 原方案占位 | 实际实现 |
|------------|----------|
| `from goofish_cli.core.guard import get_guard_status` | **不存在**。改为读取 `~/.goofish-cli/circuit.json` + `limiter.json`（`local_state.read_json`），并暴露 `write_remaining` / `circuit_open` |
| `publish(title, desc, images, price)` | 使用 `goofish_cli.commands.item.publish.publish`，支持 `images` 路径与 `images_json` 收据 |
| `delete(item_id)` | `goofish_cli.commands.item.delete.delete` |
| `Session.load()` | 保持，Cookie 路径走 `resolve_cookie_path` / `DEFAULT_COOKIE_PATH` |

登录封装真实入口：

- `commands.auth.login.login`：`--raw` / 文件 / 浏览器 / `--qr`
- `commands.auth.status.status`
- `commands.auth.reset_guard.reset_guard` → `core.guard.reset`

## 2. Cookie 路径策略修正

原方案写「Cookie 存 `~/.xianyu-client/`」。为避免与 CLI 双写冲突，**Cookie / 限流 / 熔断仍全部使用 `~/.goofish-cli/`**；`~/.xianyu-client/` 仅存 SQLite 操作日志。

## 3. API 增强

- 增加 `GET /api/health`
- 增加 `POST /api/auth/login/upload`、`POST /api/auth/login/qr`、`POST /api/auth/reset-guard`
- 增加 `GET /api/items/{id}`
- 写操作前先查 guard，熔断/预算耗尽时直接返回清晰错误，避免无意义打平台
- 统一异常 → JSON（`AuthRequiredError`→401，`RateLimitedError`→429，`RiskControlError`→403 等）
- 日志支持分页 `page` / `page_size` / `action` 过滤
- 启动时探测登录态（不因未登录崩溃）

## 4. 前端

- Zustand 全局 auth + guard
- Vite proxy `/api` → `8000`
- 发布页展示限流剩余；下架/发布均有 Popconfirm
- 主色 `#ff6200`

## 5. Tauri

- `XIANYU_EXTERNAL_BACKEND=1` 开发模式不强制 spawn sidecar
- `scripts/build-sidecar.sh` / `build_sidecar.py` 写明各平台 `externalBin` 命名
- `binaries/.gitkeep` 占位；未提交真实二进制

## 6. 明确未做 / 已知缺口

- 未对真实闲鱼账号做写操作联调（无 Cookie 路径验证）
- QR 登录为同步阻塞 HTTP，尚未做成任务队列 + 轮询（API 已可用，文档已说明）
- PyInstaller / Tauri 完整双平台产物需在目标机执行构建脚本
- Playwright 浏览器体积需用户本机安装，不打进 sidecar 默认包
- 前端图片发布走「先 upload 再 publish」；本地路径直传需后端与 Tauri 文件对话框进一步集成

## 7. 里程碑对照

| 里程碑 | 状态 |
|--------|------|
| M1 verify_import | `backend/scripts/verify_import.py` |
| M2 FastAPI | `backend/app/main.py`，health/auth/status |
| M3 前端四页 | Login / ItemList / Publish / Logs |
| M4 Tauri 骨架 + sidecar 脚本 + README | 已就绪 |

## 8. 打包与平台

- 目标平台：**Windows + macOS only**（Linux 不维护）
- macOS CI：`.github/workflows/build-macos.yml`（Artifacts: `xianyu-client-macos`）
- Sidecar 入口：`backend/sidecar_entry.py`（uvicorn 直接传 app 对象，避免 onefile 字符串导入失败）
- Playwright 浏览器不打进 sidecar（`pyinstaller.spec` excludes）

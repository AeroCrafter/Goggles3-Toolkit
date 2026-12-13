# 备用方案：Cloudflare R2 + Worker 直链（当前使用 GitHub Releases）

> **当前状态（2026-12-13）**：下载文件托管在 GitHub Releases
> `AeroCrafter/analog-rx`，站点按钮直接链到 `releases/latest/download/<文件名>`。
> 这份文档保留给「以后想改回自己域名直链」时使用（需要先启用 R2）。
>
> R2 未启用时调用会报 `Please enable R2 through the Cloudflare Dashboard`。

# 下载托管：Cloudflare R2 + Worker 直链

站点按钮指向 `https://aerocrafter.me/downloads/<文件名>`，由 `Front Page/worker/index.mjs`
的 `/downloads/*` 路由从 R2 bucket `analogrx-downloads` 读取并以附件形式返回。
这样两个文件都在自己域名下直接下载，不跳商店页面。

## 为什么用 R2 而不是站点 assets

Cloudflare Workers 静态资源（`assets.directory`）**单文件上限 25 MiB**：

| 文件 | 大小 | 能否放 assets |
|---|---|---|
| `AnalogRX-macOS.dmg` | ~15 MB | 可以 |
| `AnalogRX-Windows.exe`（商店助手原包） | ~45 MB | **不行** |

为了两个下载都走同一路径、同一套缓存/统计，统一放 R2（免费额度 10 GB 存储，出站流量免费）。

## 一次性启用（需要你在 Cloudflare Dashboard 操作）

1. 打开 <https://dash.cloudflare.com/?to=/:account/r2/overview>
2. 选你的账户 → **Storage & databases → R2 → Overview**
3. 点 **Enable R2 / Get started**，按 checkout 流程添加 R2 订阅
   （免费额度内不产生费用；通常需要账户绑定付款方式，属于 Cloudflare 的订阅流程）
4. 完成后回复"R2 开好了"，接下来由 Agent 执行：

```sh
# 创建 bucket
npx wrangler@latest r2 bucket create analogrx-downloads

# 上传两个文件（从本仓库 dist/downloads/）
bash "Front Page/scripts/upload-downloads.sh" "$HOME/AI-Agent-Workspace/Goggles3-Toolkit/dist/downloads"

# 部署 Worker（新增 /downloads/* 路由 + R2 绑定）
cd "Derek Personal Blog" && AEROCRAFTER_DEPLOY_SCOPE=main ./deploy.sh "Serve Analog RX downloads from R2"

# 线上校验：字节数 + sha256 必须与 dist/downloads/SHA256SUMS 一致
curl -sI https://aerocrafter.me/downloads/AnalogRX-Windows.exe
curl -s https://aerocrafter.me/downloads/AnalogRX-Windows.exe | shasum -a 256
```

## 维护

- 换版本：重新 `scripts/package-dmg.sh` + `scripts/prepare-downloads.sh`，再跑一次
  upload 脚本（`r2 object put` 会覆盖同名 key），更新页面哈希后部署。
- bucket 里的对象名就是 URL 里的文件名：`AnalogRX-macOS.dmg`、`AnalogRX-Windows.exe`。
- 只保留这两个 key；旧版本直接覆盖，不做历史归档（需要归档时另建 `archive/` 前缀）。

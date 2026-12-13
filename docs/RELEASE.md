# 发布 macOS / Windows 下载（Analog RX）

每次更新下载版时按这个顺序做。目标：**同一份源码 → 同一条构建命令 → 统一文件名 →
站点按钮直接下载文件，哈希与线上一致**。

下载文件统一命名：

| 平台 | 文件名 | 来源 |
|---|---|---|
| macOS | `AnalogRX-macOS.dmg` | 本仓库构建（裁剪版安装器） |
| Windows | `AnalogRX-Windows.exe` | 商店助手原包 `FIVAHelper.exe` 改名（不要改动内容） |

两个文件都放 **Cloudflare R2**（bucket `analogrx-downloads`），由站点 Worker 的
`/downloads/*` 路由直出——因为 Windows exe 约 45 MB，超过 Workers 静态资源单文件 25 MiB 上限。
一次性启用与原理见 [DOWNLOADS-R2.md](DOWNLOADS-R2.md)。

## 0. 版本号

改 `Packaging/AnalogRX-Installer-Info.plist`：

- `CFBundleShortVersionString`（例：`1.0.0` → `1.1.0`）
- `CFBundleVersion`（递增整数）

同步更新 `Front Page/projects/analogrx.html` 里的版本号、体积、两个 SHA-256。

## 1. 构建

```sh
# 1) 校验插件载荷（必须 20 个文件全部 OK）
(cd ThirdParty/AnalogRX-Plugin && shasum -a 256 --check manifest.sha256)

# 2) 单元测试（载荷防篡改、dry-run 计划、状态文案）
swift test

# 3) 完整工具箱（可选；含投屏/录制/自研 SDR）
bash scripts/build-app.sh

# 4) 独立安装器 App（下载版，约 22 MB 未压缩）
bash scripts/build-installer-app.sh

# 5) DMG（约 15 MB）
bash scripts/package-dmg.sh

# 6) 整理两个下载文件（统一命名 + SHA256SUMS）
bash scripts/prepare-downloads.sh [~/Downloads/FIVAHelper.exe]
```

产物：

- `dist/Analog RX Installer.app`
- `dist/AnalogRX-macOS.dmg`
- `dist/downloads/AnalogRX-macOS.dmg`
- `dist/downloads/AnalogRX-Windows.exe`
- `dist/downloads/SHA256SUMS`

## 2. 本地自检

```sh
APP="dist/Analog RX Installer.app"
codesign --verify --strict --deep "$APP" && echo "codesign OK"
(cd "$APP/Contents/Resources/analog/plugin" && shasum -a 256 --check manifest.sha256 | grep -c OK)  # 20
hdiutil verify dist/AnalogRX-macOS.dmg
cat dist/downloads/SHA256SUMS

# 可选：确认真实 App 能启动（窗口出现后 Ctrl-C / 关闭）
"$APP/Contents/MacOS/AnalogRXInstaller"
```

## 3. 上传到 R2

```sh
# 首次需要先在 Cloudflare Dashboard 启用 R2（见 DOWNLOADS-R2.md）
bash "Front Page/scripts/upload-downloads.sh" "$PWD/dist/downloads"
```

然后更新 `Front Page/projects/analogrx.html` 里：

- macOS：`vX.Y.Z · N.MB`、`SHA-256 · <dmg 哈希>`
- Windows：`vX.Y.Z · N.MB`、`SHA-256 · <exe 哈希>`

MB / 哈希一律取 `dist/downloads/SHA256SUMS` 与 `stat -f%z` 的实际值。

## 4. 提交 + 部署（网站仓库在 Front Page/ 下）

```sh
cd "$SITE/../Front Page"
git add projects/analogrx.html worker/index.mjs scripts/upload-downloads.sh menu.html
git commit -m "Update Analog RX downloads to vX.Y.Z"

cd "$SITE/.."
AEROCRAFTER_DEPLOY_SCOPE=main ./deploy.sh "Update Analog RX downloads to vX.Y.Z"
```

> 网站 AGENTS.md 的规则：默认直接部署；涉及数据删除/付费服务/域名 DNS/Worker 路由/鉴权/
> 大范围视觉重构/不可逆操作时先确认。`/downloads/*` 路由与 R2 绑定属于基础设施变更，
> 首次上线前已确认；日常换版本只覆盖文件、不改路由。

## 5. 线上验证

```sh
curl -sI https://aerocrafter.me/downloads/AnalogRX-macOS.dmg | head -8
curl -sI https://aerocrafter.me/downloads/AnalogRX-Windows.exe | head -8
curl -s https://aerocrafter.me/downloads/AnalogRX-macOS.dmg  | shasum -a 256
curl -s https://aerocrafter.me/downloads/AnalogRX-Windows.exe | shasum -a 256
curl -sL https://aerocrafter.me/projects/analogrx | grep -E "Download for Mac|Download for Windows|SHA-256"
```

- 字节数、`SHA256SUMS`、页面显示的哈希三者必须一致。
- 响应应带 `content-disposition: attachment`（点按钮直接下载）。
- 改过 HTML 后，按网站规则提醒用户在需要时**手动清一次 Cloudflare 全站缓存**。

## 6. 记录

- 更新 `docs/STATUS.md` 的"macOS 下载版已发布"一行（版本、两个哈希、链接）。
- 改了安装/恢复逻辑时，同步更新 `docs/ANALOG-RX-PLUGIN-SPEC.md` §9。

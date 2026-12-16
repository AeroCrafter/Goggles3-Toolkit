# 发布 macOS / Windows 下载（Analog RX）

每次更新下载版时按这个顺序做。目标：**同一份源码 → 同一条构建命令 → 统一文件名 →
站点按钮直接下载文件，哈希与线上一致**。

下载文件统一命名：

| 平台 | 文件名 | 来源 |
|---|---|---|
| macOS | `AnalogRX-macOS.dmg` | 本仓库构建（裁剪版安装器） |
| Windows | `AnalogRX-Windows.exe` | Analog RX for Windows，使用新版窗口标题和主标题 |

两个文件托管在 **GitHub Releases**（公开仓库 `AeroCrafter/analog-rx`），站点按钮直接链到
`releases/latest/download/<文件名>`，点按钮即下载文件，不经过商店页面。
（Windows exe 约 45 MB，超过 Cloudflare Workers 静态资源单文件 25 MiB 上限，所以不放站点 assets；
  改回自己域名直链的 R2 方案见 [DOWNLOADS-R2.md](DOWNLOADS-R2.md)，当前不用。）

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
# 只迁移原 v1.1.0 Windows 包的两处界面标题。保留原文件，使用 CPython 3.12。
mkdir -p dist/preview
python3.12 scripts/brand-windows.py dist/downloads/AnalogRX-Windows.exe dist/preview/AnalogRX-Windows.exe
bash scripts/prepare-downloads.sh dist/preview/AnalogRX-Windows.exe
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

## 3. 发布到 GitHub Releases

```sh
# 首次建仓库（已建好：AeroCrafter/analog-rx，公开）
gh repo view AeroCrafter/analog-rx >/dev/null || \
  gh repo create AeroCrafter/analog-rx --public --source=/tmp/analog-rx-release --push

# 新版本（推荐 tag = 版本号）
gh release create vX.Y.Z --repo AeroCrafter/analog-rx --title "Analog RX vX.Y.Z" \
  --notes-file /tmp/analog-rx-release-notes.md \
  dist/downloads/AnalogRX-Windows.exe dist/downloads/AnalogRX-macOS.dmg dist/downloads/SHA256SUMS

# 同一版本覆盖文件（换包/修 bug 时）
gh release upload vX.Y.Z --repo AeroCrafter/analog-rx --clobber \
  dist/downloads/AnalogRX-Windows.exe dist/downloads/AnalogRX-macOS.dmg dist/downloads/SHA256SUMS
```

然后更新 `Front Page/projects/analogrx.html` 里：

- macOS：`vX.Y.Z · N.MB`、`SHA-256 · <dmg 哈希>`
- Windows：`vX.Y.Z · N.MB`、`SHA-256 · <exe 哈希>`

MB / 哈希一律取 `dist/downloads/SHA256SUMS` 与 `stat -f%z` 的实际值。

校验发布是否完整（不下载大文件，只看 asset 大小是否与本地一致）：

```sh
gh release view vX.Y.Z --repo AeroCrafter/analog-rx --json assets \
  -q '.assets[] | .name + " " + (.size|tostring)'
stat -f '%z %N' dist/downloads/AnalogRX-*.{dmg,exe}   # 对照上面的大小
```

## 4. 提交 + 部署（网站仓库在 Front Page/ 下）

```sh
cd "$SITE/../Front Page"
git add projects/analogrx.html menu.html
git commit -m "Update Analog RX downloads to vX.Y.Z"

cd "$SITE/.."
AEROCRAFTER_DEPLOY_SCOPE=main ./deploy.sh "Update Analog RX downloads to vX.Y.Z"
```

> 网站 AGENTS.md 的规则：默认直接部署；涉及数据删除/付费服务/域名 DNS/Worker 路由/鉴权/
> 大范围视觉重构/不可逆操作时先确认。当前下载走 GitHub Releases，不改站点 Worker 路由。

## 5. 线上验证

```sh
# 1) 线上页面：按钮指向 latest/download，且没有商店链接
curl -sL https://aerocrafter.me/projects/analogrx \
  | grep -E "Download for (Mac|Windows)|releases/latest/download|SHA-256"
# 2) release 资产大小与本地一致
gh release view vX.Y.Z --repo AeroCrafter/analog-rx --json assets \
  -q '.assets[] | .name + " " + (.size|tostring)'
# 3) 可选：真实下载校验（大文件，网络慢时可跳过）
curl -sL --max-time 600 -o /tmp/AnalogRX-macOS.dmg \
  https://github.com/AeroCrafter/analog-rx/releases/latest/download/AnalogRX-macOS.dmg
shasum -a 256 /tmp/AnalogRX-macOS.dmg
```

- 页面哈希、`SHA256SUMS`、release asset 大小三者必须一致。
- 改过 HTML 后，按网站规则提醒用户在需要时**手动清一次 Cloudflare 全站缓存**。

## 6. 记录

- 更新 `docs/STATUS.md` 的"macOS 下载版已发布"一行（版本、两个哈希、链接）。
- 改了安装/恢复逻辑时，同步更新 `docs/ANALOG-RX-PLUGIN-SPEC.md` §9。

# 发布 macOS 安装包（Analog RX Installer）

每次要更新 macOS 下载版时按这个顺序做。目标：**同一份源码 → 同一条构建命令 → 同一个
文件名 → 站点页面上的哈希和实际文件一致**。

## 0. 版本号

改 `Packaging/AnalogRX-Installer-Info.plist`：

- `CFBundleShortVersionString`（例：`1.0.0` → `1.1.0`）
- `CFBundleVersion`（递增整数）

同步更新个人网站页面 `Front Page/projects/analogrx.html` 里的版本号、体积、SHA-256。

## 1. 构建

```sh
# 1) 校验插件载荷（必须 20 个文件全部 OK）
(cd ThirdParty/AnalogRX-Plugin && shasum -a 256 --check manifest.sha256)

# 2) 单元测试（含载荷防篡改、dry-run 计划、状态文案）
swift test

# 3) 完整工具箱（可选；含投屏/录制/自研 SDR）
bash scripts/build-app.sh

# 4) 独立安装器 App（下载版，约 22 MB 未压缩）
bash scripts/build-installer-app.sh

# 5) DMG（约 15 MB，< 25 MiB，可直接放 Cloudflare Workers 静态资源）
bash scripts/package-dmg.sh
```

产物：

- `dist/Analog RX Installer.app`
- `dist/AnalogRX-Installer-macOS-arm64.dmg`

## 2. 本地自检

```sh
APP="dist/Analog RX Installer.app"
codesign --verify --strict --deep "$APP" && echo "codesign OK"
(cd "$APP/Contents/Resources/analog/plugin" && shasum -a 256 --check manifest.sha256 | grep -c OK)  # 20
hdiutil verify dist/AnalogRX-Installer-macOS-arm64.dmg
shasum -a 256 dist/AnalogRX-Installer-macOS-arm64.dmg
stat -f%z dist/AnalogRX-Installer-macOS-arm64.dmg

# 可选：确认真实 App 能启动（窗口出现后 Ctrl-C / 关闭）
"$APP/Contents/MacOS/AnalogRXInstaller"
```

## 3. 拷贝到个人网站

```sh
SITE="$HOME/AI-Agent-Workspace/Derek Personal Blog/Front Page"
cp dist/AnalogRX-Installer-macOS-arm64.dmg "$SITE/assets/downloads/"
```

更新 `$SITE/projects/analogrx.html` 里：

- `vX.Y.Z · N.MB`（MB 用字节数 / 1e6）
- `SHA-256 · <新哈希>`

## 4. 提交 + 部署（网站仓库在 Front Page/ 下）

```sh
cd "$SITE/../Front Page"
git add projects/analogrx.html assets/downloads/AnalogRX-Installer-macOS-arm64.dmg menu.html
git commit -m "Update Analog RX installer to vX.Y.Z"

cd "$SITE/.."
AEROCRAFTER_DEPLOY_SCOPE=main ./deploy.sh "Update Analog RX installer to vX.Y.Z"
```

> 网站 AGENTS.md 的规则：默认直接部署；涉及数据删除/付费服务/域名 DNS/Worker 路由/鉴权/
> 大范围视觉重构/不可逆操作时先确认。只改项目页和下载文件属于默认授权范围，可用
> `DEPLOY_SCOPE=main`（不需要动 Global data Worker）。

## 5. 线上验证

```sh
curl -sL https://aerocrafter.me/projects/analogrx | grep -E "Download for Mac|SHA-256"
curl -s https://aerocrafter.me/assets/downloads/AnalogRX-Installer-macOS-arm64.dmg | shasum -a 256
curl -s https://aerocrafter.me/assets/downloads/AnalogRX-Installer-macOS-arm64.dmg | wc -c
```

哈希、字节数、页面显示必须三者一致。改过 HTML/静态资源后，按网站规则提醒用户在需要时
**手动清一次 Cloudflare 全站缓存**（页面是 `max-age=0, must-revalidate`，一般无需清，
但浏览器/边缘缓存偶发旧版时清一次最快）。

## 6. 记录

- 更新 `docs/STATUS.md` 的"macOS 下载版已发布"一行（版本、哈希、链接）。
- 如果本次改了安装/恢复逻辑，同步更新 `docs/ANALOG-RX-PLUGIN-SPEC.md` §9 与 README。

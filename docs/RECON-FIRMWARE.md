# 固件包解包侦察记录（路线 A）

日期：2026-12-07。对象：DJI Assistant 2（Consumer Drones Series）在眼镜在线时落到本地缓存的 G3 固件模块。全程只读，未点击任何 Upgrade / Downgrade，未对眼镜刷写或降级。

## 1. 固件来源与版本

- 眼镜当前版本：**V01.00.1600**（Assistant 2 升级页显示）。
- 升级服务公开接口不提供直链：`https://us.djiservice.org/api/v3/upgrade_assistant` 无参返回 `params error`；`/getfile/firmware` 返回 `signature is wrong`（需签名 URL）。
- Assistant 2 包内缓存目录：
  `/Applications/DJI Assistant 2(Consumer Drones Series).app/Contents/MacOS/DJIData/firm_cache/`
- 已复制到 `recon/firmware-cache/`（`recon/` 已 gitignore）：

| 文件 | 字节 | 模块类型 | 模块名 | 加密标识 | 说明 |
|---|---|---|---|---|---|
| `pack-main.cache` | 288,007,328 | `ZV90` | `2805` | `UFIE`（AES 加密） | 主系统/基带模块，1 个 chunk |
| `pack-a.cache` | 68,288 | `GFSK` | `1403` | 无 enc_key（仅签名） | 2.4G GFSK 链路模块 |
| `pack-b.cache` | 146,560 | `CPLD` | `2803` | 无 enc_key（仅签名） | FPGA/CPLD 位流 |
| `manifest.json` | 1,113 | — | — | — | 6 个历史版本清单（0900/1000/1300/1400/1500/1600） |

## 2. 容器格式：IM*H v2

三个包包头均为 `49 4d 2a 48`（`IM*H`），与公开工具 `o-gs/dji-firmware-tools` 的 `ImgPkgHeader`（header_version=2，2018 格式）逐字段对齐：

| 偏移 | 字段 | pack-main | pack-a | pack-b |
|---|---|---|---|---|
| 0x00 | magic | `IM*H` | `IM*H` | `IM*H` |
| 0x04 | header_version | 2 | 2 | 2 |
| 0x10 | header_size | 224 | 224 | 224 |
| 0x14 | signature_size | 384 | 384 | 384 |
| 0x18 | payload_size | 288,006,720 | 67,680 | 145,952 |
| 0x28 | auth_key | `PRAK` | `PRAK` | `PRAK` |
| 0x2C | enc_key | `UFIE` | （空） | （空） |
| 0x30 | scram_key(16) | `88d0d07d…126b70` | — | — |
| 0x60 | type | `ZV90` | `GFSK` | `CPLD` |
| 0x6C | encr_cksum | `0xE22B622C` | `0x8F8…` | `0xA13…` |
| 0x98 | plain_cksum | `0xD4451B74` | `0x602…` | `0x295…` |

v2 加密流程（工具 `dji_imah_fwsig.py` 还原）：

1. UFIE 变体密钥作为 KEK，AES-ECB 解出 16 字节 `scram_key`，得到会话密钥；
2. 载荷用 AES-CTR 解密，nonce 12 字节全零、计数器初值 0；
3. 校验和 = 全部载荷按小端 32 位字累加，掩码 `0xFFFFFFFF`。

## 3. 解密尝试与结果

### 3.1 主包（ZV90 / UFIE）

公开工具内置 6 个 UFIE 历史变体（2018-01 / 2018-07 / 2019-11 / 2020-04 / 2021-06 / 2021-08）。逐个作为 KEK 试解主包前 2 KB：

| UFIE 变体 | 首块熵（bits/byte） | 明文魔数 |
|---|---|---|
| 2021-08 | 7.915 | 无 |
| 2021-06 | 7.905 | 无 |
| 2020-04 | 7.911 | 无 |
| 2019-11 | 7.908 | 无 |
| 2018-07 | 7.912 | 无 |
| 2018-01 | 7.916 | 无 |

- 加密载荷校验和 `0xE22B622C` **匹配**（密文完整、传输无损）；
- 解密后校验和 `0x860E0BD7` ≠ 期望 `0xD4451B74`；首块仍是 7.91 bits/byte 高熵，未检出 ELF / gzip / SquashFS / USTAR / Android 签名。
- 结论：**2026 固件使用了轮换后、未公开的 UFIE KEK**（或在 UFIE 之外还有第二层加密）。公开密钥表最新只到 2021-08，无法解开 1600 固件主模块。

### 3.2 两个签名包

- **pack-a（GFSK / 1403）**：无加密，载荷熵 7.165；头 `78 56 00 20 15 12 00 00 1d 12…`，像一张递增偏移表；标准 zlib 各偏移解压均失败。不是可直接读取的文件系统。
- **pack-b（CPLD / 2803）**：无加密，载荷熵 3.462，头全 `0xFF` 填充，符合 FPGA 配置位流特征；属于位流而非可读代码，公开工具链无对应解析器。

### 3.3 工具链覆盖度

`o-gs/dji-firmware-tools` 的 xV4 模块目标表只列 CAM / FC / GIMBAL / CENTER / RMRAD / WIFI / VENC / LBMCA / BATTFW / ESC 等 2016–2021 机型模块；**没有 `ZV90`、`GFSK`、`CPLD` 目标，也没有 Goggles 3 相关条目**。

## 4. 阻塞点

1. 主模块加密密钥未公开，静态解包到此为止；拿不到系统/基带镜像，就无法直接定位射频驱动、频点控制节点和模拟接收相关代码，也无法改 UI。
2. 两个小模块不是明文文件系统，无现成解析器。
3. 设备身份 / 签名 URL 由 Assistant 2 在运行时从 DJI 服务取到；公开下载中心不提供 G3 独立固件。

## 5. 能绕过该阻塞的三条路线

- **路线 B：Visor 插件 bundle**。登录 visor.technology 并取得已购插件后，从 Companion ↔ 眼镜 / 云端流量里抓 USTAR 归档（分片上传、末片 MD5、启动前 sha256 校验），解包直接看插件怎么访问射频节点。需要账号与插件授权，是最快拿到参考实现的路径。
- **路线 C：眼镜端 shell**。复现 Companion 的 DUSS 握手与 `stock.bootstrap.launch`，在出厂机上拿到 `/system/bin/sh`，直接枚举 `/system`、`/vendor`、`/blackbox` 下的驱动节点与二进制；门槛是复现私有协议握手和 bootstrap 校验（见 `RECON-COMPANION.md`）。
- **路线 A'：等密钥泄露 / 他处流出的 1600 明文镜像**。若出现已解包的 1600 系统镜像，可直接检索射频与模拟接收字符串。

## 6. 复现命令

```sh
cd recon/firmware-cache
# 解析 IM*H 包头（venv 已装 pycryptodome）
../venv/bin/python ../tools-dji-fw/dji_imah_fwsig.py -u -f -vv -i pack-main.sig

# 遍历公开 UFIE 变体试解首块（熵 + 魔数筛选）
../venv/bin/python - <<'PY'
import importlib.util, math, collections
from Crypto.Cipher import AES
from Crypto.Util import Counter
spec = importlib.util.spec_from_file_location("imah", "../tools-dji-fw/dji_imah_fwsig.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
data = open("pack-main.cache","rb").read()
h = m.ImgPkgHeader.from_buffer_copy(data)
off = h.header_size + h.signature_size
payload = data[off:off+h.payload_size]
scram = bytes(h.scram_key)
for kstr, KEK in m.keys.items():
    if not kstr.startswith("UFIE"): continue
    sess = AES.new(KEK, AES.MODE_ECB).decrypt(scram)
    ct = Counter.new(32, b"\0"*12, initial_value=0)
    pt = AES.new(sess, AES.MODE_CTR, counter=ct).decrypt(payload[:2048])
    ent = -sum(v/len(pt)*math.log2(v/len(pt)) for v in collections.Counter(pt).values())
    print(kstr, round(ent,3), pt[:16].hex())
PY
```

## 7. 证据文件位置

- `recon/firmware-cache/pack-main.cache` / `pack-a.cache` / `pack-b.cache` / `manifest.json`
- `recon/firmware-cache/pack-main_2805.bin`（错误密钥解出的高熵残片，仅供复核）
- `recon/firmware-cache/pack-a.bin` / `pack-b.bin`（剥离头与签名后的载荷）
- `recon/tools-dji-fw/`（克隆的公开工具链）

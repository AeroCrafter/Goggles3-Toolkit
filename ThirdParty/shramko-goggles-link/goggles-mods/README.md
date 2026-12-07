# goggles-mods

Приёмник Eyepiece для DJI Goggles 3, собранный **из исходников** natartos PR #5 (а не из чужого бинарника).

## Сборка
```
bash build.sh
```
Нужен Android NDK (по умолчанию `C:\dev\_tools\android-ndk-r26d`). Исходники берутся из `_upstream/natartos` (см. `scripts/fetch_upstreams.ps1`). Выход в `dist/` (бинарники закоммичены в репозиторий, чтобы установщик их бандлил):
- `natartos_loader.so` — загрузчик модов (LD_PRELOAD в dji_glasses).
- `hook_overlay.so` — overlay (прячет GUI, инъекция кадров через fb_shared).
- `hook_menu.so` — меню-фреймворк; `mod_zuim_eyepiece.so` — пункт меню Eyepiece.
- `eyepiece_bridge` — приёмник: H.264 по TCP → VC8000D → экран очков, трекинг головы.

Все бинарники — aarch64 Android (API 28). 2026-11-28 собраны и проверены вживую: монитор в Goggles 3 ~100 fps.

Приёмник `eyepiece_bridge` — natartos PR #5 @ `f51ba1d` плюс патчи из [patches/natartos-f51ba1d-fixes/](patches/natartos-f51ba1d-fixes/README.md) (сейчас один: двойной free в обработчике EP_VIDEO, автор исправления TN000). Остальные бинарники — неизменённая сборка того же коммита. Авторы и лицензии: [../THIRD_PARTY.md](../THIRD_PARTY.md), [../NOTICE](../NOTICE). Соответствующий исходный код по AGPL-3.0 — закреплённый коммит natartos плюс эти патчи. `build.sh` сам берёт чистую копию коммита, применяет патчи по порядку имён и собирает; SHA-256 `eyepiece_bridge`: `e7bae1f726a9b5140e99f090fd8fd314b296929f9aafa56eeb7bb62ee9aebc43`. Переменная `SRC=` берёт ваше дерево как есть, без патчей.

## Установка
Делает `../orchestrator/deploy_goggles3.py` (SELinux permissive, /vendor rw, push, инъекция, запуск моста, forward).

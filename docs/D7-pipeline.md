# D7 · 每日自动构建 + 部署流水线

> 本文件说明 `premiosmx.com` 的自动更新链路：谁触发、跑什么、需要哪些密钥、失败怎么查。

## 1. 链路总览

```
GitHub Actions（每天 6 次，按开奖时间排）
  1. catchup.py        补上次漏掉的期号（读聚合源的历史页，只补不覆盖）
  2. collect.py --offline 抓当天结果（聚合源 resultados.melate-e.com）
  3. bash build.sh     重建两站 + 跑 validate.py + validate_deep.py（任何一项红 → 整个 job 失败）
  4. git commit/push   把 data/ 里新的 JSON 提交回仓库（数据要跨运行保留）
  5. curl Deploy Hook  通知 Cloudflare Pages 重新构建并发布
  6. 失败 → notify-failure.sh 告警（Telegram / 通用 webhook）
```

关键点：**采集出来的数据必须提交回仓库**。Actions 的机器是临时的，不提交就等于每次从同一份旧数据重建。

## 2. 仓库结构要求

仓库根目录就应该是 `mx-sites/` 这一层（即本包解压后的内容），因为工作流用的是这些相对路径：

```
.github/workflows/daily.yml
build.sh
requirements.txt
collectors/  data/  sites/  tools/  dist/
```

若仓库根目录还套了一层 `mx-sites/`，需要把工作流里的路径前缀补上，否则第 2 步就会报找不到文件。

## 3. 需要的 GitHub Secrets

路径：仓库 → Settings → Secrets and variables → Actions → New repository secret。

| 名称 | 必填 | 用途 |
|---|---|---|
| `CF_PAGES_DEPLOY_HOOK` | **是** | Cloudflare Pages 的 Deploy Hook 完整 URL。缺失时流水线在部署那一步直接报错并告警，不会假装成功。 |
| `TELEGRAM_BOT_TOKEN` | 否 | 失败告警发到 Telegram。 |
| `TELEGRAM_CHAT_ID` | 否 | 同上，接收告警的会话 ID（与 token 同时配置才生效）。 |
| `ALERT_WEBHOOK_URL` | 否 | 通用 JSON webhook（Slack / Discord / Zapier 均可），收到的报文是 `{"text": "..."}`。 |

三者都不配也不会静默失败：job 会红，GitHub 照常给仓库所有者发失败邮件，`$GITHUB_STEP_SUMMARY` 里有抓取与采集的 JSON 摘要。

### 3.1 Deploy Hook 怎么拿

Cloudflare 控制台 → Workers & Pages → 选 `premios-mx` 项目 → Settings → Builds & deployments → Deploy hooks → Add deploy hook（分支选 `main`）→ 复制 URL。

### 3.2 Cloudflare Pages 项目设置（构建在 CF 侧完成）

| 配置项 | 值 |
|---|---|
| Framework preset | None |
| Build command | `pip install -r requirements.txt && bash build.sh` |
| Build output directory | `dist/lottery` |
| 环境变量 | `PYTHON_VERSION=3.12`、`MX_DOMAIN_LOTERIA=premiosmx.com` |

`build.sh` 会同时构建体育站到 `dist/sports`（当前是 noindex 状态），发布目录只取 `dist/lottery`，所以体育站不会上线。

### 3.3 可选：不走 Deploy Hook，直接用 API 上传

如果不想让 CF 侧执行构建（省 CF 构建分钟数，或用固定 Python 版本），改成在 Actions 里构建后用 wrangler 直推：

- 需要的密钥：`CLOUDFLARE_API_TOKEN`、`CLOUDFLARE_ACCOUNT_ID`
- Token 权限（最小集）：**Account → Cloudflare Pages → Edit**（只需要这一条；不要给 Zone 或 DNS 权限）
- 命令：`npx wrangler pages deploy dist/lottery --project-name premios-mx --branch main`

两种方式二选一即可；同时开也不会出错，只是会多构建一次。

## 4. 触发时间表

UTC（GitHub cron 只认 UTC）→ 墨西哥城（全年 UTC-6，2022 年起无夏令时）：

| UTC | CDMX | 为什么这个点 |
|---|---|---|
| 19:20 | 13:20 | Tris 13:00 开完 |
| 21:20 | 15:20 | Chispazo 15:00、Tris 15:00 |
| 23:20 | 17:20 | Tris 17:00 |
| 01:20 | 19:20 | Tris 19:00 |
| 03:05 | 21:05 | Melate / Revancha / Revanchita / Retro / Chispazo / Tris 21:00 |
| 05:40 | 23:40 | 当天收尾 + 全量重建 |

## 5. 第一次跑 / 补历史缺口

Actions → 选 `Actualización diaria` → **Run workflow**，`dias` 填 `30`（默认 7）。

`catchup.py --dias N` 会把最近 N 天里 `data/lottery/historial/*.json` 缺失的期号补齐；它只添加不存在的期号，已有记录一律不动，所以填大一点没有副作用。

补充说明：截至打包时（墨西哥城 2026-11-25 中午），11-25 当天的开奖还没举行，所以包里最新数据是 Melate 11-22、Chispazo/Tris/Retro/Gana Gato 11-24。11-25、11-26 的数据会在开奖后由流水线自动采集，不需要手工补。

## 6. 失败怎么查

1. 先看告警里的 `runs/<id>` 链接 → 打开这次运行的日志。
2. 常见红点：
   - `Falta el secreto CF_PAGES_DEPLOY_HOOK`：第 3 节没配。
   - `Deploy hook: HTTP 404/403`：hook 被删了或分支不对，重新生成。
   - `git push` 失败：分支保护开着，或 Actions 没有写权限（工作流里已声明 `permissions: contents: write`，仓库设置里也要允许）。
   - 验收红：`validate.py` / `validate_deep.py` 会打印具体是哪一页哪一条，按提示修。
3. 数据层面：`data/lottery/ultima-ejecucion.json` 是心跳（每天最多写一次），`logs/` 在仓库里被 gitignore，只在当次运行的产物里。

## 7. 已知限制（写下来免得以后当成 bug 查）

- GitHub 的 cron **不准时**：高峰期常延迟 5–15 分钟，偶尔整次跳过。所以时间点卡在开奖后 20 分钟，且第二天那次会兜底补。
- 仓库连续 **60 天没有任何提交**，GitHub 会自动停用定时工作流。工作流在“当天没有新数据”时会写一次心跳文件并提交（每天最多一次），用来避免这个坑。
- 私有仓库每月 2000 分钟额度：现在 6 次/天 × 约 3–4 分钟 ≈ 700 分钟/月，留有余量；要省可以减到 3 次/天（21:05 CDMX、23:40 CDMX，加一次早上）。
- 官方源（`*.gob.mx`）在多数海外机房不可达，所以采集用 `--offline` 只走聚合源。**双源对比目前是缺失状态**，站点文案已按单源口径改写，不要在这条链路上写“已与官方对比”。
- 聚合源改版会让 `crosscheck.py` 的解析失效。失效的表现是 `catchup` 的 `agregados` 全为空、`collect` 的 `fuentes.contraste_hoy.juegos` 全为 0 —— 两者都正常时为 0 只是因为当天还没开奖，要看 `fecha` 判断。

## 8. 自检命令

```bash
pip install -r requirements.txt
python3 collectors/lottery/catchup.py --dias 7   # 打印每个玩法补了哪些期
python3 collectors/lottery/collect.py --offline  # 打印数据源状态
bash build.sh                                    # 必须以 0 退出
```

`build.sh` 最后两行必须是：

```
RESULTADO: TODO OK
TODO OK — sin problemas
```

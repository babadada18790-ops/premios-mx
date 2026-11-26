# Premios MX · 交付包

> **2026-11-25 终版**：品牌改为 **Premios MX**，域名 **premiosmx.com**，取消 `noindex`。
> 彩票站 2,288 → **14,140 页**；历史回填到 2010 年，共 **9,896 期**真实开奖。
> 新增：今日全部开奖时间表、按期号搜索、`/ayer/` ×7、分享卡片 8 张、每玩法品牌色、4 个传统玩法页面框架。
> 逐项结果见 `docs/交付报告-20261125-最终.md`。

按 `zaka-build-brief-20261125.md` 做的两个独立静态站，Cloudflare Pages 直接可部署，**没有服务器、没有 SSR、运行时不调任何接口**。

```
mx-sites/
├── build.sh / package.json      # 一条命令构建两站 + 验收
├── collectors/                  # 采集脚本（Python，标准库 + 无付费 API）
│   ├── common/                  # HTTP 重试 / 日志 / 告警队列 / 幂等
│   ├── lottery/                 # 彩票：官方源 + 对账源 + 历史回填
│   └── sports/                  # 体育：ESPN 赛程/比分 + 自算积分榜
├── data/                        # 采集出的真实数据（静态 JSON）
│   ├── lottery/                 # 9,896 期真实开奖（2010→2026）
│   └── sports/                  # 18 队 / 161 场 / 153 场已完赛
├── sites/                       # 两站生成器 + 各 10 套 Jinja2 模板 + CSS
├── workers/                     # Cloudflare Worker：官方站桥接（可选）
├── dist/                        # 构建产物（可直接部署）
│   ├── lottery/                 # 14,140 页
│   └── sports/                  # 216 页
├── docs/                        # D1–D6 全部交付文档
└── tools/                       # 验收 / 词覆盖 / 双源测试
```

## 快速开始

```bash
pip install jinja2
MX_DOMAIN_LOTERIA=premiosmx.com python3 sites/lottery/build.py
python3 tools/validate.py         # 十条验收 + 内链 + 标题描述长度
python3 tools/validate_jsonld.py  # JSON-LD 全站校验
node qa/ui-check.mjs http://127.0.0.1:8123   # 浏览器交互自检（需 playwright）
```

验收输出（当前状态）：

```
[OK] Premios MX (lottery) — 14144 páginas, 14140 URLs en sitemap
[OK] Marcador MX (sports) — 216 páginas, 216 URLs en sitemap
RESULTADO: TODO OK
JSON-LD: 0 errores (14,144 páginas)
ui-check: 42/42 pruebas OK
```

## 本地预览

```bash
python3 -m http.server 8080 -d dist/lottery
python3 -m http.server 8081 -d dist/sports
```

## 部署到 Cloudflare Pages

```bash
# 两个站分别建一个 Pages 项目
npx wrangler pages project create premios-mx
npx wrangler pages deploy dist/lottery --project-name=premios-mx

npx wrangler pages project create marcador-mx
npx wrangler pages deploy dist/sports --project-name=marcador-mx
```

部署前把占位域名换成真实域名（一处改，全站生效）：

```bash
MX_DOMAIN_LOTERIA="premiosmx.com" MX_DOMAIN_DEPORTES="tudominio2.mx" \
  python3 sites/lottery/build.py && python3 sites/sports/build.py
```

替换后会重建 canonical / og:url / sitemap / robots，占位符残留为 0（已实测）。

## Worker（可选，用来打通官方站）

`workers/mascarillas-proxy` 是一个只读的 Cloudflare Worker，只放行 6 个 `*.gob.mx` 主机：

```bash
cd workers/mascarillas-proxy
npx wrangler deploy                 # 部署到自己的账号
node test-local.mjs                 # 本地跑一遍路由（不发包到 gob.mx）
curl "https://premiosmx-oficial.<usuario>.workers.dev/probe?host=www.loterianacional.gob.mx"
```

拿到 Worker 地址后拉官方 Mascarilla：

```bash
python3 collectors/lottery/fetch_mascarilla_worker.py \
  --worker https://premiosmx-oficial.<usuario>.workers.dev --fecha 2026-11-24
```

## 更新数据

```bash
python3 collectors/lottery/collect.py --offline   # 当前网络出口下用对账源
python3 collectors/sports/collect.py             # 体育，无需 key
python3 sites/lottery/build.py && python3 sites/sports/build.py
```

回填历史（按年份，可重复执行，不会覆盖已有记录）：

```bash
python3 collectors/lottery/backfill_years.py --juego melate --desde 2010
python3 collectors/lottery/backfill_years.py --todos
```

Serie de la bolsa por sorteo (Melate, Revancha, Revanchita y Retro). La fuente publica
la cifra que pasa al sorteo **siguiente**, así que la bolsa jugada en el sorteo N sale
de la ficha del N−1; el script lo convierte, verifica que las dos vías coincidan y no
escribe nada si hay conflicto:

```bash
python3 collectors/lottery/backfill_bolsas.py --minimo 12     # escribe
python3 collectors/lottery/backfill_bolsas.py --dry-run       # solo informa
python3 tools/verify_premios.py                               # tablas de premios vs fuente
```

官方 `.gob.mx` 在当前构建环境被出口拦死（CONNECT 502），详见 `docs/D1-数据源验证报告.md` 与 `docs/D2-采集脚本说明.md` 第 7 节的三条路线。采集器本身与部署位置无关。

## 已知边界（先说清楚，不用你踩坑才发现）

1. **官方源不可达**：本环境影响的是"从哪抓"，不是"抓什么"。脚本里的官方解析器已按 D1 核实过的路径与 PDF 变体写好，换到 CF Worker / VPS 上即可跑。
2. **体育数据源有污染**：ESPN 的 `mex.1` 把 Mazatlán 标成 Atlante、积分榜排名全返 17、有一行重复。代码里已做标签纠正与"由原始比分自算积分榜"，并与公开表逐队对比 17 队零差异。
3. **伤停 / 首发 / 赔率 / xG 一律留空**：任务书禁止编造，页面明确标"待确认"，不留假数字。
4. **不发布概率**：没有验证过的模型就不发百分比，`/modelo/` 把五条发布条件写死了。

## 文档索引

| 文件 | 内容 |
|---|---|
| `docs/D1-数据源验证报告.md` | 每个源的连通性、TTFB、真实样本、字段清单、待确认清单结论 |
| `docs/D2-采集脚本说明.md` | 怎么跑、cron、双源规则、幂等、速度实测、已知数据缺陷 |
| `docs/D3-模板清单.md` | 20 套模板 / 2,486 页、每套的模块与真实数据来源 |
| `docs/D5-cobertura-palabras-clave.csv` | 9,093 个关键词 → 模板 → URL 模式 → 优先级 |
| `docs/D5-resumen.md` | 按模板与优先级的分组统计 |
| `docs/D6-文案.md` | 全部标题/描述（实测字数）+ 关键段落原文 |
| `docs/验收报告.md` | 任务书 §7.2 十条验收逐条结果 |
| `docs/验收报告-深化20261125.md` | 深化 P0/P1 逐项结果 + 三项没做的说明 |
| `docs/交付报告-20261125-最终.md` | **本批 P0/P1/P2 逐项结果、期数、Worker 测试、Lighthouse、未做项** |
| `docs/D2′-前端与图片管线.md` | 6 个前端组件、开奖日历来源、12 张图的管线 |
| `docs/D3′-模板清单变更.md` | L1–L16 变更 + 新增 18 页 + JSON-LD 结构 |
| `docs/D6′-文案与口径.md` | 新页面文案、口径句、徽标规则、FAQ 清单、红线自查 |
| `qa/` | 12 张实测截图 + 端到端测试原始输出 |

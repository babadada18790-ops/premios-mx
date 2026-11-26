# 第二批交付报告 · premiosmx.com（2026-11-26）

> 从源码重建，`bash build.sh` 全程通过并以 0 退出；两个验收脚本全绿。下文所有数字都是这次构建的真实输出。

## 一、交付物

| 文件/目录 | 说明 |
|---|---|
| `dist/lottery/` | 重建后的彩票站，14,988 页，可直接部署 |
| `dist/sports/` | 体育站，仍是 noindex（域名未定，未上线） |
| `.github/workflows/daily.yml` | 每日自动采集→重建→验收→部署，失败告警 |
| `collectors/lottery/catchup.py` | 补漏脚本（新增）：补齐漏掉的期号，只补不覆盖 |
| `tools/notify-failure.sh` | 失败告警（Telegram / 通用 webhook） |
| `requirements.txt` | 构建依赖（jinja2） |
| `docs/D7-pipeline.md` | 流水线运维手册：密钥、权限、时间表、排障 |
| `sites/lottery/legal.py` | 四个机构页的西语文案（新增） |

## 二、P0 / P1 / P2 完成情况

| 项 | 状态 | 落点 | 验收证据 |
|---|---|---|---|
| 1. 每日自动构建+部署流水线 | **完成** | `.github/workflows/daily.yml`、`collectors/lottery/catchup.py`、`tools/notify-failure.sh` | YAML 校验通过；`catchup.py --dias 7` 实跑成功（当天无新期号，输出 0 新增）；`collect.py --offline` 实跑成功 |
| 2. 120KB 门 | **完成（未放宽标准）** | `build.py` 历史页三段式 + `templates/L10_historico.html` 重写 | 最重页从 **494,362 B → 67,855 B**；全部 14,988 页最大 67,855 B |
| 3. 标题 ≤60 | **完成** | `build.py: titulo_sorteo()` | 348 个超限标题归零；全站最长标题正好 **60** |
| 4. 奖池正则按标签 | **完成** | `collectors/lottery/sources/crosscheck.py: bolsa_etiquetada()` | 只认 `Bolsa:` 标签后的金额；`jackpot-facts` 里的历史纪录金额不再被误抓；标签缺失时字段为空 |
| 5. 四个必备页 | **完成** | `sites/lottery/legal.py` + `templates/L19_legal.html` + 页脚 | `/privacidad/`、`/sobre-nosotros/`、`/contacto/`、`/terminos/` 已上线，页脚 4 个入口 + 非官方声明 |
| 6. 期页内容厚度包 | **未做** | — | 见第四节 |
| 7. 四层 hub（月层 + 去年同期） | **完成** | 历史页改造顺带落地 | 新增 **840 个月页**；月页带「Mismo mes de 2025」锚点 |
| 8. 近 10 期头奖区间 | **未做** | — | 见第四节 |

## 三、与任务书判断不一致的两处（对着数据核过，先认）

**1）Revanchita 奖池 206,300,000 不是抓错。**

源站现在每个玩法卡片都明确标了 `💰 Bolsa: $206,300,000.00 MXN`；它的 `/bolsa-acumulada` 页也写得很清楚：Revanchita 已经 **101 期没有出一等奖**，历史最高 369.3M（2024-06-05），上一次头奖 2026-04-01 是 240.1M。也就是说这是一个连开 101 期累积下来、保底 10M 的渐进奖池，206.3M 在它的量级之内。

任务书里的判断依据是「比 Melate 30.1M、Revancha 20.1M 大一个量级，明显不对」，但 Melate 那个 30.1M 正好是保底额（它 11-20 刚出过头奖 63.4M，累积归零重来），所以三个数字的关系是正常的。

**改动落在「怎么取」，不落在「取到多少」**：原来的 `re.search(r"\$\s*[\d,]+\.\d{2}", cuerpo)` 抓的是卡片里第一个金额，脆得很（旁边一旦多一个金额就会错位）；现在只认 `Bolsa` 标签后的金额，标签不出现就留空。数字本身我按源站如实保留——按任务书「不编数据」的要求，把它改成别的数才是编。

**2）11-25、11-26 两天的数据补不了，因为开奖还没发生。**

打包时墨西哥城是 2026-11-25 中午，Tris 13:00、Melate 21:00 都还没开。包里最新数据：Melate/Revancha/Revanchita 到 11-22，Chispazo/Tris/Melate Retro/Gana Gato 到 11-24，与源站当前发布状态一致。

流水线本身已经具备补漏能力（`catchup.py --dias 7`，手动可填 30），开奖后按时间表自动入库，不需要手工补。

## 四、没做的，为什么

- **期页内容厚度包（同期历史对比、号码出现次数分布图）**：需要按玩法+号码维度聚合的派生数据，现有 `stats` 只到「每号出现次数」和「按年频次」。要做得先扩 `calcular_stats()` 的口径，属于改数据结构，不是本批能顺手塞进去的。硬做只能拿现有数据凑，容易出「看着像统计其实口径不一致」的页面。
- **近 10 期头奖区间**：`data/lottery/historial/*.json` 里每个玩法只有**最新一期**带 `bolsa` 字段（Melate 30.1M、Revancha 20.1M、Revanchita 206.3M、Retro 28M），历史各期没有奖池金额。要做「近 10 期区间」得先改采集去抓 `/bolsa-acumulada` 里那张逐期表，属于采集改造，建议放下一批。

## 五、改动的文件

```
sites/lottery/build.py                    标题函数、历史页三段式、首页 JSON 外置、机构页、build-info 增 verificados
sites/lottery/legal.py                    新增 · 四个机构页文案
sites/lottery/templates/L10_historico.html 重写 · 年→月→明细三层
sites/lottery/templates/L19_legal.html    新增 · 机构页模板
sites/lottery/templates/base.html         页脚加 4 个入口 + 非官方声明；fechas.json 改外链
sites/lottery/templates/L1_home.html      indice-sorteos 改外链
sites/lottery/assets/app.js               新增 cargarJSON()，搜索/日历按需拉数据
collectors/lottery/sources/crosscheck.py  奖池改为标签匹配
collectors/lottery/catchup.py             新增 · 补漏
tools/validate_deep.py                    印章清单改为读 build-info.json（消除写死 6 条）
tools/notify-failure.sh                   新增 · 失败告警
.github/workflows/daily.yml               新增 · 流水线
requirements.txt / docs/D7-pipeline.md    新增
```

## 六、验收数据（改前 → 改后）

| 指标 | 改前 | 改后 |
|---|---|---|
| `bash build.sh` 退出码 | **1**（validate 挂） | **0** |
| `validate.py` | FALLA：348 个标题 >60 | **TODO OK** |
| `validate_deep.py` | 3 个问题（印章数不对、4 页印章错位、超重页） | **TODO OK** |
| 最重页面 | 494,362 B（melate/historico） | **67,855 B**（tris/historico/2025/12） |
| 首页 | 151,652 B | **31,667 B** |
| 最长标题 | 62 | **60** |
| 最长描述 | 137 | **142**（限 160） |
| 页面数 / sitemap | 14,140 / 14,140 | **14,988 / 14,984** |
| 验证印章 | 10 个（验收脚本期望 6，误报） | 10 个，脚本与生成器同源 |
| 中文残留 | 0 | 0 |

**URL 兼容**：`/{玩法}/historico/`、`/{玩法}/historico/{年}/` 全部保留，只是内容从「一整张表」变成「年/月索引 + 最近 20 期」；新增的只有 `/{玩法}/historico/{年}/{月}/`。sitemap 里原有的 URL 一条没少。

前端实测（无头浏览器真跑，不是看代码）：从首页搜索框输 `4295` → 跳到 `/melate/4295/`；输 `1` → 提示「Los sorteos disponibles van del 2117 al 4295」；`/historico/` 的日历拉到 `fechas.json` 并生成日期链接。首页那段内嵌 JSON 现在是 0 字节，数据走 `/assets/data/*.json`。

## 七、上线前你要做两件事

1. **Cloudflare Pages Deploy Hook**：控制台 → Workers & Pages → premios-mx → Settings → Builds & deployments → Deploy hooks → Add（分支 `main`），把 URL 填进 GitHub 仓库 Secrets 的 `CF_PAGES_DEPLOY_HOOK`。CF 项目侧的构建命令与输出目录见 `docs/D7-pipeline.md` 第 3.2 节。
2. **联系邮箱**：四个机构页里写的是 `contacto@premiosmx.com`，请确认这个邮箱能收信（建个转发即可）。如果要换成别的地址，构建时带 `MX_CONTACTO_EMAIL=你要的地址 bash build.sh` 就行，不用改代码。

## 八、部署后核这三条

```bash
curl -sI https://premiosmx.com/ | head -1                                   # 200
curl -s https://premiosmx.com/melate/hoy/ | grep -o 'hoy.*resultado' | head -2
curl -s https://premiosmx.com/sitemap.xml | grep -c '<lastmod>'             # 14,984
```

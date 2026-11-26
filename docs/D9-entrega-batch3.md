# 第三批交付报告 · premiosmx.com（2026-11-26）

> 从源码重建（底包 `premios-mx-batch3-base-20261126.zip`），`bash build.sh` 退出码 0，两个验收脚本全绿。
> 下文所有数字都是这次构建/采集的真实输出，不是估算。

## 一、交付物

| 文件/目录 | 说明 |
|---|---|
| `dist/lottery/` | 重建后的彩票站，16,748 页，可直接部署 |
| `dist/sports/` | 体育站，仍是 noindex（域名未定，未上线） |
| `collectors/lottery/sources/crosscheck.py` | 新增 bolsa 每期解析（`parse_bolsas_acumuladas`、`bolsa_del_sorteo`）；`parse_sorteo` 支持全部玩法 |
| `collectors/lottery/backfill_bolsas.py` | **新增**：把每期 bolsa 回填进 historial，带一致性校验与冲突报告 |
| `collectors/lottery/collect.py` | 修正 bolsa 归属（原来会把下一期的钱记到本期） |
| `tools/verify_premios.py` | **新增**：奖金表逐格对源站，差异分类为 formato / periodo / valor |
| `sites/lottery/build.py` | 期页三个模块 + hub 头奖区间 + bolsa 口径 |
| `sites/lottery/templates/L3_sorteo.html`、`L2_juego.html`、`L13_bolsa.html`、`L14_fuentes.html`、`L1_home.html`、`L17_ayer.html` | 对应模板 |
| `sites/lottery/assets/base.css` | 只加了几行（频率档位徽章、四列网格），没引任何外部库 |
| `data/lottery/historial/{melate,melate_retro,revancha,revanchita}.json` | 每期补 bolsa 三字段（号码、日期、来源一字未动） |

## 二、P0 完成情况

### 1. 期页内容厚度包（11,401 个期页，全部落地）

| 模块 | 数据来源 | 覆盖 |
|---|---|---|
| 这组号码出现过几次 | `indices_sorteos` 的完整组合签名（本批给期页加了前 5 次明细 + 链接） | **11,401 / 11,401** |
| 去年同期对比 | 同月同日；无则取 ±7 天内最近的一期并写明差几天；超过 7 天整块不显示 | **8,213 / 11,401** |
| 号码分布小图 | `calcular_stats` 新增 `suma_veces`（每个和值出现过多少期）+ 频率排名分档 | **11,401 / 11,401** |

去年同期分玩法覆盖：Melate 2,069/2,201、Revancha 1,860/1,992、Revanchita 1,793/1,925、Retro 1,557/1,689、Chispazo 440/1,156、Tris 351/2,141、Gana Gato 143/297。缺的那部分是档案不够一年（Chispazo/Tris 历史短）或该期是档案最早几个月，按「算不出就不显示」处理，没有拿别的期去凑。

几个实测样例（真实页面）：
- Tris #36966 同一组合历史上出现过 **7 次**（最多的一期），列出前 5 次并链到对应期页。
- Gana Gato #3060 出现过 6 次；8 个格子有重复号码时，号码表每个号码只列一行并注明。
- Melate 2,201 期里**没有任何一期**出现过重复组合，所以 Melate 的期页写的是「没有更早的同期组合」。
- Melate #4295 和值 259，历史 2,201 期里只有 1 期正好是这个和值，2,181 期（99.1%）比它小，落在 232–260 这一段。

### 2. 近 10 期头奖区间（Melate / Retro 的 hub 页）

先解决数据：源站把每期 bolsa 放在两个地方，**两处都是「给下一期」的数**，不是那期正在打的钱。

- `/bolsa-acumulada`：表头就写着 `Sorteo | Fecha | ¿Hubo ganador? | Bolsa para el siguiente`（8 行/玩法）
- `/<juego>/sorteo/N`：`… la bolsa acumulada para el sorteo N+1 fue de $X`（可通过逐期页取，取数更深）

所以「第 N 期打的 bolsa」= 源站写在 N−1 期旁边的那个数。这不是推测，用 4294 期验过：4293 期页写「bolsa para el sorteo 4294 = $63,400,000」，4294 期页写「SÍ hubo ganador del primer premio」，`/melate/ganadores` 写 4294 期 1 名中奖者拿走 **$63,400,000**。三处对上。

回填结果：

| 玩法 | 连续可核期数 | 区间 |
|---|---|---|
| Melate | 24（4272–4295） | hub 取最近 10 期 |
| Revancha | 24（4272–4295） | 10 期 |
| Revanchita | 24（4272–4295） | 10 期 |
| Melate Retro | 7（1683–1689） | 7 期（见第四节） |

Melate hub 现在显示：**$30,000,000（#4295 最低）～ $63,400,000（#4294 最高，该期中出）**，逐期列表 + 「Con ganador」标记。
Chispazo / Tris / Gana Gato 源站不公布 bolsa，hub 页确认没有这个模块（不是空壳）。

### 3. 奖金表小数位（P1）

用 `tools/verify_premios.py` 逐格对比，结论是**不用改**：

| 玩法 | 源站当前列 | 差异 | 明细 |
|---|---|---|---|
| melate_retro | `Sorteo #1689` | **0** | 与源站逐字一致；2 等奖 `$128,548` 源站本来就没有小数，3 等奖 `$1,059.58` 有。按任务书「源站本身无小数就保持原样」 |
| melate | `Sorteo #4296` | 6 处，全部 `periodo` | 源站列头已经推进到 4296 期，我们数据冻结在 4295。3ro/4to/5to 的 `ultimo`（4296 期实付）和 `promedio`（滚动均值）变了，把 4296 的数搬到 4295 上就是上一批刚修掉的错配 |

`formato`（同一金额不同小数写法）和 `valor`（无法解释的差额）两类差异都是 **0**。

## 三、这批顺带修正的一个真问题：bolsa 归属错了一期

底包 `data/lottery/historial/melate.json` 里 4295 期记着 `bolsa: "$30,100,000.00"`。但那是**4296 期**的奖金池（4296 的期页写着 `bolsa acumulada para el sorteo 4296 fue de $30,100,000.00`）；4295 那期真正在打的是 `$30,000,000`（4294 出了头奖，归零重启）。

原代码两处都吃这个错位：`L3` 写「Bolsa publicada para este sorteo」、首页卡片写「Sorteo #4295」配 4296 的钱。

修法（都不改号码、不改日期、不改来源）：
1. historial 每期新增 `bolsa`（该期在打的钱）、`bolsa_siguiente`（流向下一期）、`bolsa_siguiente_concurso`（目标期号）、`hubo_ganador`。
2. `collect.py` 不再把 `/hoy` 卡片的数写进 `bolsa`，改写 `bolsa_siguiente`，并由上一期推导本期 `bolsa`——这样日常采集不会再把这个 bug 写回来（流水线是用户侧，但代码先对齐）。
3. 首页卡片标签改成 `#4296`（配 4296 的钱）；`/bolsa-acumulada/` 增加「Pasa al siguiente」列；`/fuentes/` 里「没有历史序列」的说法删掉；FAQ 改写为两个数各自是什么。

## 四、没做到 / 跟任务书判断不一样的地方

1. **Melate Retro 没凑到 10 期，显示 7 期。** 源站 1682 期（10 月 31 日）那一期的页面**根本没有 bolsa 那段话**（页面比其他期少 2KB，只有组合和日期），`/bolsa-acumulada` 那张表也没有 1682 的「给下一期」的数。要么跳过这期假装连续、要么拿别期顶，两种都是编数，所以模块按实际的连续段显示 7 期，并在页面上写明「源站不公布所有期，序列在第一处缺口断开，不补无数据的期」。Melate / Revancha / Revanchita 三条是满 10 期。
2. **Melate 奖金表没有追源站的 4296 期。** 本批明确不补数据，追了就会重演第二批修掉的「4296 的奖金挂在 4295 页面上」。
3. **新增的两个脚本没进 GitHub 流水线。** 按任务书第 3 节，流水线落地在用户侧。不过 `collect.py` 已经能自己维护 `bolsa` 链条，新期号进来不会再错位；`backfill_bolsas.py` 是需要在冷启动或补历史时手动跑一次的工具。

## 五、验收输出（原始）

```
$ bash build.sh
[OK] Premios MX (lottery) — 16748 páginas, 16743 URLs en sitemap
  título más largo: 60 / 60 · descripción más larga: 142 / 160
[OK] Marcador MX (sports) — 217 páginas, 216 URLs en sitemap
RESULTADO: TODO OK

Verificación profunda
  faqpage: 11703 · graficos: 35 · imagenes: 13 · paginas: 16748
  pagina_mas_pesada: 68,099 B  tris/historico/2026/10/index.html
  paginas_sorteo: 11401 · sellos_verificado: 10
TODO OK — sin problemas
```

```
$ python3 tools/verify_premios.py
melate       Sorteo #4296  filas 9  {formato: 0, periodo: 6, valor: 0}
melate_retro Sorteo #1689  filas 7  {formato: 0, periodo: 0, valor: 0}
```

```
$ python3 collectors/lottery/backfill_bolsas.py --minimo 12 --dry-run
melate       ok  conflictos []  ventana 4272–4295 (24)  fichas_ok 18  fallidas []
melate_retro ok  conflictos []  ventana 1683–1689 (7)   fichas_ok 16  fallidas [1681: 该期页无 bolsa 句]
revancha     ok  conflictos []  ventana 4272–4295 (24)  fichas_ok 18  fallidas []
revanchita   ok  conflictos []  ventana 4272–4295 (24)  fichas_ok 18  fallidas []
```

自己另外跑的核对：
- 11,401 个期页的 `data-grafico` 全部是合法 JSON（0 个坏的）。
- 抽样 6 个页面做标签配对：0 个未闭合。
- 375px 宽度实测 8 个页面：`scrollWidth == clientWidth`，**无横向滚动**；1185px 宽度下四张奖池卡片并排正常。
- 全站 0 中文（validate.py 覆盖 HTML/CSS/JS）。

## 六、体积变化

| 页面 | 改前 | 改后 |
|---|---|---|
| 期页（Melate #4294） | 17,128 B | 21,001 B |
| 期页中位数 | 14,461 B | 18,040 B |
| 最重期页 | 17,396 B | 21,025 B |
| Melate hub | 31,412 B | 34,337 B |
| /bolsa-acumulada/ | 12,452 B | 25,696 B |

最重页面仍是 Tris 的 2026-10 月页（68,099 B），120KB 门没动。

## 七、部署后核四条

1. `curl -sI https://premiosmx.com/melate/` → 200。
2. `/melate/` 页中部有「La bolsa en los últimos 10 sorteos」，最低 $30,000,000（#4295）、最高 $63,400,000（#4294）。
3. `/melate-retro/` 同一模块写的是「últimos 7 sorteos」（数据限制，不是 bug）。
4. 任一期页（如 `/melate/4294/`）能看到「¿Se ha repetido antes esta combinación?」「Este sorteo frente al del año anterior」「Dónde cae la suma de este sorteo」三块。

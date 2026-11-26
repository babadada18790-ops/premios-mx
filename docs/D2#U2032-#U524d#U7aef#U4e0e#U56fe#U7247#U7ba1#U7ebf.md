# D2′ · 前端组件与图片管线

站点仍是纯静态：Cloudflare Pages 直接部署，**没有服务器、没有运行时接口、不引用任何外部 JS/CSS 库**。
所有动效和图表都是手写 vanilla JS + canvas。

---

## 1. 前端组件清单

全部集中在两个文件：

```
sites/lottery/assets/base.css    14 KB  样式、动画、44px 点击区
sites/lottery/assets/app.js      24 KB  6 个模块，按需初始化
```

`app.js` 的模块在 `DOMContentLoaded` 后各自判断页面上是否存在目标节点，不存在就直接返回 ——
所以全站共用一个文件，不需要按页拆包。

| 模块 | 触发条件 | 做什么 |
|---|---|---|
| `iniciarContadores` | 页面有 `[data-contador]` | 从内联的 `#datos-horarios` 读开奖日历，算出下一场，每秒刷新。开奖后 90 分钟内切换为「Resultado en publicación」并给出链接。 |
| `iniciarCompartir` | 页面有 `[data-compartir]` | WhatsApp 是原生 `<a href="https://wa.me/?text=…">`（无 JS 也能用）；「复制链接」走 `navigator.clipboard`，失败降级 `execCommand`。 |
| `iniciarGraficos` | 页面有 `canvas[data-grafico]` | 读 canvas 上的 JSON，画柱状图或折线图。按 `devicePixelRatio` 放大，retina 不糊。窗口 resize 后 180 ms 重画。 |
| `iniciarComprobador` | 页面有 `#formulario-comprobar` | 比对最近 30 期，输出最好成绩、组合是否出现过、命中清单。号码存 localStorage。 |
| `iniciarGenerador` | 页面有 `#generador` | 按玩法规则随机选号，支持逐位锁定、复制。 |
| `iniciarCalendario` | 页面有 `[data-calendario]` | 从 `#datos-fechas` 读有开奖的日期，画月视图，只有有结果的日期可点。 |

### 数据怎么进页面

三块内联 JSON，构建时写好，运行时只读不请求：

```html
<script type="application/json" id="datos-horarios">{"melate":[{"d":[2,4,6],"h":"21:00","e":"Melate"}],…}</script>
<script type="application/json" id="datos-fechas">["2026-11-24","2026-11-23",…]</script>   <!-- 有日历的页 -->
<script type="application/json" id="datos-sorteos">{…}</script>                          <!-- 只有验票页 -->
```

没有任何 `fetch()`，断网也能用。

### 时区处理

墨西哥中部 2022 年起取消夏令时，全年 UTC-6，所以固定偏移即可：

```js
var OFFSET_CDMX = -6;
// CDMX 墙上时间 = 真实时间 + (-6h)
```

倒计时目标时间：`Date.UTC(y, m, d, hora + 6, minuto)`。

实测（构建时 CDMX 07:05）：首页显示「Tris Mediodía · miércoles 25 de noviembre a las 13:00 h」，
倒数 `05 h 50 min 32 s` —— 与 13:00 减去 07:09 一致。

### 开奖时间表（每一条都核过官方页面，没有猜的）

| 玩法 | 日历 | 时刻 | 来源 |
|---|---|---|---|
| Melate | 三 / 五 / 日 | 21:00 | loterianacional.gob.mx/Melate/Melate |
| Revancha | 同 Melate | 21:00 | 同上（同一组合、同一场次） |
| Revanchita | 同 Melate | 21:00 | 同上 |
| Melate Retro | 二 / 六 | 21:00 | loterianacional.gob.mx/MelateRetro/melateretro |
| Chispazo | 每天 | 15:00（De las Tres）+ 21:00（Clásico） | comercializadores.pronosticos.gob.mx/Chispazo/chispazo |
| Tris | 每天 | 13:00 / 15:00 / 17:00 / 19:00 / 21:00 | comercializadores.loterianacional.gob.mx/Tris/Tris |
| Gana Gato | 二 / 四 / 六 | 21:00 | comercializadores.pronosticos.gob.mx/GanaGato/GanaGato |

任务书里标「待核实」的六项（Retro 时刻、Chispazo 15:00 场、Tris 四场、Gana Gato 时刻）全部在上面
这些官方页面找到了明确文字，因此倒计时**全量开启**，没有留「待确认」的场次。

> ⚠️ 有一条注：有媒体页面写 Chispazo Clásico 是 21:30。这里采信官方页面写的 21:00。如果实际是 21:30，
> 改 `HORARIOS["chispazo"][1]["hora"]` 一个字符串即可。

---

## 2. 图片管线

### 生成

`~/.deepseek/skills/tools/image-batch.py`，manifest 在 `.spec/images.json`。
统一后缀（写进 style_anchor）：

```
photorealistic photography, editorial magazine quality, shallow depth of field,
warm studio lighting, clean composition,
no text, no words, no letters, no numbers, no typography, no people, no faces, no hands,
no logos, no watermarks
```

一共 12 张（任务书 P0 要 10 张，P1 要 3 张；实际出 12 张，其中 P1 的 `fuentes` 头图用 CSS 渐变代替）。

| 文件 | 尺寸 | 用在哪 | 体积 |
|---|---|---|---|
| `hero-home.webp` | 1600×900 | 首页 Hero | 48 KB |
| `hub-melate.webp` | 1600×600 | /melate/ | 31 KB |
| `hub-tris.webp` | 1600×600 | /tris/ | 20 KB |
| `hub-chispazo.webp` | 1600×600 | /chispazo/ | 65 KB |
| `hub-retro.webp` | 1600×600 | /melate-retro/ | 51 KB |
| `hub-revancha.webp` | 1600×600 | /revancha/ + /revanchita/ | 35 KB |
| `hub-gana-gato.webp` | 1600×600 | /gana-gato/ | 20 KB |
| `hub-comprobar.webp` | 1600×600 | /comprobar/ | 28 KB |
| `hub-como-cobrar.webp` | 1600×600 | /como-cobrar/ | 34 KB |
| `hub-historico.webp` | 1600×600 | /historico/ | 35 KB |
| `generador.webp` | 1600×600 | /generador/ | 21 KB |
| `bolsa.webp` | 1600×600 | /bolsa-acumulada/ | 38 KB |

最大 65 KB，全部低于 120 KB 上限。合计 424 KB。

### 后处理命令（可复现）

```bash
cd sites/lottery/assets/img
for f in *.jpg; do
  base="${f%.jpg}"
  if [ "$base" = "hero-home" ]; then W=1600; H=900; else W=1600; H=600; fi
  convert "$f" -resize "${W}x" -gravity center -crop "${W}x${H}+0+0" +repage -quality 82 "$base.webp"
done
```

### 渲染规则

- 所有 `<img>` 带 `width` / `height`（防 CLS）+ 西语 `alt`
- 首屏 Hero `loading="eager" fetchpriority="high"`，其余 `loading="lazy" decoding="async"`
- 构建时检查文件是否存在：**不存在就不渲染这个 `<img>`**，绝不产出 404
- `og:image` 指向 1600px 的图，`twitter:card` 用 `summary_large_image`

---

## 3. 构建

```bash
MX_DOMAIN_LOTERIA="tudominio.mx" python3 sites/lottery/build.py
```

- 域名只在这一处替换，重建后 canonical / og:url / sitemap / robots 全站一致，占位符残留 0
- `MX_NOINDEX=1` 时输出 `noindex, nofollow` + `robots.txt: Disallow: /`（临时预览站用）
- 构建耗时 ~3 秒（2,288 页）；`dist/` 64 MB

验收：

```bash
python3 tools/validate.py        # §7.2 十条（两站一起）
python3 tools/validate_deep.py   # 本次深化的 P0/P1 全部条目
```

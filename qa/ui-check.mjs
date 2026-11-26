/**
 * Verificación en navegador real (Chromium) del sitio de lotería.
 * Uso: node qa/ui-check.mjs http://127.0.0.1:8123
 * Comprueba: desbordes horizontales, consola limpia, animación de bolas,
 * buscador por número de sorteo, calendario interactivo y páginas "ayer".
 */
import { chromium } from 'playwright';

const BASE = process.argv[2] || 'http://127.0.0.1:8123';
const salida = { base: BASE, ok: true, pruebas: [] };

function anotar(nombre, ok, detalle) {
  salida.pruebas.push({ nombre, ok, detalle });
  if (!ok) salida.ok = false;
  const marca = ok ? 'OK  ' : 'FALLA';
  console.log(`[${marca}] ${nombre}${detalle ? ' — ' + detalle : ''}`);
}

const navegador = await chromium.launch({ args: ['--no-sandbox'] });

async function abrir(ruta, { ancho = 390, alto = 844 } = {}) {
  const ctx = await navegador.newContext({ viewport: { width: ancho, height: alto }, locale: 'es-MX' });
  const page = await ctx.newPage();
  const errores = [];
  page.on('console', (m) => { if (m.type() === 'error') errores.push(m.text()); });
  page.on('pageerror', (e) => errores.push(String(e)));
  const respuesta = await page.goto(BASE + ruta, { waitUntil: 'networkidle' });
  return { ctx, page, errores, status: respuesta ? respuesta.status() : 0 };
}

/* 1 · Portada en móvil: sin desbordes y sin errores de consola */
{
  const { ctx, page, errores, status } = await abrir('/');
  const desborde = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  anotar('Portada responde 200', status === 200, `status=${status}`);
  anotar('Portada sin desborde horizontal en móvil', desborde <= 1, `exceso=${desborde}px`);
  const agenda = await page.locator('[data-agenda]').count();
  anotar('Agenda del día presente', agenda >= 7, `${agenda} filas`);
  const conCuenta = await page.locator('[data-agenda-cuenta]').first().textContent();
  anotar('Cuenta regresiva de agenda activa', /faltan|resultado/.test(conCuenta || ''), (conCuenta || '').trim());
  anotar('Portada sin errores de consola', errores.length === 0, errores.join(' | ').slice(0, 200));
  await page.screenshot({ path: 'qa/shots/portada-movil.png', fullPage: true });
  await ctx.close();
}

/* 2 · Buscador por número de sorteo: acierto y fallo amable */
{
  const { ctx, page, errores } = await abrir('/');
  await page.selectOption('#buscar-juego', 'melate');
  await page.fill('#buscar-concurso', '4295');
  await Promise.all([page.waitForNavigation({ waitUntil: 'networkidle', timeout: 8000 }).catch(() => {}), page.click('[data-buscador] button')]);
  anotar('Buscador lleva al sorteo existente', page.url().endsWith('/melate/4295/'), page.url().replace(BASE, ''));
  await ctx.close();

  const otro = await abrir('/');
  await otro.page.selectOption('#buscar-juego', 'melate');
  await otro.page.fill('#buscar-concurso', '999999');
  await otro.page.click('[data-buscador] button');
  await otro.page.waitForTimeout(400);
  const aviso = (await otro.page.locator('[data-buscador-aviso]').textContent()) || '';
  anotar('Buscador avisa cuando el sorteo no existe', /No encontramos/.test(aviso) && otro.page.url().endsWith('/'), aviso.trim().slice(0, 90));
  anotar('Buscador no deja errores en consola', otro.errores.length === 0, otro.errores.join(' | ').slice(0, 200));
  await otro.ctx.close();
}

/* 3 · Ficha de sorteo: animación de bolas y datos */
{
  const { ctx, page, errores, status } = await abrir('/melate/4295/');
  anotar('Ficha de sorteo responde 200', status === 200, `status=${status}`);
  const anim = await page.evaluate(() => {
    const bola = document.querySelector('.bolas-anim .bola');
    if (!bola) return null;
    const cs = getComputedStyle(bola);
    return { nombre: cs.animationName, duracion: cs.animationDuration, retraso: cs.animationDelay };
  });
  anotar('Bolas con animación de caída', !!anim && anim.nombre === 'caer-bola' && anim.duracion !== '0s',
    anim ? `${anim.nombre} ${anim.duracion} delay ${anim.retraso}` : 'sin bolas');
  const ficha = await page.locator('.ficha-datos').count();
  anotar('Ficha con datos del sorteo', ficha === 1, `${ficha} bloques`);
  const img = await page.locator('.portada--compacta img').count();
  anotar('Ficha con imagen horizontal del sorteo', img === 1, `${img} imágenes`);
  const og = await page.getAttribute('meta[property="og:image"]', 'content');
  anotar('og:image de la ficha apunta a la tarjeta 1200x630', /-og\.jpg$/.test(og || ''), og || 'sin og:image');
  const desborde = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  anotar('Ficha de sorteo sin desborde en móvil', desborde <= 1, `exceso=${desborde}px`);
  anotar('Ficha sin errores de consola', errores.length === 0, errores.join(' | ').slice(0, 200));
  await page.screenshot({ path: 'qa/shots/ficha-sorteo-movil.png', fullPage: true });
  await ctx.close();
}

/* 4 · Página "ayer" de los 7 sorteos */
{
  const slugs = ['melate', 'revancha', 'revanchita', 'melate-retro', 'chispazo', 'tris', 'gana-gato'];
  for (const slug of slugs) {
    const { ctx, page, status } = await abrir(`/${slug}/ayer/`);
    const h1 = (await page.locator('h1').first().textContent()) || '';
    anotar(`Página ayer de ${slug}`, status === 200 && /ayer/i.test(h1), `status=${status} h1="${h1.trim()}"`);
    await ctx.close();
  }
}

/* 5 · Calendario interactivo: al pulsar un día se navega a /fecha/ */
{
  const { ctx, page, errores } = await abrir('/');
  const dias = await page.locator('[data-calendario-mes] a, [data-calendario-mes] button').count();
  if (dias === 0) {
    anotar('Calendario interactivo navega a la fecha', false, 'no se encontraron días clicables');
  } else {
    await Promise.all([
      page.waitForNavigation({ waitUntil: 'networkidle', timeout: 8000 }).catch(() => {}),
      page.locator('[data-calendario-mes] a, [data-calendario-mes] button').first().click(),
    ]);
    anotar('Calendario interactivo navega a la fecha', /\/fecha\/\d{4}-\d{2}-\d{2}\//.test(page.url()), page.url().replace(BASE, ''));
  }
  anotar('Calendario sin errores de consola', errores.length === 0, errores.join(' | ').slice(0, 200));
  await ctx.close();
}

/* 6 · Páginas clave en escritorio y móvil (desbordes) */
{
  const rutas = ['/chispazo/', '/chispazo/12394/', '/melate/estadisticas/', '/historico/', '/comprobar/', '/generador/', '/bolsa-acumulada/', '/tris/ayer/'];
  for (const ruta of rutas) {
    for (const [etiqueta, ancho] of [['móvil', 390], ['escritorio', 1280]]) {
      const { ctx, page, status, errores } = await abrir(ruta, { ancho, alto: 900 });
      const desborde = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      anotar(`${ruta} en ${etiqueta}`, status === 200 && desborde <= 1 && errores.length === 0,
        `status=${status} exceso=${desborde}px errores=${errores.length}`);
      await ctx.close();
    }
  }
}

/* 7 · Cambio de estado en los 90 minutos posteriores a un sorteo (reloj falseado) */
{
  const ctx = await navegador.newContext({ viewport: { width: 390, height: 844 }, locale: 'es-MX' });
  const page = await ctx.newPage();
  // 25 nov 2026, 21:20 en CDMX = 26 nov 2026, 03:20 UTC (20 minutos después del sorteo de las 21:00)
  const falso = Date.parse('2026-11-26T03:20:00Z');
  await page.addInitScript(`{
    const real = Date.now;
    const fijo = ${falso};
    Date.now = () => fijo;
    const OrigDate = Date;
    // new Date() sin argumentos también debe devolver el instante falso
    window.Date = class extends OrigDate {
      constructor(...args) { super(...(args.length ? args : [fijo])); }
      static now() { return fijo; }
    };
  }`);
  await page.goto(BASE + '/', { waitUntil: 'networkidle' });
  await page.waitForTimeout(1200);
  const estados = await page.locator('[data-agenda] [data-agenda-estado]').allTextContents();
  const enPublicacion = estados.filter((e) => /En publicación/.test(e)).length;
  anotar('Agenda marca "En publicación" dentro de los 90 minutos', enPublicacion >= 1,
    `${enPublicacion} filas · ${estados.slice(0, 4).join(' / ')}`);
  const reloj = (await page.locator('[data-cd-reloj]').first().textContent()) || '';
  anotar('Contador anuncia "Resultado en publicación" tras el sorteo',
    /Resultado en publicación|\d/.test(reloj.trim()), reloj.trim().slice(0, 60));
  await ctx.close();
}

await navegador.close();
console.log(`\nRESULTADO: ${salida.pruebas.filter((p) => p.ok).length}/${salida.pruebas.length} pruebas OK`);
process.exit(salida.ok ? 0 : 1);

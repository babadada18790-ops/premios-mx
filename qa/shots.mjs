import { chromium } from 'playwright';
const BASE = process.argv[2] || 'http://127.0.0.1:8123';
const b = await chromium.launch({ args: ['--no-sandbox'] });
const trabajos = [
  ['portada-escritorio.png', '/', 1280, 900],
  ['portada-movil-completa.png', '/', 390, 844],
  ['ficha-sorteo-escritorio.png', '/melate/4295/', 1280, 900],
  ['ayer-chispazo-movil.png', '/chispazo/ayer/', 390, 844],
  ['agenda-movil.png', '/', 390, 844],
  ['tradicionales.png', '/sorteo-mayor/', 1280, 900],
];
for (const [nombre, ruta, ancho, alto] of trabajos) {
  const ctx = await b.newContext({ viewport: { width: ancho, height: alto }, locale: 'es-MX' });
  const p = await ctx.newPage();
  await p.goto(BASE + ruta, { waitUntil: 'networkidle' });
  await p.waitForTimeout(900);
  await p.screenshot({ path: 'qa/shots/' + nombre, fullPage: true });
  console.log('ok', nombre);
  await ctx.close();
}
await b.close();

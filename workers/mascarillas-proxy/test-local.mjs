/**
 * Prueba local del Worker (misma lógica, ejecutada con Node 22).
 * No sustituye la prueba en Cloudflare: desde esta máquina *.gob.mx está
 * bloqueado, así que aquí se valida el enrutado y el formato de respuesta.
 *
 *   node test-local.mjs
 */
import worker from './src/index.js';

const casos = [
  '/',
  '/probe?host=www.loterianacional.gob.mx',
  '/doc?path=/Mascarillas/Mascarillas',
  '/pdfs?path=/Mascarillas/Mascarillas',
  '/probe?host=ejemplo.com',
  '/doc?path=/Mascarillas/Mascarillas&full=1',
];

for (const ruta of casos) {
  const resp = await worker.fetch(new Request('https://worker.local' + ruta));
  const cuerpo = await resp.json();
  if (cuerpo.cuerpo) cuerpo.cuerpo = `<${cuerpo.cuerpo.length} caracteres>`;
  console.log(`\n### ${ruta} → HTTP ${resp.status}`);
  console.log(JSON.stringify(cuerpo, null, 1).slice(0, 700));
}

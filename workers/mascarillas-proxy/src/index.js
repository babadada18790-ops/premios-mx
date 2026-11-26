/**
 * Premios MX · puente hacia el sitio oficial (Cloudflare Worker)
 *
 * El colector no puede alcanzar *.gob.mx desde la máquina de construcción.
 * Este Worker hace la petición desde la red de Cloudflare y devuelve el
 * resultado en JSON (sin reescribir el HTML), para que el colector pueda
 * leer las Mascarillas oficiales cuando el Worker tenga salida.
 *
 * Rutas
 *   GET /                       → salud + hosts permitidos
 *   GET /probe?host=...         → estado HTTP de un host oficial
 *   GET /doc?path=/Mascarillas/Mascarillas
 *                               → estado + tipo + tamaño del documento
 *   GET /doc?path=...&full=1    → además devuelve el cuerpo (texto)
 *   GET /pdfs?path=/Mascarillas/Mascarillas
 *                               → lista de enlaces .pdf encontrados
 *   GET /pdf?path=...           → devuelve el PDF tal cual (application/pdf)
 *
 * Seguridad: solo hosts de la lista blanca (nada de proxy abierto) y solo GET.
 * Sin secretos: el Worker no guarda credenciales de nadie.
 */

const HOSTS = [
  'www.loterianacional.gob.mx',
  'loterianacional.gob.mx',
  'www.pronosticos.gob.mx',
  'pronosticos.gob.mx',
  'comercializadores.pronosticos.gob.mx',
  'comercializadores.loterianacional.gob.mx',
];

const CORS = {
  'access-control-allow-origin': '*',
  'access-control-allow-methods': 'GET,OPTIONS',
  'access-control-allow-headers': 'content-type',
};

function json(datos, status = 200) {
  return new Response(JSON.stringify(datos, null, 2), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', ...CORS },
  });
}

function normalizar(ruta) {
  const limpia = (ruta || '/').trim();
  return limpia.startsWith('/') ? limpia : '/' + limpia;
}

async function pedir(host, ruta) {
  if (!HOSTS.includes(host)) {
    return { ok: false, error: 'host_no_permitido', host };
  }
  const url = `https://${host}${normalizar(ruta)}`;
  const inicio = Date.now();
  try {
    const resp = await fetch(url, {
      method: 'GET',
      redirect: 'follow',
      headers: {
        'user-agent': 'PremiosMXBot/1.0 (+https://premiosmx.com)',
        'accept-language': 'es-MX,es;q=0.9',
      },
      cf: { cacheTtl: 0 },
    });
    const texto = await resp.text();
    return {
      ok: resp.ok,
      host,
      ruta,
      url,
      status: resp.status,
      tipo: resp.headers.get('content-type') || '',
      bytes: texto.length,
      ms: Date.now() - inicio,
      cuerpo: texto,
    };
  } catch (error) {
    return { ok: false, host, ruta, url, error: String(error), ms: Date.now() - inicio };
  }
}

export default {
  async fetch(request) {
    if (request.method === 'OPTIONS') return new Response(null, { headers: CORS });
    if (request.method !== 'GET') return json({ error: 'solo_get' }, 405);

    const url = new URL(request.url);

    if (url.pathname === '/' || url.pathname === '') {
      return json({
        servicio: 'premiosmx-oficial',
        version: 1,
        hosts: HOSTS,
        rutas: ['/probe?host=', '/doc?path=', '/pdfs?path='],
      });
    }

    if (url.pathname === '/probe') {
      const host = url.searchParams.get('host') || HOSTS[0];
      const r = await pedir(host, url.searchParams.get('path') || '/');
      return json({ ...r, cuerpo: undefined });
    }

    if (url.pathname === '/doc') {
      const host = url.searchParams.get('host') || HOSTS[0];
      const ruta = url.searchParams.get('path') || '/Mascarillas/Mascarillas';
      const r = await pedir(host, ruta);
      if (url.searchParams.get('full') === '1') return json(r);
      return json({ ...r, cuerpo: undefined });
    }

    if (url.pathname === '/pdf') {
      const host = url.searchParams.get('host') || 'www.pronosticos.gob.mx';
      const ruta = url.searchParams.get('path') || '/Mascarillas/Mascarillas';
      if (!HOSTS.includes(host)) return json({ ok: false, error: 'host_no_permitido', host }, 403);
      const destino = `https://${host}${normalizar(ruta)}`;
      try {
        const resp = await fetch(destino, {
          headers: { 'user-agent': 'PremiosMXBot/1.0 (+https://premiosmx.com)' },
          cf: { cacheTtl: 0 },
        });
        const tipo = resp.headers.get('content-type') || '';
        if (!resp.ok) return json({ ok: false, status: resp.status, tipo, url: destino }, 502);
        if (!/pdf/i.test(tipo)) {
          return json({ ok: false, status: resp.status, tipo, url: destino, error: 'no_es_pdf' }, 415);
        }
        return new Response(resp.body, {
          status: 200,
          headers: { 'content-type': 'application/pdf', 'cache-control': 'no-store', ...CORS },
        });
      } catch (error) {
        return json({ ok: false, error: String(error), url: destino }, 502);
      }
    }

    if (url.pathname === '/pdfs') {
      const host = url.searchParams.get('host') || HOSTS[0];
      const ruta = url.searchParams.get('path') || '/Mascarillas/Mascarillas';
      const r = await pedir(host, ruta);
      if (!r.cuerpo) return json({ ok: false, host, ruta, status: r.status, error: r.error || 'sin_cuerpo' });
      const pdfs = [];
      const re = /href="([^"]+\.pdf(?:\?[^"]*)?)"/gi;
      let m;
      while ((m = re.exec(r.cuerpo)) !== null) {
        const href = m[1];
        pdfs.push(href.startsWith('http') ? href : `https://${host}${href.startsWith('/') ? '' : '/'}${href}`);
      }
      return json({ ok: true, host, ruta, status: r.status, encontrados: pdfs.length, pdfs: pdfs.slice(0, 60) });
    }

    return json({ error: 'ruta_desconocida' }, 404);
  },
};

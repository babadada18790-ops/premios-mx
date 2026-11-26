/* Premios MX — script único del sitio.
   Todo se ejecuta en el navegador: no hay peticiones a ningún servidor.
   Módulos: cuenta regresiva, compartir, gráficos en canvas, comprobador,
   generador aleatorio y calendario. */

(function () {
  'use strict';

  var MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio',
    'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
  var DIAS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'];
  var OFFSET_CDMX = -6; // México centro, sin horario de verano desde 2022

  function leerJSON(id) {
    var nodo = document.getElementById(id);
    if (!nodo) return null;
    try { return JSON.parse(nodo.textContent); } catch (e) { return null; }
  }

  /* Igual que leerJSON, pero si el bloque llega vacío pide el archivo indicado en
     data-src. El índice de concursos y el de fechas ya no viajan dentro del HTML
     (eran 120 KB de la portada): se descargan solo cuando hacen falta. */
  function cargarJSON(id) {
    var nodo = document.getElementById(id);
    if (!nodo) return Promise.resolve(null);
    var texto = (nodo.textContent || '').trim();
    if (texto) {
      try { return Promise.resolve(JSON.parse(texto)); } catch (e) { return Promise.resolve(null); }
    }
    var src = nodo.getAttribute('data-src');
    if (!src || typeof fetch !== 'function') return Promise.resolve(null);
    if (!nodo.datosCargados) {
      nodo.datosCargados = fetch(src, { credentials: 'same-origin' })
        .then(function (r) { return r.ok ? r.json() : null; })
        .catch(function () { return null; });
    }
    return nodo.datosCargados;
  }

  function dosDigitos(n) { return (n < 10 ? '0' : '') + n; }

  /* ------------------------------------------------------------------ */
  /* Cuenta regresiva                                                     */
  /* ------------------------------------------------------------------ */

  function fechaCDMX(ms) {
    var d = new Date(ms + OFFSET_CDMX * 3600000);
    return {
      y: d.getUTCFullYear(), m: d.getUTCMonth(), d: d.getUTCDate(),
      dia: (d.getUTCDay() + 6) % 7, hh: d.getUTCHours(), mm: d.getUTCMinutes()
    };
  }

  var CALENDARIO = null;
  function calendario() {
    if (!CALENDARIO) CALENDARIO = leerJSON('datos-horarios') || {};
    return CALENDARIO;
  }

  function eventos(juego, desdeMs, limiteDias) {
    var mapa = calendario();
    var claves = juego === '_todos' ? Object.keys(mapa) : [juego];
    var salida = [];
    var base = fechaCDMX(desdeMs);
    for (var salto = 0; salto <= limiteDias; salto++) {
      var dia = new Date(Date.UTC(base.y, base.m, base.d + salto));
      var diaPy = (dia.getUTCDay() + 6) % 7;
      for (var k = 0; k < claves.length; k++) {
        var campos = mapa[claves[k]] || [];
        for (var i = 0; i < campos.length; i++) {
          var c = campos[i];
          if (c.d.indexOf(diaPy) === -1) continue;
          var partes = c.h.split(':');
          var t = Date.UTC(base.y, base.m, base.d + salto,
            parseInt(partes[0], 10) - OFFSET_CDMX, parseInt(partes[1], 10), 0);
          var diaCal = new Date(Date.UTC(base.y, base.m, base.d + salto));
          salida.push({
            t: t, etiqueta: c.e, hora: c.h, juego: claves[k],
            f: diaCal.getUTCFullYear() + '-' + dosDigitos(diaCal.getUTCMonth() + 1) +
               '-' + dosDigitos(diaCal.getUTCDate())
          });
        }
      }
    }
    salida.sort(function (a, b) { return a.t - b.t; });
    return salida;
  }

  function textoRestante(ms) {
    if (ms <= 0) return '';
    var s = Math.floor(ms / 1000);
    var d = Math.floor(s / 86400); s -= d * 86400;
    var h = Math.floor(s / 3600); s -= h * 3600;
    var m = Math.floor(s / 60); s -= m * 60;
    var partes = [];
    if (d) partes.push(d + (d === 1 ? ' día' : ' días'));
    partes.push(dosDigitos(h) + ' h');
    partes.push(dosDigitos(m) + ' min');
    partes.push(dosDigitos(s) + ' s');
    return partes.join(' ');
  }

  function iniciarContadores() {
    var cajas = document.querySelectorAll('[data-contador]');
    if (!cajas.length) return;
    var ahora = Date.now();
    var lista = [];

    Array.prototype.forEach.call(cajas, function (caja) {
      var juego = caja.getAttribute('data-contador');
      var futuros = eventos(juego, ahora, 9).filter(function (e) { return e.t > ahora; });
      var pasados = eventos(juego, ahora - 1000, 0).filter(function (e) { return e.t <= ahora; });
      var ultimo = pasados.length ? pasados[pasados.length - 1] : null;
      lista.push({
        caja: caja,
        juego: juego,
        proximo: futuros.length ? futuros[0] : null,
        ultimo: ultimo
      });
    });

    // Fecha del último resultado que ya está impreso en esta página. Si el sorteo
    // que acaba de terminar es ese mismo, no tiene sentido decir "en publicación".
    var resultadoEnPagina = document.body.getAttribute('data-resultado') || '';

    function pintar() {
      var t = Date.now();
      lista.forEach(function (item) {
        var reloj = item.caja.querySelector('[data-cd-reloj]');
        var nota = item.caja.querySelector('[data-cd-nota]');
        if (!reloj) return;

        // Justo después de un sorteo: se anuncia la publicación del resultado.
        if (item.ultimo && t - item.ultimo.t < 90 * 60000) {
          var f = fechaCDMX(item.ultimo.t);
          var slug = (item.ultimo.juego || item.juego || '').replace(/_/g, '-');
          var destino = item.juego === '_todos'
            ? '/' + slug + '/hoy/'      // desde el inicio no se sabe qué juego toca: se va a su página de hoy
            : '/' + slug + '/';
          var minutos = Math.max(1, Math.round((t - item.ultimo.t) / 60000));
          var yaEnPagina = resultadoEnPagina && item.ultimo.f &&
            item.ultimo.f <= resultadoEnPagina;

          if (yaEnPagina) {
            reloj.textContent = 'Resultado publicado';
            reloj.className = 'contador-reloj fin';
            if (nota) {
              nota.innerHTML = 'El sorteo de las ' + item.ultimo.hora + ' h terminó hace ' +
                minutos + ' min y la combinación ya está en esta página · ' +
                '<a href="' + destino + '">ver el detalle</a>';
            }
            return;
          }

          reloj.textContent = 'Resultado en publicación';
          reloj.className = 'contador-reloj fin';
          if (nota) {
            nota.innerHTML = 'El sorteo de las ' + item.ultimo.hora + ' h terminó hace ' +
              minutos + ' min · ' +
              '<a href="' + destino + '">ver el resultado más reciente</a>';
          }
          return;
        }

        if (!item.proximo) return;
        var restante = item.proximo.t - t;
        var f2 = fechaCDMX(item.proximo.t);
        reloj.textContent = textoRestante(restante);
        reloj.className = 'contador-reloj';
        if (nota) {
          nota.innerHTML = item.proximo.etiqueta + ' · ' + DIAS[f2.dia] + ' ' + f2.d + ' de ' +
            MESES[f2.m] + ' a las ' + item.proximo.hora + ' h (CDMX)';
        }
      });
    }

    pintar();
    setInterval(pintar, 1000);
  }

  /* ------------------------------------------------------------------ */
  /* Compartir en WhatsApp y copiar enlace                                */
  /* ------------------------------------------------------------------ */

  function iniciarCompartir() {
    var cajas = document.querySelectorAll('[data-compartir]');
    Array.prototype.forEach.call(cajas, function (caja) {
      var texto = caja.getAttribute('data-texto') || document.title;
      var url = caja.getAttribute('data-url') || location.href;
      var wa = caja.querySelector('[data-accion="whatsapp"]');
      var copiar = caja.querySelector('[data-accion="copiar"]');
      var aviso = caja.querySelector('.compartir-aviso');

      if (wa && !wa.getAttribute('href')) {
        wa.addEventListener('click', function (evento) {
          evento.preventDefault();
          location.href = 'https://wa.me/?text=' + encodeURIComponent(texto + ' ' + url);
        });
      }
      if (copiar) {
        copiar.addEventListener('click', function () {
          var hecho = function () {
            if (aviso) {
              aviso.textContent = 'Enlace copiado';
              setTimeout(function () { aviso.textContent = ''; }, 2600);
            }
          };
          if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(url).then(hecho, function () { respaldo(); });
          } else {
            respaldo();
          }
          function respaldo() {
            var campo = document.createElement('textarea');
            campo.value = url;
            campo.setAttribute('readonly', '');
            campo.style.position = 'absolute';
            campo.style.left = '-9999px';
            document.body.appendChild(campo);
            campo.select();
            try { document.execCommand('copy'); hecho(); } catch (e) { /* sin soporte */ }
            document.body.removeChild(campo);
          }
        });
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* Gráficos dibujados a mano (sin librerías)                            */
  /* ------------------------------------------------------------------ */

  var COLOR_VERDE = '#0a7d4f';
  var COLOR_ORO = '#b8860b';
  var COLOR_LINEA = '#dfe6e0';
  var COLOR_TEXTO = '#3c5a49';

  function preparar(canvas, altoCss) {
    var anchoCss = canvas.clientWidth || canvas.parentNode.clientWidth || 600;
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(anchoCss * dpr);
    canvas.height = Math.round(altoCss * dpr);
    canvas.style.height = altoCss + 'px';
    var ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, anchoCss, altoCss);
    ctx.font = '11px system-ui, sans-serif';
    return { ctx: ctx, ancho: anchoCss, alto: altoCss };
  }

  function ejes(ctx, ancho, alto, margen, max, sufijo) {
    ctx.strokeStyle = COLOR_LINEA;
    ctx.lineWidth = 1;
    for (var i = 0; i <= 4; i++) {
      var y = margen.t + (alto - margen.t - margen.b) * (i / 4);
      ctx.beginPath();
      ctx.moveTo(margen.l, y);
      ctx.lineTo(ancho - margen.r, y);
      ctx.stroke();
      ctx.fillStyle = COLOR_TEXTO;
      ctx.textAlign = 'right';
      ctx.textBaseline = 'middle';
      var valor = Math.round(max * (1 - i / 4));
      ctx.fillText(String(valor) + (sufijo || ''), margen.l - 6, y);
    }
  }

  function dibujarBarras(canvas, datos, alto) {
    var p = preparar(canvas, alto);
    var ctx = p.ctx, ancho = p.ancho, h = p.alto;
    var margen = { t: 12, r: 8, b: 34, l: 38 };
    var max = Math.max.apply(null, datos.map(function (d) { return d.valor; }));
    if (!max) return;
    ejes(ctx, ancho, h, margen, max, '');
    var areaAncho = ancho - margen.l - margen.r;
    var paso = areaAncho / datos.length;
    var anchoBarra = Math.max(2, paso - Math.min(6, paso * 0.3));
    var etiquetas = datos.length <= 12 ? datos.length : Math.ceil(datos.length / 10);

    datos.forEach(function (d, i) {
      var x = margen.l + paso * i + (paso - anchoBarra) / 2;
      var altura = (d.valor / max) * (h - margen.t - margen.b);
      var y = h - margen.b - altura;
      var grad = ctx.createLinearGradient(0, y, 0, h - margen.b);
      grad.addColorStop(0, COLOR_VERDE);
      grad.addColorStop(1, '#7fc7a6');
      ctx.fillStyle = grad;
      ctx.fillRect(x, y, anchoBarra, altura);

      if (i % etiquetas === 0) {
        ctx.fillStyle = COLOR_TEXTO;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'top';
        ctx.fillText(d.etiqueta, margen.l + paso * i + paso / 2, h - margen.b + 8);
      }
    });
  }

  function dibujarLinea(canvas, datos, alto) {
    var p = preparar(canvas, alto);
    var ctx = p.ctx, ancho = p.ancho, h = p.alto;
    var margen = { t: 14, r: 10, b: 34, l: 40 };
    var valores = datos.map(function (d) { return d.valor; });
    var max = Math.max.apply(null, valores);
    var min = Math.min.apply(null, valores);
    if (max === min) { max = min + 1; }
    ejes(ctx, ancho, h, margen, max, '');
    var areaAncho = ancho - margen.l - margen.r;
    var paso = datos.length > 1 ? areaAncho / (datos.length - 1) : 0;

    function punto(i) {
      return {
        x: margen.l + paso * i,
        y: h - margen.b - ((valores[i] - 0) / max) * (h - margen.t - margen.b)
      };
    }

    ctx.beginPath();
    ctx.moveTo(punto(0).x, h - margen.b);
    datos.forEach(function (_, i) { var pt = punto(i); ctx.lineTo(pt.x, pt.y); });
    ctx.lineTo(punto(datos.length - 1).x, h - margen.b);
    ctx.closePath();
    var relleno = ctx.createLinearGradient(0, margen.t, 0, h - margen.b);
    relleno.addColorStop(0, 'rgba(10,125,79,.22)');
    relleno.addColorStop(1, 'rgba(10,125,79,0)');
    ctx.fillStyle = relleno;
    ctx.fill();

    ctx.beginPath();
    datos.forEach(function (_, i) {
      var pt = punto(i);
      if (i === 0) ctx.moveTo(pt.x, pt.y); else ctx.lineTo(pt.x, pt.y);
    });
    ctx.strokeStyle = COLOR_VERDE;
    ctx.lineWidth = 2;
    ctx.lineJoin = 'round';
    ctx.stroke();

    ctx.fillStyle = COLOR_VERDE;
    datos.forEach(function (_, i) {
      var pt = punto(i);
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, 2.6, 0, Math.PI * 2);
      ctx.fill();
    });

    // mínimo y máximo marcados con texto
    ctx.fillStyle = COLOR_TEXTO;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'top';
    ctx.fillText('máx ' + max, margen.l, 0);
    ctx.fillText('mín ' + min, margen.l + 60, 0);

    var saltos = Math.ceil(datos.length / 6);
    datos.forEach(function (d, i) {
      if (i % saltos !== 0 && i !== datos.length - 1) return;
      ctx.fillStyle = COLOR_TEXTO;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'top';
      ctx.fillText(d.etiqueta.replace('#', ''), margen.l + paso * i, h - margen.b + 8);
    });
  }

  function iniciarGraficos() {
    var lienzos = document.querySelectorAll('canvas[data-grafico]');
    Array.prototype.forEach.call(lienzos, function (canvas) {
      var conf;
      try { conf = JSON.parse(canvas.getAttribute('data-grafico')); } catch (e) { return; }
      if (!conf || !conf.datos || !conf.datos.length) return;
      var alto = conf.alto || 220;
      var dibujar = function () {
        if (conf.tipo === 'linea') dibujarLinea(canvas, conf.datos, alto);
        else dibujarBarras(canvas, conf.datos, alto);
      };
      dibujar();
      var pendiente;
      window.addEventListener('resize', function () {
        clearTimeout(pendiente);
        pendiente = setTimeout(dibujar, 180);
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* Comprobador de boleto                                               */
  /* ------------------------------------------------------------------ */

  var REGLAS = {
    melate: { bolas: 6, min: 1, max: 56, adicional: true, repetir: false },
    revancha: { bolas: 6, min: 1, max: 56, adicional: false, repetir: false },
    revanchita: { bolas: 6, min: 1, max: 56, adicional: false, repetir: false },
    melate_retro: { bolas: 6, min: 1, max: 39, adicional: true, repetir: false },
    chispazo: { bolas: 5, min: 1, max: 28, adicional: false, repetir: false },
    tris: { bolas: 5, min: 0, max: 9, adicional: false, repetir: true },
    gana_gato: { bolas: 8, min: 1, max: 5, adicional: false, repetir: true }
  };

  function iniciarComprobador() {
    var form = document.getElementById('formulario-comprobar');
    if (!form) return;
    var sorteos = leerJSON('datos-sorteos') || {};
    var salida = document.getElementById('resultado');
    var selector = document.getElementById('juego');
    var campos = Array.prototype.slice.call(form.querySelectorAll('input[name="n"]'));
    var CLAVE = 'smx-numeros-';

    function agrupar(numeros) {
      return numeros.slice().sort(function (a, b) { return a - b; }).join('-');
    }

    function cargar() {
      var juego = selector.value;
      var guardado = null;
      try { guardado = JSON.parse(localStorage.getItem(CLAVE + juego) || 'null'); } catch (e) {}
      var regla = REGLAS[juego];
      campos.forEach(function (campo, i) {
        campo.disabled = i >= regla.bolas;
        campo.value = (guardado && guardado[i] != null) ? guardado[i] : '';
        campo.max = regla.max;
      });
    }

    function guardar() {
      var valores = campos.filter(function (c) { return !c.disabled; })
        .map(function (c) { return c.value.trim(); })
        .filter(function (v) { return v !== ''; });
      try { localStorage.setItem(CLAVE + selector.value, JSON.stringify(valores)); } catch (e) {}
    }

    selector.addEventListener('change', function () {
      cargar();
      salida.innerHTML = '';
    });
    campos.forEach(function (c) { c.addEventListener('input', guardar); });

    form.addEventListener('submit', function (evento) {
      evento.preventDefault();
      var juego = selector.value;
      var regla = REGLAS[juego];
      var historial = sorteos[juego] || [];
      var mios = campos.filter(function (c) { return !c.disabled; })
        .map(function (c) { return c.value.trim() === '' ? null : parseInt(c.value, 10); })
        .filter(function (v) { return v !== null && !isNaN(v); });

      if (mios.length < regla.bolas) {
        salida.innerHTML = '<div class="resultado-caja">Escribe los ' + regla.bolas +
          ' números de tu boleto para comparar.</div>';
        return;
      }
      if (!historial.length) {
        salida.innerHTML = '<div class="resultado-caja">Todavía no hay sorteos cargados para este juego.</div>';
        return;
      }

      var filas = historial.map(function (s) {
        var aciertos = mios.filter(function (n) { return s.numeros.indexOf(n) !== -1; }).length;
        var extra = s.adicional !== null && s.adicional !== undefined &&
          mios.indexOf(s.adicional) !== -1;
        return { s: s, aciertos: aciertos, extra: extra };
      });

      var mejor = filas.reduce(function (a, b) { return b.aciertos > a.aciertos ? b : a; });
      var conAlgo = filas.filter(function (f) { return f.aciertos > 0; }).slice(0, 6);
      var objetivo = agrupar(mios);
      var identicos = filas.filter(function (f) { return agrupar(f.s.numeros) === objetivo; });

      var html = '<div class="resultado-caja' + (mejor.aciertos ? ' resultado-ok' : '') + '">';
      html += '<strong>Mejor resultado en los últimos ' + historial.length + ' sorteos: ' +
        mejor.aciertos + ' acierto(s)</strong><br>';
      html += 'Sorteo ' + mejor.s.concurso + ' del ' + mejor.s.fecha +
        ' · combinación ' + mejor.s.numeros.join(' · ') +
        (mejor.s.adicional !== null && mejor.s.adicional !== undefined
          ? ' · adicional ' + mejor.s.adicional : '') + '<br>';
      if (mejor.extra) html += 'Tu boleto incluye además el número adicional.<br>';

      if (identicos.length) {
        html += '<strong>Esta combinación exacta aparece en el sorteo ' +
          identicos[0].s.concurso + ' (' + identicos[0].s.fecha + ').</strong><br>';
      } else {
        html += 'Esta combinación exacta no aparece en los últimos ' + historial.length +
          ' sorteos cargados.<br>';
      }

      if (conAlgo.length > 1) {
        html += '<ul class="resultado-lista">';
        conAlgo.forEach(function (f) {
          html += '<li>Sorteo <a href="/' + juego.replace(/_/g, '-') + '/' + f.s.concurso +
            '/">' + f.s.concurso + '</a> · ' + f.s.fecha + ' · ' + f.aciertos + ' acierto(s)</li>';
        });
        html += '</ul>';
      }

      html += '<p class="chico texto-tenue" style="margin:10px 0 0">Resultado informativo. La validación ' +
        'oficial se hace únicamente en un punto de venta autorizado.</p></div>';
      salida.innerHTML = html;
    });

    cargar();
  }

  /* ------------------------------------------------------------------ */
  /* Generador aleatorio                                                 */
  /* ------------------------------------------------------------------ */

  function iniciarGenerador() {
    var raiz = document.getElementById('generador');
    if (!raiz) return;
    var selector = document.getElementById('generador-juego');
    var salida = document.getElementById('generador-salida');
    var boton = document.getElementById('generador-accion');
    var copiar = document.getElementById('generador-copiar');
    var conAdicional = document.getElementById('generador-adicional');
    var estado = [];       // valores bloqueados por posición (null = libre)
    var ultimo = [];

    function azar(min, max) { return min + Math.floor(Math.random() * (max - min + 1)); }

    function generar() {
      var regla = REGLAS[selector.value];
      var valores = [];
      var usados = {};
      for (var i = 0; i < regla.bolas; i++) {
        if (estado[i] != null) {
          valores.push(estado[i]);
          usados[estado[i]] = true;
          continue;
        }
        var n, intentos = 0;
        do {
          n = azar(regla.min, regla.max);
          intentos++;
        } while (!regla.repetir && usados[n] && intentos < 200);
        usados[n] = true;
        valores.push(n);
      }
      ultimo = valores.slice();
      pintar(valores, regla);
    }

    function pintar(valores, regla) {
      salida.innerHTML = '';
      valores.forEach(function (n, i) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'bola bola-grande' + (estado[i] != null ? ' bola-gris' : '');
        b.textContent = n;
        b.setAttribute('aria-label', 'Número ' + n + (estado[i] != null
          ? ', bloqueado. Pulsa para desbloquear' : ', pulsa para bloquear'));
        b.addEventListener('click', function () {
          estado[i] = estado[i] != null ? null : valores[i];
          pintar(valores, regla);
        });
        salida.appendChild(b);
      });
      if (regla.adicional && conAdicional && conAdicional.checked) {
        var extra = document.createElement('span');
        extra.className = 'bola bola-grande bola-adicional';
        var usados = {};
        valores.forEach(function (v) { usados[v] = true; });
        var a;
        do { a = azar(regla.min, regla.max); } while (usados[a]);
        extra.textContent = a;
        extra.setAttribute('aria-label', 'Número adicional ' + a);
        extra.setAttribute('data-adicional', a);
        salida.appendChild(extra);
      }
      var nota = document.createElement('p');
      nota.className = 'chico texto-tenue';
      nota.style.flexBasis = '100%';
      nota.textContent = 'Pulsa una bola para fijarla y que no cambie al volver a generar.';
      salida.appendChild(nota);
    }

    function reiniciar() {
      estado = REGLAS[selector.value].bolas ? new Array(REGLAS[selector.value].bolas).fill(null) : [];
      generar();
    }

    selector.addEventListener('change', reiniciar);
    if (conAdicional) conAdicional.addEventListener('change', reiniciar);
    if (boton) boton.addEventListener('click', generar);
    if (copiar) {
      copiar.addEventListener('click', function () {
        var texto = ultimo.join(', ');
        var extra = salida.querySelector('[data-adicional]');
        if (extra) texto += ' + adicional ' + extra.getAttribute('data-adicional');
        var aviso = document.getElementById('generador-aviso');
        var hecho = function () {
          if (aviso) {
            aviso.textContent = 'Combinación copiada';
            setTimeout(function () { aviso.textContent = ''; }, 2600);
          }
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(texto).then(hecho, function () {});
        }
      });
    }
    reiniciar();
  }

  /* ------------------------------------------------------------------ */
  /* Calendario de fechas con resultados                                  */
  /* ------------------------------------------------------------------ */

  function iniciarCalendario() {
    var raiz = document.querySelector('[data-calendario]');
    if (!raiz) return;
    cargarJSON('datos-fechas').then(function (datos) {
      if (!datos) return;
      montarCalendario(raiz, datos);
    });
  }

  function montarCalendario(raiz, fechas) {
    var mapa = {};
    fechas.forEach(function (f) { mapa[f] = true; });
    var hoy = fechaCDMX(Date.now());
    var cursor = { y: hoy.y, m: hoy.m };

    var meses = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio',
      'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
    var dias = ['L', 'M', 'X', 'J', 'V', 'S', 'D'];

    function pintar() {
      var primero = new Date(Date.UTC(cursor.y, cursor.m, 1));
      var desplazamiento = (primero.getUTCDay() + 6) % 7;
      var totalDias = new Date(Date.UTC(cursor.y, cursor.m + 1, 0)).getUTCDate();
      var html = '<div class="calendario-mes">';
      html += '<span>' + dias.join('</span><span>') + '</span>';
      for (var i = 0; i < desplazamiento; i++) html += '<i class="sombra">.</i>';
      for (var d = 1; d <= totalDias; d++) {
        var iso = cursor.y + '-' + dosDigitos(cursor.m + 1) + '-' + dosDigitos(d);
        if (mapa[iso]) {
          var clase = (cursor.y === hoy.y && cursor.m === hoy.m && d === hoy.d) ? ' class="hoy"' : '';
          html += '<a href="/fecha/' + iso + '/"' + clase + '>' + d + '</a>';
        } else {
          html += '<i>' + d + '</i>';
        }
      }
      html += '</div>';
      raiz.querySelector('[data-calendario-mes]').innerHTML = html;
      raiz.querySelector('[data-calendario-titulo]').textContent =
        meses[cursor.m] + ' ' + cursor.y;
    }

    raiz.querySelector('[data-calendario-prev]').addEventListener('click', function () {
      cursor.m--; if (cursor.m < 0) { cursor.m = 11; cursor.y--; } pintar();
    });
    raiz.querySelector('[data-calendario-next]').addEventListener('click', function () {
      cursor.m++; if (cursor.m > 11) { cursor.m = 0; cursor.y++; } pintar();
    });
    pintar();
  }


  /* ------------------------------------------------------------------ */
  /* Agenda del día: cuenta regresiva por función de sorteo              */
  /* ------------------------------------------------------------------ */

  function iniciarAgenda() {
    var filas = document.querySelectorAll('[data-agenda]');
    if (!filas.length) return;

    var items = [];
    Array.prototype.forEach.call(filas, function (fila) {
      var estado = fila.querySelector('[data-agenda-estado]');
      var cuenta = fila.querySelector('[data-agenda-cuenta]');
      var iso = fila.getAttribute('data-agenda');
      if (!estado || !iso) return;
      var t = Date.parse(iso);
      if (isNaN(t)) return;
      items.push({ fila: fila, estado: estado, cuenta: cuenta, t: t });
    });
    if (!items.length) return;

    function pintar() {
      var ahora = Date.now();
      items.forEach(function (item) {
        if (item.t > ahora) {
          item.estado.textContent = 'Pendiente';
          item.estado.className = 'estado estado-pendiente';
          if (item.cuenta) item.cuenta.textContent = 'faltan ' + textoRestante(item.t - ahora);
        } else if (item.t > ahora - 90 * 60000) {
          item.estado.textContent = 'En publicación';
          item.estado.className = 'estado estado-abierto';
          if (item.cuenta) item.cuenta.textContent = 'resultado en revisión';
        } else {
          item.estado.textContent = 'Ya se sorteó';
          item.estado.className = 'estado estado-cerrado';
          if (item.cuenta) item.cuenta.textContent = '';
        }
      });
    }

    pintar();
    window.setInterval(pintar, 1000);
  }

  /* ------------------------------------------------------------------ */
  /* Buscador por número de sorteo                                       */
  /* ------------------------------------------------------------------ */

  function iniciarBuscador() {
    var formulario = document.querySelector('[data-buscador]');
    if (!formulario) return;
    var aviso = document.querySelector('[data-buscador-aviso]');
    function decir(texto, tipo) {
      if (!aviso) return;
      aviso.textContent = texto;
      aviso.className = 'buscador-aviso' + (tipo ? ' ' + tipo : '');
    }

    formulario.addEventListener('submit', function (evento) {
      evento.preventDefault();
      var slug = formulario.querySelector('[name="juego"]').value;
      var valor = (formulario.querySelector('[name="concurso"]').value || '').trim();
      if (!valor || !/^\d+$/.test(valor)) {
        decir('Escribe el número de sorteo solo con dígitos, por ejemplo 4295.', 'error');
        return;
      }
      cargarJSON('indice-sorteos').then(function (datos) {
        var indice = datos || {};
        // El select usa guiones (melate-retro, gana-gato) y el índice usa
        // guiones bajos (melate_retro, gana_gato): sin normalizar, la
        // búsqueda no encuentra la lista y el aviso sale sin rango.
        var clave = slug.replace(/-/g, '_');
        var lista = indice[clave] || [];
        if (lista.indexOf(String(parseInt(valor, 10))) === -1) {
          var rango = '';
          if (lista.length) rango = ' Los sorteos disponibles van del ' + lista[0] + ' al ' + lista[lista.length - 1] + '.';
          decir('No encontramos ese número de sorteo en el archivo.' + rango, 'error');
          return;
        }
        decir('Abriendo el sorteo ' + valor + '…', 'ok');
        window.location.href = '/' + slug + '/' + parseInt(valor, 10) + '/';
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* Arranque                                                            */
  /* ------------------------------------------------------------------ */

  function arrancar() {
    iniciarContadores();
    iniciarCompartir();
    iniciarGraficos();
    iniciarComprobador();
    iniciarGenerador();
    iniciarCalendario();
    iniciarAgenda();
    iniciarBuscador();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', arrancar);
  } else {
    arrancar();
  }
})();

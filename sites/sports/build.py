"""Generador del sitio de deportes (estático, sin runtime).

Entrada : data/sports/{standings,fixtures,teams}.json
Salida  : dist/sports/**

Reglas aplicadas (§4.2, §4.3 y §6 de la especificación):
  - español, cero caracteres chinos; URL ASCII sin acentos;
  - sin escudos ni logotipos: bloque de color + abreviatura;
  - hora de referencia America/Mexico_City y las seis zonas del módulo 3;
  - montos en MXN; nada de euros;
  - no se publican probabilidades ni "porcentaje de acierto" porque no existe un modelo
    validado: la página /modelo lo explica en lugar de inventar cifras;
  - solo tres operadores con licencia (Caliente, Codere, Stake.mx) y la frase de Stake
    limitada a "opera bajo el marco de permisos de SEGOB".

Uso: python3 sites/sports/build.py
"""

from __future__ import annotations

import json
import shutil
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "sports"
DIST = ROOT / "dist" / "sports"
TPL = Path(__file__).resolve().parent / "templates"
ASSETS = Path(__file__).resolve().parent / "assets"
STATIC_ROOT = Path(__file__).resolve().parent / "static-root"

import os

DOMINIO = os.environ.get("MX_DOMAIN_DEPORTES", "DEPORTES-SITE-TBD")
BASE_URL = f"https://{DOMINIO}"
SITE_NAME = "Marcador MX"

# El dominio definitivo del sitio de deportes todavía no está decidido.
# Mientras siga siendo el marcador de posición, el sitio queda FUERA del índice:
# publicar 200+ páginas cuyo canonical apunta a un dominio que no existe hace que
# Google las trate como duplicadas/no canónicas y arrastra al dominio real cuando
# por fin se conecte. Se activa solo, y además se puede forzar con MX_NOINDEX=1.
DOMINIO_PENDIENTE = "TBD" in DOMINIO
NOINDEX = os.environ.get("MX_NOINDEX") == "1" or DOMINIO_PENDIENTE
TAGLINE = "Tabla, calendario y análisis de la Liga MX"

ZONA_MX = timezone(timedelta(hours=-6))

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

# La fuente entrega nombres de ciudad en inglés o sin acentos: se normalizan al español.
CIUDAD_ES = {
    "Mexico City": "Ciudad de México",
    "León de los Aldamas": "León",
    "San Luis Potosi": "San Luis Potosí",
    "Santiago de Querétaro": "Querétaro",
    "San Nicolás de los Garza": "San Nicolás de los Garza (Nuevo León)",
    "Guadalupe": "Guadalupe (Nuevo León)",
    "Torreón": "Torreón",
}

ZONAS_MUNDO = [
    ("America/Mexico_City", "Ciudad de México"),
    ("America/Bogota", "Bogotá"),
    ("America/Lima", "Lima"),
    ("America/Argentina/Buenos_Aires", "Buenos Aires"),
    ("America/New_York", "Nueva York"),
    ("Europe/Madrid", "Madrid"),
]

OPERADORES = [
    {
        "slug": "caliente",
        "nombre": "Caliente",
        "licencia": "DGG/SP/404/97",
        "estado": "Titular de permiso SEGOB",
        "resumen": "Operador mexicano con licencia propia y la cuota de referencia que citan "
                   "los medios deportivos del país.",
        "pros": [
            "Licencia de SEGOB identificada con número propio (DGG/SP/404/97).",
            "Cobertura amplia de Liga MX y mercados de estadísticas.",
            "Sus momios aparecen citados en medios como Claro Sports, Milenio y Excélsior.",
        ],
        "contras": [
            "El margen de la casa en Liga MX suele ser más alto que el de operadores internacionales.",
            "La interfaz y la app cambian con frecuencia de versión.",
        ],
    },
    {
        "slug": "codere",
        "nombre": "Codere",
        "licencia": "DGJS/234/2019",
        "estado": "Titular de permiso SEGOB",
        "resumen": "Grupo con operación en varios países de habla hispana y licencia mexicana propia; "
                   "reporta resultados ante la SEC de Estados Unidos.",
        "pros": [
            "Licencia mexicana propia (DGJS/234/2019).",
            "Información corporativa pública: reporta resultados como emisor en la SEC.",
            "Amplia red de puntos físicos en México además del canal en línea.",
        ],
        "contras": [
            "El margen y los límites de apuesta varían mucho entre mercados.",
            "Atención al cliente con tiempos de respuesta desiguales según el canal.",
        ],
    },
    {
        "slug": "stake-mx",
        "nombre": "Stake.mx",
        "licencia": "",
        "estado": "Opera bajo el marco de permisos de SEGOB",
        "resumen": "Operación para México dentro del esquema de permisos de SEGOB; no es titular "
                   "directa de una licencia propia.",
        "pros": [
            "Catálogo amplio de mercados y cuotas competitivas en Liga MX.",
            "Interfaz rápida y con buen desempeño en móvil.",
        ],
        "contras": [
            "No es titular directa de licencia: opera bajo el marco de permisos de SEGOB mediante "
            "un acuerdo de agencia, así que su situación regulatoria es menos directa que la de "
            "un titular propio.",
            "Al ser un operador de origen internacional, la atención en español puede variar.",
        ],
    },
]

GUIA = [
    {
        "slug": "handicap-asiatico",
        "titulo": "Hándicap asiático -0.25 y -0.75: qué significa",
        "descripcion": "Cómo funcionan las líneas de cuarto de gol en el hándicap asiático, con el "
                       "cálculo de cada resultado posible.",
        "cuerpo": [
            ("La idea", "El hándicap asiático iguala la fuerza de dos equipos aplicando una ventaja o "
                        "desventaja de goles. Se escribe en la cuota del equipo que la recibe."),
            ("-0.25 (cuarto de gol a favor)", "Si apuestas al equipo con -0.25: gana el partido, ganas "
                                              "la apuesta completa; empata, pierdes la mitad de tu "
                                              "apuesta y la otra mitad se devuelve; pierde, pierdes todo."),
            ("-0.75", "Con -0.75, un triunfo por dos o más goles paga completo; un triunfo por un gol paga "
                      "solo la mitad (la otra mitad se devuelve); el empate o la derrota pierden la apuesta."),
            ("+0.25 y +0.75", "Es la cara contraria: el equipo recibe ventaja. Con +0.25, el empate paga "
                              "media apuesta y el triunfo paga completa. Con +0.75, el empate paga completo "
                              "y la derrota por un gol pierde solo la mitad."),
            ("Por qué se usa", "Reduce el empate a un resultado parcial en lugar de un resultado seco. "
                               "Es el mercado más líquido en fútbol después del 1X2."),
        ],
        "faq": [
            ("¿Qué pasa si el partido se suspende?", "Las casas suelen anular las apuestas si el partido no "
                                                     "se reanuda en el plazo que fija su reglamento."),
            ("¿El hándicap incluye el tiempo extra?", "En Liga MX el hándicap se liquida con los 90 minutos "
                                                      "reglamentarios más el descuento; el tiempo extra y los "
                                                      "penales no cuentan."),
        ],
    },
    {
        "slug": "mercado-1x2",
        "titulo": "Mercado 1X2: cómo se lee y cuándo no sirve",
        "descripcion": "Qué significan 1, X y 2, cómo se relaciona la cuota con la probabilidad "
                       "implícita y en qué casos el mercado pierde precisión.",
        "cuerpo": [
            ("Qué es", "1 es victoria local, X es empate y 2 es victoria visitante, siempre referidos al "
                       "partido que se está jugando, no al equipo que juega en su casa."),
            ("Cuota y probabilidad", "La probabilidad implícita de una cuota decimal es 1 dividido entre la "
                                     "cuota. Una cuota de 2.00 implica 50% antes de descontar el margen de "
                                     "la casa."),
            ("El margen", "Si sumas las probabilidades implícitas de las tres opciones y el resultado pasa de "
                          "100%, el exceso es el margen de la casa. En Liga MX suele moverse entre 5% y 7%."),
            ("Cuándo no sirve", "Con favoritos muy marcados, la cuota del empate se vuelve poco informativa. "
                                "En esos partidos conviene mirar el hándicap o los mercados de goles."),
        ],
        "faq": [
            ("¿El 1X2 incluye penales?", "No. Se liquida con los 90 minutos reglamentarios y el descuento."),
            ("¿Por qué cambian las cuotas antes del partido?", "Por el volumen de apuestas y por información "
                                                               "nueva: lesiones, alineaciones, clima."),
        ],
    },
    {
        "slug": "cuota-americana",
        "titulo": "Cuota americana: convertir +150 y -125 a decimal",
        "descripcion": "Fórmulas para pasar cuotas americanas a decimales y comparar con las cuotas de "
                       "casas que operan en México.",
        "cuerpo": [
            ("Cuota positiva (+150)", "Indica cuánto ganas por cada 100 apostados. Decimal = 1 + (valor / 100). "
                                      "Ejemplo: +150 equivale a 2.50."),
            ("Cuota negativa (-125)", "Indica cuánto hay que apostar para ganar 100. Decimal = 1 + (100 / valor "
                                      "absoluto). Ejemplo: -125 equivale a 1.80."),
            ("Conversión inversa", "De decimal a americana: si el decimal es 2.00 o más, (decimal - 1) × 100; "
                                   "si es menor a 2.00, -100 / (decimal - 1)."),
            ("Para qué sirve", "Los medios mexicanos citan momios en formato americano y muchas casas en "
                               "México usan decimal. Convertir evita comparar números que no son comparables."),
        ],
        "faq": [
            ("¿Qué formato usa Caliente?", "Caliente publica momios en formato americano; sus cuotas se citan "
                                           "así en medios locales."),
            ("¿La conversión cambia el pago?", "No. Es el mismo precio expresado de otra forma."),
        ],
    },
    {
        "slug": "mas-de-2-5-goles",
        "titulo": "Más de 2.5 goles: cómo se calcula y qué la mueve",
        "descripcion": "El mercado de total de goles explicado con los promedios reales del torneo y "
                       "qué factores mueven la línea.",
        "cuerpo": [
            ("Qué es", "Se apuesta a si el partido tendrá más o menos de 2.5 goles en total. Con 3 goles o más "
                       "gana el \"más\"; con 2 o menos gana el \"menos\"."),
            ("Datos del torneo", "En el Apertura 2026 la Liga MX registró 2.5 goles por partido en promedio "
                                 "en la fase regular, con diferencias grandes entre equipos ofensivos y "
                                 "defensivos."),
            ("Qué mueve la línea", "Bajas ofensivas, cambios de entrenador, calendario congestionado y clima. "
                                   "La línea de 2.5 se ajusta durante la semana conforme entra dinero."),
            ("Cómo se analiza", "Compara goles a favor y en contra por partido de ambos equipos y el promedio "
                                "de la liga. Un equipo con 0.9 goles a favor no sostiene la misma línea que "
                                "uno con 1.8."),
        ],
        "faq": [
            ("¿Cuenta el tiempo extra?", "No. Solo los 90 minutos reglamentarios y el descuento."),
            ("¿Qué pasa con un partido 1-1?", "Con dos goles gana el \"menos de 2.5\"."),
        ],
    },
    {
        "slug": "como-leer-una-cuota",
        "titulo": "Cómo comparar cuotas entre casas sin equivocarte",
        "descripcion": "Método para comparar precios reales: margen, límite de apuesta y reglas de "
                       "liquidación.",
        "cuerpo": [
            ("Compara lo mismo", "Solo compara la misma línea, el mismo mercado y el mismo partido. Una cuota "
                                 "de hándicap -0.5 no se compara con una de -0.25."),
            ("Calcula el margen", "Suma 1/cuota de todas las opciones del mercado. El exceso sobre 1 es el "
                                  "margen. Menos margen significa mejor precio para el jugador a largo plazo."),
            ("Revisa las reglas", "Cada casa define qué pasa con un partido suspendido, un cambio de sede o "
                                  "un abandono. Esas reglas pesan más que una décima de cuota."),
            ("Límites y restricciones", "Una cuota alta con un límite de apuesta muy bajo no sirve. Revisa el "
                                        "máximo por apuesta antes de asumir que el precio es real."),
        ],
        "faq": [
            ("¿Cuál es el margen promedio en Liga MX?", "Las mediciones públicas de mercado lo sitúan "
                                                        "alrededor del 6%, con diferencias entre casas."),
            ("¿Las cuotas de un mismo partido cambian entre casas?", "Sí, y esas diferencias son la razón "
                                                                     "principal para comparar."),
        ],
    },
    {
        "slug": "liguilla-explicada",
        "titulo": "Cómo funciona la Liguilla de la Liga MX",
        "descripcion": "Reglas reales del formato: quiénes clasifican, cómo se emparejan y qué criterios "
                       "deciden una serie empatada.",
        "cuerpo": [
            ("Quiénes clasifican", "Los ocho primeros de la tabla general del torneo avanzan a la Liguilla. "
                                   "En el Apertura 2026 los ocho primeros fueron Guadalajara, Cruz Azul, "
                                   "América, Atlas, Toluca, Monterrey, León y Pachuca."),
            ("Cómo se emparejan", "El primero juega contra el octavo, el segundo contra el séptimo, el tercero "
                                  "contra el sexto y el cuarto contra el quinto. El mejor clasificado define "
                                  "la localía en el partido de vuelta."),
            ("Serie a visita recíproca", "Cada llave se juega a dos partidos. Avanza el que haga más goles en "
                                         "el marcador global."),
            ("Si la serie queda empatada", "En caso de igualdad en el global, avanza el equipo mejor "
                                           "clasificado en la tabla general. No hay tiempo extra ni penales "
                                           "en esta instancia."),
            ("El título", "Los cuatro ganadores de cuartos pasan a semifinales con el mismo formato, y los dos "
                          "finalistas disputan el título a dos partidos."),
        ],
        "faq": [
            ("¿Hay repechaje en este formato?", "En el Apertura 2026 clasificaron directamente los ocho "
                                                "primeros, sin ronda de repechaje."),
            ("¿Los puntos de la fase regular se arrastran?", "No. En la Liguilla se juega desde cero; la "
                                                             "posición en la tabla solo define el emparejamiento "
                                                             "y la localía."),
        ],
    },
]


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def cargar_json(nombre: str) -> dict:
    return json.loads((DATA / nombre).read_text(encoding="utf-8"))


def fecha_larga(iso: str) -> str:
    if not iso:
        return ""
    if " " in iso:
        base, hora = iso.split(" ", 1)
    else:
        base, hora = iso[:10], ""
    try:
        d = datetime.strptime(base, "%Y-%m-%d")
    except ValueError:
        return iso
    texto = f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]} de {d.year}"
    return f"{texto}, {hora} h" if hora else texto


def fecha_media(iso: str) -> str:
    if not iso:
        return ""
    base = iso.split(" ")[0]
    try:
        d = datetime.strptime(base, "%Y-%m-%d")
    except ValueError:
        return iso
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def slug_partido(p: dict, equipos: dict) -> str:
    local = equipos[p["local"]]["slug"]
    visita = equipos[p["visita"]]["slug"]
    return f"{local}-vs-{visita}-{p['id']}"


def build() -> dict:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    env = Environment(loader=FileSystemLoader(str(TPL)), autoescape=True,
                      undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    env.filters["fecha_larga"] = fecha_larga
    env.filters["fecha_media"] = fecha_media

    equipos = cargar_json("teams.json")
    tabla = cargar_json("standings.json")
    fixtures = cargar_json("fixtures.json")

    partidos = fixtures["partidos"]
    for p in partidos:
        p["slug"] = slug_partido(p, equipos)
        p["ciudad"] = CIUDAD_ES.get(p.get("ciudad", ""), p.get("ciudad", ""))

    por_equipo = defaultdict(list)
    for p in partidos:
        por_equipo[p["local"]].append(p)
        por_equipo[p["visita"]].append(p)
    for equipo in por_equipo:
        por_equipo[equipo].sort(key=lambda x: x["fecha_utc"])

    posiciones = {f["equipo"]: f for f in tabla["tabla"]}

    liguilla = [p for p in partidos if p.get("fase") == "liguilla"]
    proximos = [p for p in partidos if not p["completado"]]
    proximos.sort(key=lambda x: x["fecha_utc"])

    generado = datetime.now(ZONA_MX).strftime("%d/%m/%Y %H:%M")
    ctx_base = {
        "site": SITE_NAME, "tagline": TAGLINE, "base_url": BASE_URL, "dominio": DOMINIO,
        "generado": generado, "anio": 2026, "zonas": ZONAS_MUNDO,
        "operadores": OPERADORES, "noindex": NOINDEX,
    }
    paginas = []

    def render(plantilla: str, salida: str, **extra):
        ruta = "/" + salida.strip("/") + "/" if salida.strip("/") else "/"
        html = env.get_template(plantilla).render(**ctx_base, ruta=ruta,
                                                 canonical=f"{BASE_URL}{ruta}", **extra)
        destino = DIST / salida.strip("/") / "index.html" if salida.strip("/") else DIST / "index.html"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(html, encoding="utf-8")
        paginas.append(ruta)

    # Llaves de cuartos (se usan en la portada y en la página de Liguilla)
    llaves = []
    vistos = set()
    for p in liguilla:
        clave = tuple(sorted([p["local"], p["visita"]]))
        if clave in vistos:
            continue
        vistos.add(clave)
        serie = [x for x in liguilla if {x["local"], x["visita"]} == set(clave)]
        mejor = min((posiciones.get(t, {}).get("pos", 99) for t in clave), default=99)
        llaves.append({"equipos": list(clave), "partidos": sorted(serie, key=lambda x: x["fecha_utc"]),
                       "mejor_pos": mejor})
    llaves.sort(key=lambda x: x["mejor_pos"])
    tabla_ok = tabla["tabla"]
    corte = tabla.get("actualizado", "")
    nota_datos = tabla.get("anomalias", [])

    # S1 · Portada
    render("S1_home.html", "",
           tabla=tabla_ok[:8], proximos=proximos[:6], liguilla=liguilla, liguilla_llaves=llaves,
           equipos=equipos,
           nota_datos=nota_datos, corte=corte,
           titulo="Liga MX: tabla general, resultados y calendario",
           descripcion="Tabla general de la Liga MX actualizada, resultados de la jornada, calendario de la "
                       "Liguilla y análisis de cada partido con datos verificados.")

    # S2 · Tabla general
    render("S2_tabla.html", "/tabla-general/", tabla=tabla_ok, corte=corte,
           nota_datos=nota_datos, liguilla=liguilla,
           titulo="Tabla general de la Liga MX 2026: posiciones y puntos",
           descripcion="Tabla general de la Liga MX con puntos, partidos jugados, diferencia de goles y los "
                       "últimos cinco resultados de cada equipo. Actualizada tras cada jornada.")

    # S3 · Calendario
    render("S3_calendario.html", "/calendario/", partidos=partidos, proximos=proximos,
           equipos=equipos, liguilla=liguilla,
           titulo="Calendario de la Liga MX: próximos partidos y horarios",
           descripcion="Calendario de la Liga MX con fecha, hora del centro de México, sede y resultado de "
                       "cada partido, incluida la Liguilla del Apertura 2026.")

    # S4 · Equipo
    for nombre, meta in equipos.items():
        equipo_partidos = [p for p in por_equipo.get(nombre, [])]
        jugados = [p for p in equipo_partidos if p["completado"]]
        casa = [p for p in jugados if p["local"] == nombre]
        fuera = [p for p in jugados if p["visita"] == nombre]
        gf_casa = sum((p["goles_local"] or 0) for p in casa)
        gc_casa = sum((p["goles_visita"] or 0) for p in casa)
        gf_fuera = sum((p["goles_visita"] or 0) for p in fuera)
        gc_fuera = sum((p["goles_local"] or 0) for p in fuera)
        proximos_equipo = [p for p in equipo_partidos if not p["completado"]]
        render("S4_equipo.html", f"/equipo/{meta['slug']}/",
               nombre=nombre, meta=meta, fila=posiciones.get(nombre),
               partidos=equipo_partidos[::-1][:12], proximos=proximos_equipo,
               casa={"jj": len(casa), "gf": gf_casa, "gc": gc_casa},
               fuera={"jj": len(fuera), "gf": gf_fuera, "gc": gc_fuera},
               titulo=f"{nombre}: resultados y posición en Liga MX",
               descripcion=f"Todos los partidos de {nombre} en el Apertura 2026: resultados, forma reciente, "
                           f"goles a favor y en contra, y su posición en la tabla general.")

    # S5 · Partido
    for p in partidos:
        h2h = [x for x in partidos
               if {x["local"], x["visita"]} == {p["local"], p["visita"]} and x["id"] != p["id"]]
        render("S5_partido.html", f"/partido/{p['slug']}/", p=p,
               local=equipos[p["local"]], visita=equipos[p["visita"]],
               fila_local=posiciones.get(p["local"]), fila_visita=posiciones.get(p["visita"]),
               h2h=h2h, equipos=equipos,
               titulo=f"{p['local']} vs {p['visita']}: previa y datos",
               descripcion=f"Previa de {p['local']} vs {p['visita']}: fecha, sede, horarios, forma reciente, "
                           f"datos del torneo y antecedentes del enfrentamiento.")

    # S6 · Jornada
    jornadas = defaultdict(list)
    for p in partidos:
        jornadas[p.get("jornada_num", 0)].append(p)
    for numero, lista in sorted(jornadas.items()):
        if numero <= 0 or numero > 18:
            continue
        etiqueta = "Liguilla · cuartos de final" if numero == 18 else f"Jornada {numero}"
        render("S6_jornada.html", f"/jornada/{numero}/", numero=numero, etiqueta=etiqueta,
               partidos=sorted(lista, key=lambda x: x["fecha_utc"]),
               titulo=f"Jornada {numero} de la Liga MX: resultados y horarios",
               descripcion=f"Todos los partidos de la {etiqueta} de la Liga MX: resultados, horarios del "
                           f"centro de México y sede de cada encuentro.")

    render("S7_liguilla.html", "/liguilla/", liguilla=liguilla, llaves=llaves,
           equipos=equipos, tabla=tabla_ok,
           titulo="Liguilla de la Liga MX 2026: llaves y calendario",
           descripcion="Cuartos de final de la Liguilla del Apertura 2026: llaves, fechas, horarios y "
                       "criterios para desempatar cada serie.")
    render("S7_liguilla.html", "/liguilla/cuartos-de-final/", liguilla=liguilla, llaves=llaves,
           equipos=equipos, tabla=tabla_ok, fase="Cuartos de final",
           titulo="Cuartos de final de la Liguilla MX: llaves y fechas",
           descripcion="Las cuatro llaves de cuartos de final de la Liguilla MX: partidos de ida y vuelta, "
                       "sedes y horarios en tiempo del centro de México.")

    # S8 · Guías
    render("S8_guia.html", "/guia/", guias=GUIA, guia=None,
           titulo="Guías de mercados de apuestas deportivas en México",
           descripcion="Hándicap asiático, mercado 1X2, cuotas americanas y total de goles explicados con "
                       "ejemplos y criterios de liquidación.")
    for g in GUIA:
        render("S8_guia.html", f"/guia/{g['slug']}/", guias=GUIA, guia=g,
               titulo=g["titulo"], descripcion=g["descripcion"])

    # S9 · Casas de apuestas
    render("S9_casas.html", "/casas-de-apuestas/", operador=None,
           titulo="Casas de apuestas con licencia en México: comparativa",
           descripcion="Comparativa de los operadores con licencia de SEGOB en México: licencia, ventajas, "
                       "inconvenientes y reglas de liquidación. Sin operadores sin licencia.")
    for op in OPERADORES:
        render("S9_casas.html", f"/casas-de-apuestas/{op['slug']}/", operador=op,
               titulo=f"{op['nombre']}: licencia, ventajas e inconvenientes",
               descripcion=f"Ficha de {op['nombre']} para México: situación regulatoria, mercados de Liga MX, "
                           f"ventajas e inconvenientes con transparencia.")

    # S10 · Modelo y metodología
    for slug, titulo, descripcion, plantilla in [
        ("modelo", "Nuestro modelo: qué publicamos y qué no",
         "Por qué este sitio no publica porcentajes de acierto: método de datos, límites y reglas de "
         "publicación.", "S10_modelo.html"),
        ("como-trabajamos", "Cómo trabajamos: fuentes, verificación y correcciones",
         "Fuentes de datos, control de calidad, política de correcciones y reglas de publicación.",
         "S10_metodo.html"),
        ("politica-editorial", "Política editorial y de afiliación",
         "Qué vendemos y qué no, cómo se marca el contenido patrocinado y qué operadores aparecen en el "
         "sitio.", "S10_editorial.html"),
    ]:
        render(plantilla, f"/{slug}/", titulo=titulo, descripcion=descripcion)

    # S11 · Liga MX Femenil (2026-12-26: posiciones 14,8k KD3, tabla 2,4k DFS MX)
    try:
        femenil = cargar_json("femenil.json")
    except Exception:
        femenil = None
    if femenil and femenil.get("grupos"):
        lideres = " y ".join(
            f"{g['tabla'][0]['equipo']} lidera el {g['nombre']} con {g['tabla'][0]['pts']} puntos"
            for g in femenil["grupos"])
        render("S11_femenil.html", "/liga-mx-femenil/", femenil=femenil, lideres=lideres,
               titulo="Liga MX Femenil: tabla de posiciones y resultados",
               descripcion="Tabla de posiciones de la Liga MX Femenil por grupo: puntos, partidos, goles y diferencia de los 18 equipos, calculada desde la fuente.")

    (DIST / "assets").mkdir(exist_ok=True)
    for f in ASSETS.iterdir():
        shutil.copy(f, DIST / "assets" / f.name)

    # Archivos de raíz (404 / _redirects / _headers): viven en static-root/
    # y cada build los copia a dist/ (antes eran parche sobre dist/ y el
    # rebuild los perdía).
    if STATIC_ROOT.is_dir():
        for f in sorted(STATIC_ROOT.iterdir()):
            if f.is_file():
                shutil.copy(f, DIST / f.name)

    urls = sorted(set(paginas))
    (DIST / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(f"  <url><loc>{BASE_URL}{u}</loc></url>" for u in urls)
        + "\n</urlset>\n", encoding="utf-8")
    robots = ("User-agent: *\nDisallow: /\n" if NOINDEX
              else f"User-agent: *\nAllow: /\n\nSitemap: {BASE_URL}/sitemap.xml\n")
    (DIST / "robots.txt").write_text(robots, encoding="utf-8")

    resumen = {"paginas": len(urls), "generado": generado, "dominio": DOMINIO,
               "noindex": NOINDEX, "dominio_pendiente": DOMINIO_PENDIENTE,
               "partidos": len(partidos), "llaves": len(llaves)}
    (DIST / "build-info.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    return resumen


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=2))

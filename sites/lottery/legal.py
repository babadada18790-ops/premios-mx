# -*- coding: utf-8 -*-
"""Textos de las páginas institucionales del sitio de lotería.

Cuatro páginas: quiénes somos, contacto, privacidad y términos. No hay datos
personales inventados (ni dirección, ni teléfono, ni RFC): el único canal de
contacto es el buzón configurado en build.py (MX_CONTACTO_EMAIL).
"""

ACTUALIZADO = "noviembre de 2026"

LEGAL_PAGINAS = [
    {
        "slug": "sobre-nosotros",
        "nav": "Sobre nosotros",
        "h1": "Quiénes somos",
        "entradilla": "Premios MX es un sitio informativo independiente que publica los resultados de los "
                      "sorteos de lotería de México y las estadísticas que se pueden calcular con ellos.",
        "meta_titulo": "Quiénes somos | Premios MX",
        "meta_desc": "Qué publica Premios MX, de dónde salen los resultados, cómo se contrastan y qué "
                     "no somos: un sitio independiente sin relación con Pronósticos.",
        "bloques": [
            {
                "titulo": "Qué publicamos",
                "parrafos": [
                    "Publicamos la combinación ganadora de los sorteos de Melate, Revancha, Revanchita, "
                    "Melate Retro, Chispazo, Tris y Gana Gato, el archivo histórico desde 2010 y las "
                    "estadísticas que salen de ese archivo: frecuencia de cada número, números ausentes y "
                    "combinaciones repetidas.",
                    "También explicamos cómo se juega, cuánto paga cada categoría de premio y cómo se cobra "
                    "un premio, porque son las dudas que más se repiten después de cada sorteo.",
                ],
            },
            {
                "titulo": "De dónde salen los datos",
                "parrafos": [
                    "Los resultados se toman de fuentes públicas: la página de resultados del organismo y, "
                    "cuando está disponible, el documento oficial de cada sorteo. Cada registro guarda de qué "
                    "fuente salió y cuándo se actualizó.",
                    "Cuando una fuente no responde, se publica el dato de la fuente que sí respondió y se marca "
                    "como pendiente de cotejo oficial. Preferimos decir que falta una verificación antes que "
                    "presentar una cifra sin respaldo.",
                ],
            },
            {
                "titulo": "Qué no somos",
                "parrafos": [
                    "No vendemos boletos, no operamos sorteos, no pagamos premios y no tenemos relación oficial "
                    "con Pronósticos para la Asistencia Pública ni con Lotería Nacional. Tampoco consultamos "
                    "boletos en sistemas oficiales: el comprobador compara tus números con los resultados que "
                    "publicamos, nada más.",
                    "Para cobrar un premio hay que acudir a un punto autorizado. En la página de cómo cobrar "
                    "explicamos plazos y montos, pero la gestión siempre es ante el organismo.",
                ],
            },
            {
                "titulo": "Cómo se sostiene el sitio",
                "parrafos": [
                    "El sitio es estático y se reconstruye todos los días con los datos nuevos. Cuando muestra "
                    "publicidad, esa es su única fuente de ingresos; no hay suscripciones ni venta de datos.",
                ],
            },
            {
                "titulo": "Quién mantiene el sitio",
                "parrafos": [
                    "Los resultados los mantiene Alejandro Mendoza, editor del sitio. Recopila cada sorteo, "
                    "lo contrasta con un segundo origen y publica solo lo que coincide; también mantiene el "
                    "archivo histórico y las estadísticas que salen de él.",
                    "No publica pronósticos ni números recomendados, no vende boletos y no tiene relación con "
                    "el organismo. Su trabajo es que el dato publicado sea el mismo que publicó la fuente.",
                ],
                "enlace": ("/autor/alejandro-mendoza/", "Conoce a Alejandro Mendoza"),
            },
            {
                "titulo": "Errores y correcciones",
                "parrafos": [
                    "Si detectas un resultado equivocado, escríbenos con el juego, el número de sorteo y el "
                    "enlace de la página. Revisamos contra la fuente y, si hay un error, se corrige y se deja "
                    "constancia en la página de metodología.",
                ],
            },
        ],
    },
    {
        "slug": "contacto",
        "nav": "Contacto",
        "h1": "Contacto",
        "entradilla": "Un solo canal, sin formularios ni registros: escríbenos por correo y te contestamos "
                      "desde ahí.",
        "meta_titulo": "Contacto | Premios MX",
        "meta_desc": "Cómo reportar un error en un resultado, enviar una sugerencia o escribir por un asunto "
                     "de privacidad en Premios MX. Te respondemos y corregimos el dato.",
        "contacto": True,
        "bloques": [
            {
                "titulo": "Para qué escribirnos",
                "parrafos": [
                    "Atendemos cuatro tipos de mensaje: errores en un resultado publicado, sugerencias sobre "
                    "el sitio, asuntos de prensa o reproducción de contenido y solicitudes relacionadas con "
                    "datos personales.",
                ],
                "lista": [
                    "Error en un resultado: indica el juego, el número de sorteo, la fecha y el enlace de la página.",
                    "Sugerencia: dinos qué te falta o qué no se entiende, con la página concreta.",
                    "Prensa o contenido: cuéntanos qué pieza quieres usar y para qué medio.",
                    "Datos personales: especifica qué derecho quieres ejercer y cómo te identificas.",
                ],
            },
            {
                "titulo": "Lo que no podemos hacer",
                "parrafos": [
                    "No podemos confirmar si un boleto resultó premiado: eso solo lo determina el organismo con "
                    "el boleto físico en la mano. Tampoco gestionamos cobros, no vendemos boletos y no podemos "
                    "adelantar resultados de sorteos que todavía no se han celebrado.",
                    "Para cualquier trámite de un premio hay que acudir a un punto de venta o de pago autorizado.",
                ],
            },
            {
                "titulo": "Tiempo de respuesta",
                "parrafos": [
                    "Procuramos contestar en un plazo de 48 horas hábiles. Los avisos de un resultado equivocado "
                    "se revisan primero, porque afectan a lo que otros usuarios leen en ese momento.",
                ],
            },
        ],
    },
    {
        "slug": "privacidad",
        "nav": "Privacidad",
        "h1": "Política de privacidad",
        "entradilla": "Este sitio no tiene cuentas de usuario, no pide registro y no recoge tus números de "
                      "boleto. Aquí está el detalle de lo poco que sí se guarda.",
        "meta_titulo": "Política de privacidad | Premios MX",
        "meta_desc": "Qué datos trata Premios MX, qué se guarda en tu navegador, uso de cookies y "
                     "publicidad de terceros, y cómo ejercer tus derechos. Lee qué se guarda.",
        "contacto": True,
        "bloques": [
            {
                "titulo": "Quién trata tus datos",
                "parrafos": [
                    "Premios MX es el responsable del tratamiento de los datos descritos en esta política. "
                    "Cualquier duda o solicitud se atiende en el correo de contacto indicado al final.",
                ],
            },
            {
                "titulo": "Qué datos recogemos",
                "parrafos": [
                    "No hay registro, ni inicio de sesión, ni formularios que envíen datos a un servidor. No "
                    "pedimos nombre, edad, identificación ni número de boleto.",
                    "Como cualquier sitio web, el proveedor de hosting recibe datos técnicos de la petición: "
                    "dirección IP, tipo de navegador y sistema, página solicitada y fecha. Se usan para servir "
                    "el sitio, medir disponibilidad y bloquear abusos.",
                    "Si nos escribes por correo, guardamos tu dirección y el contenido del mensaje únicamente "
                    "para responderte y, si el caso lo requiere, para dar seguimiento a la corrección.",
                ],
            },
            {
                "titulo": "Qué se guarda en tu navegador",
                "parrafos": [
                    "El comprobador de boletos guarda en el almacenamiento local del navegador (localStorage) "
                    "los números que fijas, para que no tengas que escribirlos cada vez. Esa información se queda "
                    "en tu dispositivo: no se envía al sitio ni la podemos leer.",
                    "Puedes borrarla en cualquier momento desde los ajustes de tu navegador; al hacerlo se pierden "
                    "también las combinaciones guardadas.",
                ],
            },
            {
                "titulo": "Cookies y publicidad de terceros",
                "parrafos": [
                    "El sitio en sí no instala cookies de seguimiento ni perfila usuarios. Si en algún momento se "
                    "muestra publicidad servida por terceros (por ejemplo, Google AdSense), esos proveedores pueden "
                    "usar cookies o identificadores para medir impresiones y mostrar anuncios acordes con tus "
                    "visitas anteriores a este y otros sitios.",
                    "Cuando eso ocurre, puedes desactivar la personalización de anuncios en la configuración de "
                    "anuncios de tu cuenta de Google o en los controles de tu navegador. Bloquear cookies no impide "
                    "usar el sitio: los resultados y el comprobador siguen funcionando.",
                ],
            },
            {
                "titulo": "Analítica",
                "parrafos": [
                    "No usamos herramientas de analítica que construyan perfiles de visitantes. Si en el futuro se "
                    "incorpora alguna, se avisará en esta página antes de activarla.",
                ],
            },
            {
                "titulo": "Menores de edad",
                "parrafos": [
                    "El sitio está dirigido a personas mayores de 18 años. No recogemos conscientemente datos de "
                    "menores y no publicamos contenido dirigido a ellos.",
                ],
            },
            {
                "titulo": "Tus derechos",
                "parrafos": [
                    "Puedes solicitar el acceso, la rectificación, la cancelación o la oposición al tratamiento de "
                    "tus datos personales escribiendo al correo de contacto. Responde indicando el derecho que "
                    "quieres ejercer y cómo te identificas; contestamos en un plazo de 48 horas hábiles.",
                ],
            },
            {
                "titulo": "Cambios en esta política",
                "parrafos": [
                    "Si cambia el tratamiento de datos, se actualiza esta página y se modifica la fecha del final "
                    "del documento. El uso del sitio después de un cambio implica conocer la versión vigente.",
                ],
            },
        ],
    },
    {
        "slug": "terminos",
        "nav": "Términos",
        "h1": "Términos de uso",
        "entradilla": "Las condiciones con las que puedes usar este sitio, en corto: es información, no es el "
                      "organismo, y el resultado válido es siempre el oficial.",
        "meta_titulo": "Términos de uso | Premios MX",
        "meta_desc": "Condiciones de uso de Premios MX: carácter informativo, exactitud de los datos, "
                     "propiedad del contenido y límites de responsabilidad. Léelas antes de usarlo.",
        "contacto": True,
        "bloques": [
            {
                "titulo": "Objeto del sitio",
                "parrafos": [
                    "Premios MX publica resultados y estadísticas de lotería con fines informativos. No es un "
                    "canal oficial, no vende boletos y no participa en la organización ni en el pago de los "
                    "sorteos.",
                ],
            },
            {
                "titulo": "Exactitud de la información",
                "parrafos": [
                    "Los datos se toman de fuentes públicas y se contrastan cuando hay una segunda fuente "
                    "disponible, pero pueden contener errores o retrasos. En caso de discrepancia, el resultado "
                    "válido es el que publica el organismo en sus canales oficiales y el que consta en el boleto.",
                    "Las estadísticas describen lo que ya ocurrió. Ningún número sale más por haber salido antes: "
                    "los sorteos son independientes y este sitio no hace predicciones ni garantiza premios.",
                ],
            },
            {
                "titulo": "Uso permitido",
                "parrafos": [
                    "Puedes consultar el sitio, compartir enlaces y citar datos indicando la fuente. No está "
                    "permitido extraer el archivo completo de forma automatizada y masiva, revenderlo, ni usar el "
                    "sitio para actividades ilícitas o para interferir con su funcionamiento.",
                ],
            },
            {
                "titulo": "Contenido y marcas",
                "parrafos": [
                    "El texto, la estructura y los gráficos del sitio son propios. Los nombres de los juegos y las "
                    "marcas de terceros pertenecen a sus titulares y se usan solo para identificar los sorteos de "
                    "los que hablamos.",
                ],
            },
            {
                "titulo": "Enlaces y publicidad de terceros",
                "parrafos": [
                    "Algunos enlaces llevan a sitios de terceros, cuya disponibilidad y contenido no controlamos ni "
                    "avalaremos. Cuando se muestra publicidad, el anuncio es responsabilidad del anunciante y de su "
                    "plataforma.",
                ],
            },
            {
                "titulo": "Límite de responsabilidad",
                "parrafos": [
                    "El sitio se ofrece tal como está. No respondemos por decisiones tomadas a partir de la "
                    "información publicada, ni por la imposibilidad de acceder al sitio en un momento dado. Nada de "
                    "lo aquí escrito limita los derechos que la ley reconoce al usuario.",
                ],
            },
            {
                "titulo": "Edad mínima",
                "parrafos": [
                    "El contenido está dirigido a mayores de 18 años. Jugar lotería implica riesgo de perder el "
                    "dinero apostado; si el juego deja de ser un entretenimiento, conviene buscar ayuda.",
                ],
            },
            {
                "titulo": "Ley aplicable",
                "parrafos": [
                    "Estos términos se interpretan conforme a la legislación de los Estados Unidos Mexicanos. "
                    "Cualquier controversia se somete a los tribunales competentes de México.",
                ],
            },
        ],
    },
]

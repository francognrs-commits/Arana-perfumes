

import html
import os
import re
import time
from urllib.parse import quote_plus, urljoin

import requests
from bs4 import BeautifulSoup

# ==========================================
# CONFIGURACIÓN DE TELEGRAM (desde Secrets)
# ==========================================
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")

# ==========================================
# FILTROS DE BÚSQUEDA, PRECIOS Y OFERTAS
# ==========================================
DESCUENTO_MINIMO = 30          # % mínimo de descuento real o promedio en combo
DESCUENTO_MAXIMO = 85          # Tope para descartar errores de carga
MIN_CUOTAS_DESTACADAS = 6      # Si tiene >= 20% off + 6 o más cuotas sin interés, también avisa
MAX_OFERTAS_POR_CORRIDA = 25   # Tope para no saturar Telegram
INTENTAR_ML_HTML = True        # Intenta leer listado web de ML como respaldo

PRECIO_MAXIMO_ARABES = 0       # Ej: 120000 si querés poner tope a árabes
PRECIO_MAXIMO_NACIONALES = 0   # Ej: 65000 si querés poner tope a nacionales/accesibles
PRECIO_MAXIMO_GENERAL = 0      # Ej: 350000 si querés poner tope general

MARCAS = [
    # Objetivo principal (foco alto)
    "jean paul gaultier",
    "tom ford",
    # Árabes y nicho accesible
    "maison alhambra",
    "lattafa",
    "armaf",
    "rayhaan",
    "french avenue",
    "al haramain",
    "rasasi",
    "afnan",
    "swiss arabian",
    # Nicho y alta perfumería
    "xerjoff",
    "mancera",
    "montale",
    "creed",
    "parfums de marly",
    # Diseñador clásico, lujo y hallazgos con buen perfil
    "carolina herrera",
    "givenchy",
    "versace",
    "armani",
    "dior",
    "kenzo",
    "bvlgari",
    "paco rabanne",
    "yves saint laurent",
    "lalique",
    "mercedes benz",
    "issey miyake",
    # Nacionales y accesibles para cazar barato
    "bensimon",
    "giesso",
    "antonio banderas",
    "adolfo dominguez",
    "starwalker",
    "tommy hilfiger",
    "benetton",
]

MARCAS_ARABES = {
    "maison alhambra",
    "lattafa",
    "armaf",
    "rayhaan",
    "french avenue",
    "al haramain",
    "rasasi",
    "afnan",
    "swiss arabian",
}

MARCAS_NACIONALES_ACCESIBLES = {
    "bensimon",
    "giesso",
    "antonio banderas",
    "adolfo dominguez",
    "starwalker",
    "tommy hilfiger",
    "benetton",
}

PALABRAS_EXCLUIDAS = [
    "decant", "muestra", "vial", "sample", "fraccionado",
    "5ml", "5 ml", "10ml", "10 ml", "15ml", "15 ml", "20ml", "20 ml",
    "desodorante", "deodorant", "deo ", "crema", "locion corporal",
    "body lotion", "body splash", "body mist", "after shave", "balsamo",
    "bálsamo", "gel de ducha", "shower gel", "shampoo", "jabon", "jabón",
    "replica", "réplica", "imitacion", "imitación", "inspirado", "alternativo",
    "tester sin caja", "recarga", "refill", "bolso", "neceser", "reloj", "anteojos",
]

# ==========================================
# TIENDAS (Verificar dominios si alguna cambia)
# ==========================================
TIENDAS_VTEX = {
    "Juleriaque": "www.juleriaque.com.ar",
    "Parfumerie": "www.parfumerie.com.ar",
    "Rouge": "www.perfumeriasrouge.com",
    "Pigmento": "www.perfumeriaspigmento.com.ar",
    "Cortassa": "www.cortassa.com.ar",
    "Las Margaritas": "www.lasmargaritas.com.ar",
    "Farmacity": "www.farmacity.com",
}

TIENDAS_WEB = [
    ("Fiorani", "https://www.fiorani.com.ar/search/?q={q}", "https://www.fiorani.com.ar"),
    ("El Balcón", "https://www.elbalcon.com.ar/search/?q={q}", "https://www.elbalcon.com.ar"),
    ("Lumia", "https://www.lumiaperfumeria.com.ar/search/?q={q}", "https://www.lumiaperfumeria.com.ar"),
    ("Perfumarte", "https://www.perfumarte.com.ar/search/?q={q}", "https://www.perfumarte.com.ar"),
    ("Perfumes Cor", "https://www.perfumescor.com.ar/search/?q={q}", "https://www.perfumescor.com.ar"),
    ("Bagliore", "https://www.bagliore.com.ar/search/?q={q}", "https://www.bagliore.com.ar"),
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-AR,es;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

SESSION = requests.Session()
SESSION.headers.update(HEADERS)

CACHE_ML_HTML = {}


# ==========================================
# FUNCIONES AUXILIARES Y PROMOS DE COMBO
# ==========================================
def limpiar_precio(texto):
    """Convierte formatos argentinos ('$ 145.900,50' o '$145.900') a float."""
    if not texto:
        return 0.0
    limpio = re.sub(r"[^\d,\.]", "", str(texto))
    if not limpio:
        return 0.0
    if "," in limpio:
        limpio = limpio.replace(".", "").replace(",", ".")
    elif re.search(r"\.\d{2}$", limpio):
        pass
    else:
        limpio = limpio.replace(".", "")
    try:
        return float(limpio)
    except ValueError:
        return 0.0


def normalizar_fragancia(titulo):
    """Extrae una clave limpia de fragancia para comparar entre tiendas."""
    t = titulo.lower()
    t = re.sub(r"\b\d+\s*ml\b", " ", t)
    t = re.sub(
        r"\b(eau|de|parfum|toilette|cologne|edt|edp|edc|perfume|hombre|mujer|unisex|for|men|women|spray|x)\b",
        " ",
        t,
    )
    palabras = [p for p in re.findall(r"[a-z0-9]+", t) if len(p) > 1]
    return " ".join(palabras[:5])


def es_producto_valido(titulo, marca):
    """Filtra decants, cremas, réplicas y verifica que corresponda a la marca."""
    t = titulo.lower()
    if any(p in t for p in PALABRAS_EXCLUIDAS):
        return False
    palabras_marca = [w for w in marca.lower().split() if len(w) > 2]
    if palabras_marca and not any(w in t for w in palabras_marca):
        return False
    return True


def supera_tope_precio(precio, marca):
    """Devuelve True si el precio supera algún techo configurado."""
    if precio <= 0:
        return True
    m = marca.lower()
    if PRECIO_MAXIMO_GENERAL > 0 and precio > PRECIO_MAXIMO_GENERAL:
        return True
    if m in MARCAS_ARABES and PRECIO_MAXIMO_ARABES > 0 and precio > PRECIO_MAXIMO_ARABES:
        return True
    if m in MARCAS_NACIONALES_ACCESIBLES and PRECIO_MAXIMO_NACIONALES > 0 and precio > PRECIO_MAXIMO_NACIONALES:
        return True
    return False


def analizar_promo_combo(texto_promo):
    """
    Evalúa promos tipo 2x1 o 2da unidad al X% OFF.
    Devuelve (ahorro_promedio_pct, etiqueta_promo).
    """
    if not texto_promo:
        return 0, ""

    t = texto_promo.lower()

    if re.search(r"\b2x1\b", t):
        return 50, "2x1 (~50% c/u)"

    # Busca patrones como "2da unidad al 50%", "segunda unidad 60% off", "2do al 70%"
    match_segunda = re.search(
        r"(?:2da|2do|segunda|segundo)\s+unidad(?:\s+al|\s+con|\s+de)?\s*(\d{2})\s*%",
        t,
    )
    if match_segunda:
        pct_segunda = int(match_segunda.group(1))
        promedio = round(pct_segunda / 2)
        return promedio, f"2da unid. {pct_segunda}% off (~{promedio}% prom.)"

    return 0, ""


def califica_oferta(descuento, cuotas_sin_interes, promo_texto):
    """Define si la publicación entra como alerta."""
    ahorro_combo, _ = analizar_promo_combo(promo_texto)
    descuento_efectivo = max(descuento, ahorro_combo)

    if DESCUENTO_MINIMO <= descuento_efectivo <= DESCUENTO_MAXIMO:
        return True
    if descuento_efectivo >= 20 and cuotas_sin_interes >= MIN_CUOTAS_DESTACADAS:
        return True
    if ahorro_combo >= 25:
        return True
    return False


def formatear_pesos(valor):
    return f"${valor:,.0f}".replace(",", ".")


# ==========================================
# REFERENCIA EN MERCADO LIBRE (WEB HTML)
# ==========================================
def buscar_referencia_ml_html(marca, titulo):
    """Intenta obtener un precio mínimo de referencia desde el listado web de ML."""
    if not INTENTAR_ML_HTML:
        return None

    clave = normalizar_fragancia(titulo) or marca
    if clave in CACHE_ML_HTML:
        return CACHE_ML_HTML[clave]

    slug = re.sub(r"[^a-z0-9]+", "-", clave).strip("-")
    if not slug:
        CACHE_ML_HTML[clave] = None
        return None

    url = f"https://listado.mercadolibre.com.ar/{slug}_Tienda_all_NoIndex_True"
    try:
        resp = SESSION.get(url, timeout=8)
        if resp.status_code != 200:
            CACHE_ML_HTML[clave] = None
            return None

        soup = BeautifulSoup(resp.text, "html.parser")
        montos = []
        for el in soup.select(".andes-money-amount__fraction"):
            val = limpiar_precio(el.get_text(" ", strip=True))
            if 15000 <= val <= 1500000:
                montos.append(val)

        ref = min(montos) if montos else None
        CACHE_ML_HTML[clave] = ref
        return ref
    except Exception:
        CACHE_ML_HTML[clave] = None
        return None


# ==========================================
# MOTOR 1: MERCADO LIBRE (TIENDAS OFICIALES)
# ==========================================
def buscar_mercadolibre(marca):
    ofertas = []
    url = "https://api.mercadolibre.com/sites/MLA/search"
    params = {
        "q": f"perfume {marca}",
        "official_store": "all",
        "category": "MLA1276",
        "limit": 20,
    }
    try:
        resp = SESSION.get(url, params=params, timeout=10)
        if resp.status_code != 200:
            return ofertas
        data = resp.json()
        for item in data.get("results", []):
            titulo = item.get("title", "")
            if not es_producto_valido(titulo, marca):
                continue

            precio = float(item.get("price") or 0)
            precio_lista = float(item.get("original_price") or 0)
            if precio <= 0 or precio_lista <= precio or supera_tope_precio(precio, marca):
                continue

            descuento = round((1 - (precio / precio_lista)) * 100)
            inst = item.get("installments") or {}
            cuotas_si = inst.get("quantity", 0) if inst.get("rate") == 0 else 0
            tienda_of = item.get("official_store_name") or "Tienda Oficial ML"

            if califica_oferta(descuento, cuotas_si, ""):
                ofertas.append({
                    "tienda": f"ML ({tienda_of})",
                    "titulo": titulo,
                    "clave": normalizar_fragancia(titulo),
                    "precio": precio,
                    "precio_lista": precio_lista,
                    "descuento": descuento,
                    "cuotas": cuotas_si,
                    "promo": "",
                    "comparativa": "",
                    "link": item.get("permalink", ""),
                })
    except Exception as e:
        print(f"[ML API] Error buscando '{marca}': {e}")
    return ofertas


# ==========================================
# MOTOR 2: PERFUMERÍAS VTEX (API CATÁLOGO)
# ==========================================
def buscar_vtex(nombre_tienda, dominio, marca):
    ofertas = []
    url = f"https://{dominio}/api/catalog_system/pub/products/search/"
    params = {"ft": marca, "_from": 0, "_to": 15}
    try:
        resp = SESSION.get(url, params=params, timeout=10)
        if resp.status_code not in (200, 206):
            print(f"[{nombre_tienda}] {marca}: HTTP {resp.status_code}")
            return ofertas
        productos = resp.json()
        if not isinstance(productos, list):
            return ofertas

        for prod in productos:
            titulo = prod.get("productName", "")
            if not es_producto_valido(titulo, marca):
                continue

            items = prod.get("items") or []
            if not items:
                continue
            sellers = items[0].get("sellers") or []
            if not sellers:
                continue
            offer = sellers[0].get("commertialOffer") or {}

            if (offer.get("AvailableQuantity") or 0) <= 0:
                continue

            precio = float(offer.get("Price") or 0)
            precio_lista = float(offer.get("ListPrice") or 0)
            if supera_tope_precio(precio, marca):
                continue

            descuento = round((1 - (precio / precio_lista)) * 100) if precio_lista > precio > 0 else 0

            cuotas_si = 0
            for inst in offer.get("Installments") or []:
                if inst.get("InterestRate") == 0:
                    cuotas_si = max(cuotas_si, int(inst.get("NumberOfInstallments") or 0))

            teasers = [t.get("Name", "") for t in (offer.get("Teasers") or []) if t.get("Name")]
            texto_raw_promo = " | ".join(teasers[:3])
            _, etiqueta_combo = analizar_promo_combo(texto_raw_promo)
            promo_texto = etiqueta_combo or (" | ".join(teasers[:2]))

            if precio > 0 and califica_oferta(descuento, cuotas_si, texto_raw_promo):
                ofertas.append({
                    "tienda": nombre_tienda,
                    "titulo": titulo,
                    "clave": normalizar_fragancia(titulo),
                    "precio": precio,
                    "precio_lista": precio_lista if precio_lista > precio else 0,
                    "descuento": descuento,
                    "cuotas": cuotas_si,
                    "promo": promo_texto,
                    "comparativa": "",
                    "link": prod.get("link", f"https://{dominio}"),
                })
    except Exception as e:
        print(f"[{nombre_tienda}] Error buscando '{marca}': {e}")
    return ofertas


# ==========================================
# MOTOR 3: PERFUMERÍAS WEB / TIENDANUBE
# ==========================================
def buscar_web_generica(nombre_tienda, url_template, dominio_base, marca):
    ofertas = []
    url = url_template.format(q=quote_plus(marca))
    try:
        resp = SESSION.get(url, timeout=10)
        if resp.status_code != 200:
            print(f"[{nombre_tienda}] {marca}: HTTP {resp.status_code}")
            return ofertas

        soup = BeautifulSoup(resp.text, "html.parser")
        tarjetas = soup.select(
            ".js-item-product, .item-product, .product-item, li.product, .product-card"
        )

        for card in tarjetas[:15]:
            link_tag = card.select_one("a[href]")
            titulo_tag = card.select_one(
                ".js-item-name, .item-name, .product-title, .woocommerce-loop-product__title, h2, h3"
            )
            if not link_tag or not titulo_tag:
                continue

            titulo = titulo_tag.get_text(" ", strip=True)
            if not es_producto_valido(titulo, marca):
                continue

            precio_tag = card.select_one(
                ".js-price-display, .item-price, ins .amount, .price-now, .special-price"
            )
            precio_viejo_tag = card.select_one(
                ".js-compare-price-display, .price-compare, del .amount, del, .old-price"
            )

            precio = limpiar_precio(precio_tag.get_text() if precio_tag else "")
            precio_lista = limpiar_precio(precio_viejo_tag.get_text() if precio_viejo_tag else "")

            if supera_tope_precio(precio, marca):
                continue

            descuento = round((1 - (precio / precio_lista)) * 100) if precio_lista > precio > 0 else 0

            texto_card = card.get_text(" ", strip=True).lower()
            cuotas_si = 0
            match_cuotas = re.search(r"(\d+)\s*cuotas?\s*sin\s*inter", texto_card)
            if match_cuotas:
                cuotas_si = int(match_cuotas.group(1))

            _, etiqueta_combo = analizar_promo_combo(texto_card)
            promo_texto = etiqueta_combo

            if precio > 0 and califica_oferta(descuento, cuotas_si, texto_card):
                href = urljoin(dominio_base, link_tag["href"])
                ofertas.append({
                    "tienda": nombre_tienda,
                    "titulo": titulo,
                    "clave": normalizar_fragancia(titulo),
                    "precio": precio,
                    "precio_lista": precio_lista if precio_lista > precio else 0,
                    "descuento": descuento,
                    "cuotas": cuotas_si,
                    "promo": promo_texto,
                    "comparativa": "",
                    "link": href,
                })
    except Exception as e:
        print(f"[{nombre_tienda}] Error buscando '{marca}': {e}")
    return ofertas


# ==========================================
# COMPARATIVA CRUZADA (TIENDAS + ML WEB)
# ==========================================
def aplicar_comparativas(ofertas):
    """Compara cada oferta contra otras tiendas del relevamiento y contra ML web."""
    por_clave = {}
    for o in ofertas:
        clave = o.get("clave") or ""
        if clave:
            por_clave.setdefault(clave, []).append(o)

    comparadas = 0
    for o in ofertas:
        clave = o.get("clave") or ""
        companieras = [
            x for x in por_clave.get(clave, [])
            if x["tienda"] != o["tienda"] and x["precio"] > 0
        ]

        if companieras:
            menor = min(companieras, key=lambda x: x["precio"])
            if o["precio"] <= menor["precio"] * 0.98:
                o["comparativa"] = f"🏆 Más barato que {menor['tienda']} ({formatear_pesos(menor['precio'])})"
            elif o["precio"] >= menor["precio"] * 1.02:
                o["comparativa"] = f"📉 {menor['tienda']} lo tiene a {formatear_pesos(menor['precio'])}"
            else:
                o["comparativa"] = f"⚖️ Igual que {menor['tienda']} ({formatear_pesos(menor['precio'])})"
            comparadas += 1
            continue

        ref_ml = buscar_referencia_ml_html(o["titulo"].split()[0], o["titulo"])
        if ref_ml and ref_ml > 0:
            if o["precio"] < ref_ml * 0.96:
                o["comparativa"] = f"📉 Mejor que ML ({formatear_pesos(ref_ml)})"
            elif o["precio"] > ref_ml * 1.04:
                o["comparativa"] = f"⚠️ ML oficial desde {formatear_pesos(ref_ml)}"
            else:
                o["comparativa"] = f"⚖️ Similar a ML ({formatear_pesos(ref_ml)})"
            comparadas += 1

    print(f"Comparativas generadas en esta corrida: {comparadas}")


# ==========================================
# ENVÍO A TELEGRAM (EN BLOQUES SEGUROS)
# ==========================================
def enviar_telegram(mensaje_html):
    if not TELEGRAM_TOKEN or not CHAT_ID:
        print("Faltan TELEGRAM_TOKEN o CHAT_ID en las variables de entorno.")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": mensaje_html,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    resp = SESSION.post(url, json=payload, timeout=10)
    if resp.status_code != 200:
        print(f"[Telegram] Error HTTP {resp.status_code}: {resp.text}")


def despachar_alertas(ofertas):
    vistas = set()
    unicas = []
    for o in ofertas:
        if o["link"] not in vistas:
            vistas.add(o["link"])
            unicas.append(o)

    aplicar_comparativas(unicas)

    unicas.sort(key=lambda x: (x["descuento"], x["cuotas"]), reverse=True)
    top_ofertas = unicas[:MAX_OFERTAS_POR_CORRIDA]

    if not top_ofertas:
        print("Sin ofertas que superen el filtro en esta corrida.")
        return

    bloque = f"<b>🔥 Radar de Perfumes ({len(top_ofertas)} ofertas detectadas)</b>\n\n"
    for o in top_ofertas:
        titulo = html.escape(o["titulo"])
        tienda = html.escape(o["tienda"])
        linea_precio = f"<b>{formatear_pesos(o['precio'])}</b>"
        if o["precio_lista"]:
            linea_precio += f" <s>{formatear_pesos(o['precio_lista'])}</s>"
        if o["descuento"] > 0:
            linea_precio += f" (<b>-{o['descuento']}%</b>)"

        extras = []
        if o["cuotas"] > 0:
            extras.append(f"💳 {o['cuotas']} cuotas s/i")
        if o["promo"]:
            extras.append(f"🏷️ {html.escape(o['promo'])}")
        if o.get("comparativa"):
            extras.append(html.escape(o["comparativa"]))
                linea_extra = f"\n{' | '.join(extras)}" if extras else ""
            

import os
import re
import urllib.parse
import requests
from bs4 import BeautifulSoup

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "9282146883")
PRECIO_MAXIMO = 200000

BUSQUEDAS = [
    "perfume Tom Ford",
    "perfume Valentino",
]

PALABRAS_EXCLUIDAS = [
    "decant",
    "vial",
    "muestra",
    "tester vacio",
    "frasco vacio",
    "envase vacio",
    "5ml",
    "10ml",
    "5 ml",
    "10 ml",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Linux; Android 13; Mobile) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Mobile Safari/537.36"
    )
}


def parsear_precio(texto):
    if not texto:
        return None
    limpio = texto.split(",")[0]
    numeros = re.sub(r"[^\d]", "", limpio)
    return int(numeros) if numeros else None


def enviar_telegram(mensaje):
    if not TELEGRAM_TOKEN or not CHAT_ID:
        print("Falta configurar TELEGRAM_TOKEN o CHAT_ID.")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": mensaje,
        "parse_mode": "HTML",
    }
    resp = requests.post(url, json=payload, timeout=15)
    resp.raise_for_status()


def buscar_en_mercadolibre(termino):
    slug = urllib.parse.quote(termino.strip().lower().replace(" ", "-"))
    url = f"https://listado.mercadolibre.com.ar/{slug}"
    resp = requests.get(url, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    hallazgos = []
    for item in soup.select("li.ui-search-layout__item"):
        titulo_el = item.select_one("h2, a.poly-component__title, .ui-search-item__title")
        precio_el = item.select_one("span.andes-money-amount__fraction")
        link_el = item.select_one("a[href]")

        if not titulo_el or not precio_el or not link_el:
            continue

        titulo = titulo_el.get_text(strip=True)
        titulo_lower = titulo.lower()

        if any(palabra in titulo_lower for palabra in PALABRAS_EXCLUIDAS):
            continue

        precio = parsear_precio(precio_el.get_text(strip=True))
        link = link_el.get("href", "")

        if precio is not None and 25000 <= precio <= PRECIO_MAXIMO:
            hallazgos.append((titulo, precio, link))

    return hallazgos


def main():
    alertas = []
    for termino in BUSQUEDAS:
        try:
            resultados = buscar_en_mercadolibre(termino)
            for titulo, precio, link in resultados[:5]:
                precio_fmt = f"{precio:,}".replace(",", ".")
                alertas.append(f"• <b>{titulo}</b>\n  Precio: ${precio_fmt} ARS\n  {link}")
        except Exception as e:
            print(f"Error buscando {termino}: {e}")

    if alertas:
        cuerpo = "<b>Ofertas encontradas bajo $200.000 ARS:</b>\n\n" + "\n\n".join(alertas[:15])
        enviar_telegram(cuerpo)
    else:
        print("No se encontraron publicaciones bajo el límite en esta pasada.")


if __name__ == "__main__":
    main()
  

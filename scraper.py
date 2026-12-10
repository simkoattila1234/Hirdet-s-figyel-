import json
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
import requests

USERS_FILE = "users.json"
SEEN_FILE = "seen_ads.json"

EMAIL_SENDER = os.environ.get("EMAIL_SENDER")
EMAIL_PASSWORD = os.environ.get("EMAIL_PASSWORD")
SCRAPER_API_KEY = os.environ.get("SCRAPER_API_KEY")


def load_json(filename, default):
  if os.path.exists(filename):
    with open(filename, "r", encoding="utf-8") as f:
      try:
        return json.load(f)
      except Exception:
        return default
  return default


def save_json(filename, data):
  with open(filename, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)


def get_html_via_scraperapi(url, render=True):
  if not SCRAPER_API_KEY:
    print("FIGYELEM: Hiányzik a SCRAPER_API_KEY titok!")
    return ""
  payload = {
      "api_key": SCRAPER_API_KEY,
      "url": url,
      "render": "true" if render else "false",
      "country_code": "hu",
  }
  resp = requests.get("https://api.scraperapi.com/", params=payload, timeout=60)
  print(f"ScraperAPI státusz ({url}): {resp.status_code}")
  return resp.text


def get_html_via_browser(browser, url):
  context = browser.new_context(
      user_agent=(
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
          " (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
      ),
      locale="hu-HU",
      timezone_id="Europe/Budapest",
      viewport={"width": 1920, "height": 1080},
  )
  page = context.new_page()
  page.goto(url, wait_until="domcontentloaded", timeout=40000)
  page.wait_for_timeout(4000)
  # Megpróbáljuk elfogadni a süti (cookie) ablakot, ha felugrik
  try:
    page.locator("button:has-text('Elfogadom'), button:has-text('Rendben')").first.click(timeout=2000)
    page.wait_for_timeout(2000)
  except Exception:
    pass
  html = page.content()
  context.close()
  return html


def parse_agroinform(html):
  soup = BeautifulSoup(html, "html.parser")
  page_title = soup.title.get_text(strip=True) if soup.title else "Nincs cím"
  print(f"Agroinform oldal címe: {page_title}")

  ads = []
  seen_urls = set()

  for link in soup.find_all("a", href=True):
    href = link["href"]
    clean_url = href.split("?")[0].rstrip("/")
    if "/aprohirdetes_adatlap/" in clean_url:
      if not clean_url.startswith("http"):
        clean_url = "https://www.agroinform.hu" + clean_url
      title = link.get_text(" ", strip=True)
      if len(title) > 5 and clean_url not in seen_urls:
        seen_urls.add(clean_url)
        ads.append({
            "id": clean_url,
            "title": title,
            "url": clean_url,
            "source": "Agroinform",
        })

  print(f"Agroinform beolvasott hirdetések száma: {len(ads)}")
  return ads


def parse_agropark(html):
  soup = BeautifulSoup(html, "html.parser")
  ads = []
  seen_urls = set()

  for link in soup.find_all("a", href=True):
    href = link["href"]
    if "/hasznalt-gepek/" in href and href.count("/") >= 3:
      if not href.startswith("http"):
        href = "https://www.agropark.hu" + href
      clean_url = href.split("?")[0]
      title = link.get_text(" ", strip=True)
      if len(title) > 6 and clean_url not in seen_urls:
        seen_urls.add(clean_url)
        ads.append({
            "id": clean_url,
            "title": title,
            "url": clean_url,
            "source": "Agropark",
        })
  print(f"Agropark beolvasott hirdetések száma: {len(ads)}")
  return ads


def parse_jofogas(html):
  soup = BeautifulSoup(html, "html.parser")
  page_title = soup.title.get_text(strip=True) if soup.title else "Nincs cím"
  print(f"Jófogás oldal címe: {page_title}")

  ads = []
  seen_urls = set()
  all_links = soup.find_all("a", href=True)

  for link in all_links:
    href = link["href"]
    clean_url = href.split("#")[0].split("?")[0].rstrip("/")
    if not clean_url.startswith("http") and clean_url.startswith("/"):
      clean_url = "https://www.jofogas.hu" + clean_url

    last_part = clean_url.split("/")[-1]
    has_ad_id = any(
        part.isdigit() and len(part) >= 7
        for part in last_part.replace(".htm", "").replace("_", "-").split("-")
    )

    if "jofogas.hu/" in clean_url and (clean_url.endswith(".htm") or has_ad_id):
      title = link.get_text(" ", strip=True)
      if len(title) > 6 and clean_url not in seen_urls:
        seen_urls.add(clean_url)
        ads.append({
            "id": clean_url,
            "title": title,
            "url": clean_url,
            "source": "Jófogás",
        })

  if not ads:
    sample = [
        a["href"]
        for a in all_links
        if "mtz" in a["href"].lower() or "belarus" in a["href"].lower()
    ][:8]
    print(f"Jófogás minta linkek: {sample}")

  print(f"Jófogás beolvasott hirdetések száma: {len(ads)}")
  return ads


def parse_hasznaltauto(html):
  soup = BeautifulSoup(html, "html.parser")
  ads = []
  seen_urls = set()

  for link in soup.find_all("a", href=True):
    href = link["href"]
    if (
        "hasznaltauto.hu/" in href
        and "/talalatilista/" not in href
        and any(c.isdigit() for c in href.split("-")[-1])
    ):
      clean_url = href.split("#")[0].split("?")[0]
      title = link.get_text(" ", strip=True)
      if len(title) > 8 and clean_url not in seen_urls:
        seen_urls.add(clean_url)
        ads.append({
            "id": clean_url,
            "title": title,
            "url": clean_url,
            "source": "Használtautó.hu",
        })
  print(f"Használtautó.hu beolvasott hirdetések száma: {len(ads)}")
  return ads


def scrape_url(browser, source, url):
  if "..." in url:
    print(f"Kihagyva (hiányos példa link): {url}")
    return []
  try:
    s = source.lower()
    if "agroinform" in s:
      html = get_html_via_scraperapi(url, render=True)
      return parse_agroinform(html)
    elif "jofogas" in s or "jófogás" in s:
      html = get_html_via_browser(browser, url)
      return parse_jofogas(html)
    else:
      html = get_html_via_browser(browser, url)
      if "agropark" in s:
        return parse_agropark(html)
      elif "hasznaltauto" in s or "használtautó" in s:
        return parse_hasznaltauto(html)
      else:
        print(f"Ismeretlen forrás: {source}")
        return []
  except Exception as e:
    print(f"Hiba a(z) {source} lekérdezésekor: {e}")
    return []


def send_email(receiver_email, user_name, new_ads):
  if not EMAIL_SENDER or not EMAIL_PASSWORD:
    print("HIBA: Hiányzik az EMAIL_SENDER vagy EMAIL_PASSWORD titok!")
    return

  msg = MIMEMultipart("alternative")
  msg["Subject"] = f"🚜 Szia {user_name}! {len(new_ads)} új hirdetés érkezett!"
  msg["From"] = EMAIL_SENDER
  msg["To"] = receiver_email

  html_content = f"<h2>Szia {user_name}! Új találatok a kereséseidre:</h2><ul>"
  for ad in new_ads[:30]:
    html_content += (
        f"<li><b>[{ad['source']}]</b> <a href='{ad['url']}'>{ad['title']}</a></li>"
    )
  html_content += "</ul>"

  msg.attach(MIMEText(html_content, "html"))

  with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
    server.login(EMAIL_SENDER, EMAIL_PASSWORD)
    server.sendmail(EMAIL_SENDER, receiver_email, msg.as_string())
  print(f"SIKER: E-mail elküldve -> {receiver_email} ({len(new_ads)} db)")


def main():
  users = load_json(USERS_FILE, [])
  print(f"Betöltött felhasználók száma: {len(users)}")
  seen_data = load_json(SEEN_FILE, {})
  if not isinstance(seen_data, dict):
    seen_data = {}

  tiltott_szavak = ["új gép", "0 üzemóra", "0 üzemórás", "bemutató gép"]

  with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=False,
        args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
    )
    for user in users:
      email = user["email"]
      name = user.get("name", "Felhasználó")
      user_seen = set(seen_data.get(email, []))
      user_new_ads = []

      for search in user.get("searches", []):
        print(f"Keresés indítása ({name} - {search['source']}): {search['url']}")
        ads = scrape_url(browser, search["source"], search["url"])
        for ad in ads:
          cim_kisbetu = ad["title"].lower()
          if any(szo in cim_kisbetu for szo in tiltott_szavak):
            continue
          if ad["id"] not in user_seen:
            user_new_ads.append(ad)
            user_seen.add(ad["id"])

      if user_new_ads:
        send_email(email, name, user_new_ads)
        seen_data[email] = list(user_seen)
      else:
        print(f"{name}: nincs új hirdetés.")
    browser.close()

  save_json(SEEN_FILE, seen_data)


if __name__ == "__main__":
  main()

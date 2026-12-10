import json
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import requests
from bs4 import BeautifulSoup

USERS_FILE = "users.json"
SEEN_FILE = "seen_ads.json"

EMAIL_SENDER = os.environ.get("EMAIL_SENDER")
EMAIL_PASSWORD = os.environ.get("EMAIL_PASSWORD")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        " (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "hu-HU,hu;q=0.9,en;q=0.8",
}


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


def fetch_agroinform(url):
  resp = requests.get(url, headers=HEADERS, timeout=20)
  print(f"Agroinform státusz: {resp.status_code}")
  soup = BeautifulSoup(resp.text, "html.parser")
  ads = []
  seen_urls = set()

  for link in soup.find_all("a", href=True):
    href = link["href"]
    # Az Agroinform egyedi hirdetéseinek URL-jében szerepel az /aprohirdetes_gep/ és egy azonosító szám
    if "/aprohirdetes_gep/" in href and any(c.isdigit() for c in href):
      if not href.startswith("http"):
        href = "https://www.agroinform.hu" + href
      clean_url = href.split("?")[0]
      title = link.get_text(" ", strip=True)
      if len(title) > 8 and clean_url not in seen_urls:
        seen_urls.add(clean_url)
        ads.append({
            "id": clean_url,
            "title": title,
            "price": "Megnyitás az oldalon",
            "url": clean_url,
            "source": "Agroinform",
        })
  print(f"Agroinform beolvasott hirdetések száma: {len(ads)}")
  return ads


def fetch_agropark(url):
  resp = requests.get(url, headers=HEADERS, timeout=20)
  print(f"Agropark státusz: {resp.status_code}")
  soup = BeautifulSoup(resp.text, "html.parser")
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
            "price": "Megnyitás az oldalon",
            "url": clean_url,
            "source": "Agropark",
        })
  print(f"Agropark beolvasott hirdetések száma: {len(ads)}")
  return ads


def fetch_jofogas(url):
  resp = requests.get(url, headers=HEADERS, timeout=20)
  print(f"Jófogás státusz: {resp.status_code}")
  soup = BeautifulSoup(resp.text, "html.parser")
  ads = []
  seen_urls = set()

  for link in soup.find_all("a", href=True):
    href = link["href"]
    if "jofogas.hu/" in href and href.endswith(".htm"):
      clean_url = href.split("#")[0].split("?")[0]
      title = link.get_text(" ", strip=True)
      if len(title) > 8 and clean_url not in seen_urls:
        seen_urls.add(clean_url)
        ads.append({
            "id": clean_url,
            "title": title,
            "price": "Megnyitás az oldalon",
            "url": clean_url,
            "source": "Jófogás",
        })
  print(f"Jófogás beolvasott hirdetések száma: {len(ads)}")
  return ads


def scrape_url(source, url):
  try:
    s = source.lower()
    if "agroinform" in s:
      return fetch_agroinform(url)
    elif "agropark" in s:
      return fetch_agropark(url)
    elif "jofogas" in s or "jófogás" in s:
      return fetch_jofogas(url)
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
  for ad in new_ads[:30]:  # Egyszerre legfeljebb 30 találat egy levélben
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

  for user in users:
    email = user["email"]
    name = user.get("name", "Felhasználó")
    user_seen = set(seen_data.get(email, []))
    user_new_ads = []

    for search in user.get("searches", []):
      print(f"Keresés indítása ({name} - {search['source']}): {search['url']}")
      ads = scrape_url(search["source"], search["url"])
      for ad in ads:
        if ad["id"] not in user_seen:
          user_new_ads.append(ad)
          user_seen.add(ad["id"])

    if user_new_ads:
      send_email(email, name, user_new_ads)
      seen_data[email] = list(user_seen)
    else:
      print(f"{name}: nincs új hirdetés.")

  save_json(SEEN_FILE, seen_data)


if __name__ == "__main__":
  main()

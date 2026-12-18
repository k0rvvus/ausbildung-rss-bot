import os
import re
import time
import requests
from urllib.parse import unquote
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
}

# ---------------------------------------------------------------------------
# ПРОФИЛИ ПОИСКА
# Каждый профиль — это отдельный "бот": свои профессии, свой чат в Telegram,
# свой файл со списком уже отправленных вакансий.
# Чтобы добавить третий профиль, достаточно скопировать любой словарь ниже.
# ---------------------------------------------------------------------------
PROFILES = [
    {
        "name": "it",
        "label": "IT",
        # имя секрета GitHub с chat_id, куда слать вакансии этого профиля
        "chat_id_env": "TELEGRAM_CHAT_ID",
        # файл с историей (для IT оставлен прежний, чтобы не потерять историю)
        "sent_file": "sent_jobs.txt",
        # профессии: по каждой делается отдельный поиск на каждом сайте
        "keywords": ["Fachinformatiker/in"],
        "city": "Chemnitz",
        "city_full": "09111 Chemnitz, Sachsen",   # для arbeitsagentur
        "lat": "50.835",
        "lon": "12.922",
        "radius_km": 25,                          # arbeitsagentur
        "aubi_radius_km": 75,                     # aubi-plus
        # категория на aubi-plus; None = без фильтра по категории
        "aubi_plus_bereich": "it-und-edv",
        # имя секрета с RSS-ссылками Google Alerts (можно несколько через запятую)
        "alerts_env": "GOOGLE_ALERTS_RSS_URL",
    },
    {
        "name": "design",
        "label": "Дизайн",
        "chat_id_env": "TELEGRAM_CHAT_ID_DESIGN",
        "sent_file": "sent_jobs_design.txt",
        # ПРОВЕРЬТЕ и поправьте профессии под то, что ищет жена
        "keywords": ["Mediengestalter/in", "Grafikdesigner/in"],
        "city": "Chemnitz",
        "city_full": "09111 Chemnitz, Sachsen",
        "lat": "50.835",
        "lon": "12.922",
        "radius_km": 25,
        "aubi_radius_km": 75,
        # slug категории дизайна на aubi-plus я не знаю наверняка, поэтому
        # фильтр выключен; поиск идёт только по ключевым словам
        "aubi_plus_bereich": None,
        "alerts_env": "GOOGLE_ALERTS_RSS_URL_DESIGN",
    },
]


def clean_text(text):
    """Схлопывает пробелы/переносы, которые остаются после get_text()."""
    return re.sub(r"\s+", " ", text or "").strip()


# ---------------------------------------------------------------------------
# 1. arbeitsagentur.de
# ---------------------------------------------------------------------------
def parse_arbeitsagentur(profile):
    url = "https://www.arbeitsagentur.de/jobsuche/suche"
    vacancies = []
    seen = set()
    for keyword in profile["keywords"]:
        params = {
            "suchbereich": "ausbildung",
            "was": keyword,
            "wo": profile["city_full"],
            "umkreis": str(profile["radius_km"]),
        }
        try:
            res = requests.get(url, params=params, headers=HEADERS, timeout=20)
            print(f"[arbeitsagentur:{keyword}] status={res.status_code}, len={len(res.text)}")
            if res.status_code != 200:
                continue

            soup = BeautifulSoup(res.text, "html.parser")
            # каждая вакансия — <article class="ergebnisliste-item">
            for article in soup.find_all("article", class_="ergebnisliste-item"):
                a = article.find("a", href=re.compile(r"/jobsuche/jobdetail/"))
                if not a:
                    continue
                link = a["href"]
                if not link.startswith("http"):
                    link = "https://www.arbeitsagentur.de" + link
                if link in seen:
                    continue
                seen.add(link)

                titel_div = article.find("div", class_="titel-lane")
                firma_div = article.find("div", class_="firma-lane")

                title = clean_text(titel_div.get_text()) if titel_div else clean_text(a.get_text())
                title = re.sub(r"^\d+\.\s*", "", title)  # убираем "1. " в начале
                company = clean_text(firma_div.get_text()) if firma_div else "Не указана"

                ort_span = article.find("span", id=re.compile(r"eintrag-\d+-arbeitsort"))
                date_li = article.find("li", class_="eintrittsdatum-tag")
                gehalt_li = article.find("li", class_="gehalt-tag")

                location = clean_text(ort_span.get_text()) if ort_span else ""
                location = re.sub(r"^Arbeitsort:\s*", "", location)
                start_date = clean_text(date_li.get_text()) if date_li else ""
                salary = clean_text(gehalt_li.get_text()) if gehalt_li else ""

                if not title:
                    continue

                vacancies.append({
                    "title": f"[Arbeitsagentur] {title}",
                    "link": link,
                    "company": company,
                    "location": location,
                    "start_date": start_date,
                    "salary": salary,
                })
        except Exception as e:
            print(f"[arbeitsagentur:{keyword}] Ошибка: {e}")
    return vacancies


# ---------------------------------------------------------------------------
# 2. ausbildung.de
# ---------------------------------------------------------------------------
def parse_ausbildung_de(profile):
    url = "https://www.ausbildung.de/suche/"
    vacancies = []
    seen = set()
    for keyword in profile["keywords"]:
        params = {
            "search": f"{keyword}-|{profile['city']}",
            "apprenticeshipType": ["Ausbildung", "Schulische und duale Ausbildung"],
        }
        try:
            res = requests.get(url, params=params, headers=HEADERS, timeout=20)
            print(f"[ausbildung.de:{keyword}] status={res.status_code}, len={len(res.text)}")
            if res.status_code != 200:
                continue

            soup = BeautifulSoup(res.text, "html.parser")
            for a in soup.find_all("a", href=re.compile(r"^/stellen/")):
                link = a["href"]
                if not link.startswith("http"):
                    link = "https://www.ausbildung.de" + link
                if link in seen:
                    continue
                seen.add(link)

                title_el = a.find(attrs={"data-testid": "jp-title"})
                company_el = a.find(attrs={"data-testid": "jp-customer"})
                branches_el = a.find(attrs={"data-testid": "jp-branches"})
                starting_el = a.find(attrs={"data-testid": "jp-starting-at"})
                vacancies_el = a.find(attrs={"data-testid": "jp-vacancies"})

                title = clean_text(title_el.get_text()) if title_el else ""
                company = clean_text(company_el.get_text()) if company_el else "Не указана"
                company = re.sub(r"^bei\s*", "", company)  # убираем "bei " в начале
                location = clean_text(branches_el.get_text()) if branches_el else ""
                start_date = clean_text(starting_el.get_text()) if starting_el else ""
                places = clean_text(vacancies_el.get_text()) if vacancies_el else ""

                if not title:
                    continue

                vacancies.append({
                    "title": f"[Ausbildung.de] {title}",
                    "link": link,
                    "company": company,
                    "location": location,
                    "start_date": start_date,
                    "places": places,
                })
        except Exception as e:
            print(f"[ausbildung.de:{keyword}] Ошибка: {e}")
    return vacancies


# ---------------------------------------------------------------------------
# 3. aubi-plus.de
# ---------------------------------------------------------------------------
def parse_aubi_plus(profile):
    url = "https://www.aubi-plus.de/suchmaschine/suche/"
    vacancies = []
    seen = set()
    for keyword in profile["keywords"]:
        params = {
            "fLand[]": "deutschland",
            "s[]": "relevanz",
            "aSuggest": f"{profile['city']} ({profile['city']}, Deutschland)",
            "aSuggestLat": profile["lat"],
            "aSuggestLon": profile["lon"],
            "mSuggest": keyword,
            "fGeo": str(profile["aubi_radius_km"]),
            "s": "relevanz",
            "anzahl": "10",
            "fBptl": "0",
            "fBlitzbewerbung": "0",
        }
        if profile.get("aubi_plus_bereich"):
            params["fBereich[]"] = profile["aubi_plus_bereich"]

        try:
            res = requests.get(url, params=params, headers=HEADERS, timeout=20)
            print(f"[aubi-plus:{keyword}] status={res.status_code}, len={len(res.text)}")
            if res.status_code != 200:
                continue

            soup = BeautifulSoup(res.text, "html.parser")
            # каждая карточка вакансии — <a class="stretched-link" href="/ausbildung/...">
            for a in soup.find_all("a", class_="stretched-link", href=re.compile(r"^/ausbildung/")):
                link = a["href"]
                if not link.startswith("http"):
                    link = "https://www.aubi-plus.de" + link
                if link in seen:
                    continue
                seen.add(link)

                title = clean_text(a.get_text())
                if not title:
                    continue

                company = "Не указана"
                location = ""
                start_date = ""
                card = a.find_parent("div", class_="row")
                if card:
                    for col in card.find_all("div", class_="col-12"):
                        if col.find("h2") is None and col.find("i") is None:
                            span = col.find("span")
                            if span:
                                company = clean_text(span.get_text())
                                break

                    loc_icon = card.find("i", class_=re.compile(r"fa-location-dot"))
                    if loc_icon:
                        loc_span = loc_icon.find_next("span")
                        if loc_span:
                            location = clean_text(loc_span.get_text())

                    date_icon = card.find("i", class_=re.compile(r"fa-calendar-days"))
                    if date_icon:
                        date_span = date_icon.find_next("span")
                        if date_span:
                            start_date = clean_text(date_span.get_text())

                vacancies.append({
                    "title": f"[Aubi-Plus] {title}",
                    "link": link,
                    "company": company,
                    "location": location,
                    "start_date": start_date,
                })
        except Exception as e:
            print(f"[aubi-plus:{keyword}] Ошибка: {e}")
    return vacancies


# ---------------------------------------------------------------------------
# 4. Весь интернет — через RSS-каналы Google Alerts
#    В секрете профиля можно хранить несколько RSS-ссылок через запятую.
# ---------------------------------------------------------------------------
def parse_google_alerts(profile):
    raw = os.environ.get(profile["alerts_env"], "")
    feed_urls = [u for u in re.split(r"[,\s]+", raw) if u]
    if not feed_urls:
        print(f"[google-alerts:{profile['name']}] {profile['alerts_env']} не задан — пропускаем")
        return []

    vacancies = []
    seen = set()
    for i, feed_url in enumerate(feed_urls, start=1):
        try:
            res = requests.get(feed_url, headers=HEADERS, timeout=20)
            print(f"[google-alerts:{profile['name']} #{i}] status={res.status_code}, len={len(res.text)}")
            if res.status_code != 200:
                continue

            soup = BeautifulSoup(res.text, "xml")
            for entry in soup.find_all("entry"):
                link_tag = entry.find("link")
                title_tag = entry.find("title")
                if not link_tag or not link_tag.get("href"):
                    continue

                link = link_tag["href"]
                # Google Alerts заворачивает реальную ссылку в редирект-URL
                m = re.search(r"[?&]url=([^&]+)", link)
                if m:
                    link = unquote(m.group(1))

                if link in seen:
                    continue
                seen.add(link)

                title = (clean_text(BeautifulSoup(title_tag.get_text(), "html.parser").get_text())
                         if title_tag else link)
                domain = re.sub(r"^https?://(www\.)?", "", link).split("/")[0]

                vacancies.append({
                    "title": f"[{domain}] {title}",
                    "link": link,
                    "company": "См. по ссылке",
                })
        except Exception as e:
            print(f"[google-alerts:{profile['name']} #{i}] Ошибка: {e}")
    return vacancies


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------
def send_to_telegram(text, chat_id):
    token = os.environ.get("TELEGRAM_TOKEN")

    if not token or not chat_id:
        print("Ошибка: Секреты Telegram не найдены")
        return

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
               "disable_web_page_preview": False}

    try:
        response = requests.post(url, json=payload, timeout=10)
        print(f"--- Отправка в Telegram (Чат ID: {chat_id}) ---")
        print(f"Статус-код ответа: {response.status_code}")
        print(f"Ответ от API: {response.text}")
        print("---------------------------------------------")
    except Exception as e:
        print(f"Системная ошибка при отправке в ТГ: {e}")


# ---------------------------------------------------------------------------
# Запуск одного профиля
# ---------------------------------------------------------------------------
def run_profile(profile, is_manual_run):
    name = profile["name"]
    chat_id = os.environ.get(profile["chat_id_env"])
    print(f"\n===== Профиль: {profile['label']} ({name}) =====")

    if not chat_id:
        print(f"[{name}] Секрет {profile['chat_id_env']} не задан — профиль пропущен")
        return

    all_jobs = (
        parse_arbeitsagentur(profile)
        + parse_ausbildung_de(profile)
        + parse_aubi_plus(profile)
        + parse_google_alerts(profile)
    )
    print(f"[{name}] Всего найдено вакансий на сайтах: {len(all_jobs)}")

    sent_jobs_file = profile["sent_file"]
    if os.path.exists(sent_jobs_file):
        with open(sent_jobs_file, "r", encoding="utf-8") as f:
            sent_links = set(f.read().splitlines())
    else:
        sent_links = set()

    new_links = []
    new_set = set()
    for job in all_jobs:
        link = job["link"]
        if link in sent_links or link in new_set:
            continue

        extra_lines = []
        if job.get("location"):
            extra_lines.append(f"Город: {job['location']}")
        if job.get("start_date"):
            extra_lines.append(f"Начало: {job['start_date']}")
        if job.get("salary"):
            extra_lines.append(f"Зарплата: {job['salary']}")
        if job.get("places"):
            extra_lines.append(f"Мест: {job['places']}")

        extra_text = ("\n" + "\n".join(extra_lines)) if extra_lines else ""

        message = (f"<b>{job['title']}</b>\n\n"
                   f"Компания: {job['company']}"
                   f"{extra_text}\n"
                   f"Ссылка: {link}")
        send_to_telegram(message, chat_id)
        time.sleep(1.1)  # лимит Telegram: ~1 сообщение/сек на чат
        new_links.append(link)
        new_set.add(link)
        print(f"[{name}] Отправлено в ТГ: {job['title']}")

    if new_links:
        with open(sent_jobs_file, "a", encoding="utf-8") as f:
            for link in new_links:
                f.write(link + "\n")
        print(f"[{name}] Отправлено новых вакансий: {len(new_links)}")
    else:
        if is_manual_run:
            send_to_telegram(
                f"✅ Тест пройден успешно ({profile['label']}). Новых вакансий нет.", chat_id)
        else:
            send_to_telegram(
                f"Новых вакансий не найдено ({profile['label']}).", chat_id)
        print(f"[{name}] Новых вакансий не найдено.")


if __name__ == "__main__":
    print("Сбор вакансий...")
    # GitHub Actions: 'workflow_dispatch' — ручной запуск, 'schedule' — по расписанию
    is_manual_run = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"

    for profile in PROFILES:
        try:
            run_profile(profile, is_manual_run)
        except Exception as e:
            # ошибка в одном профиле не должна ломать остальные
            print(f"[{profile['name']}] Критическая ошибка профиля: {e}")

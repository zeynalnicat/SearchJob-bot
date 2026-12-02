
import asyncio
import httpx
from bs4 import BeautifulSoup

HELLOJOB_URL = "https://www.hellojob.az"
GLORRI_URL = "https://jobs.glorri.az"

HEADERS = {
    "User-Agent": "Mozilla/5.0"
}


# HELLOJOB SCRAPER

def parse_hellojob(html):
    soup = BeautifulSoup(html, "html.parser")

    jobs = []

    for a in soup.find_all("a", href=True):

        url = HELLOJOB_URL + a["href"] if a["href"].startswith("/") else a["href"]

        if "/vakansiya/" not in url:
            continue

        title = a.get_text(strip=True)

        if not title:
            continue

        salary_element = a.find(
            "div", class_="vacancies__price"
        )

        salary = salary_element.get_text(strip=True) if salary_element else ""

        jobs.append({
            "title": title,
            "company": "",
            "salary": salary,
            "date": "",
            "url": url,
            "source": "hellojob.az"
        })

    return jobs


async def fetch_hellojob():

    async with httpx.AsyncClient(headers=HEADERS) as client:

        response = await client.get(
            HELLOJOB_URL + "/vakansiyalar"
        )

        soup = BeautifulSoup(response.text, "html.parser")

        return parse_hellojob(response.text)


# GLORRI SCRAPER

def parse_glorri(html):
    soup = BeautifulSoup(html, "html.parser")

    jobs = []

    for a in soup.find_all("a", href=True):

        url = a["href"]

        if "/vacancies/" not in url:
            continue

        title = a.get_text(strip=True)

        if not title:
            continue

        if url.startswith("/"):
            url = GLORRI_URL + url

        jobs.append({
            "title": title,
            "company": "",
            "salary": "",
            "date": "",
            "url": url,
            "source": "glorri.az"
        })

    return jobs


async def fetch_glorri():

    async with httpx.AsyncClient(headers=HEADERS) as client:

        response = await client.get(GLORRI_URL)

        return parse_glorri(response.text)


# SEARCH VACANCIES

async def search(keyword):

    hellojob_jobs = await fetch_hellojob()
    glorri_jobs = await fetch_glorri()

    all_jobs = hellojob_jobs + glorri_jobs

    results = []

    for job in all_jobs:

        if keyword.lower() in job["title"].lower():
            results.append(job)

    return results


# TEST

async def main():

    jobs = await search("Android")

    for job in jobs:
        print(job)


if __name__ == "__main__":
    asyncio.run(main())

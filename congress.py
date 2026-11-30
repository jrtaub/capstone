"""Fetches bill data from official sources: the Congress.gov API (Library of
Congress) and the GovInfo search API (U.S. Government Publishing Office).

Every link CivicPathAI shows comes from this module, never from the AI model,
and every link is checked against OFFICIAL_DOMAINS before it is used.
"""
from __future__ import annotations

import html
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

import requests

API_BASE = "https://api.congress.gov/v3"
GOVINFO_SEARCH = "https://api.govinfo.gov/search"
CURRENT_CONGRESS = 119  # Jan 2025 - Jan 2027
OLDEST_CONGRESS = 103  # GovInfo's bill collection starts in 1993
# What CivicPathAI covers: "all" for every federal bill, or "education" for
# bills about education, students, and schools from kindergarten through college.
# Set CIVICPATH_FOCUS in .env (or Streamlit Secrets) to change it.
FOCUS = os.environ.get("CIVICPATH_FOCUS", "all").strip().lower()
POLICY_AREA = "Education"
# CivicPathAI covers kindergarten through college. A bill outside the Education
# policy area still counts if its official subjects or title mention one of
# these. School meal bills, for example, are usually filed under "Agriculture
# and Food", and student loan bills often under "Taxation" or "Finance".
EDUCATION_WORDS = re.compile(
    r"educat|school|student|pupil|teacher|educator|principal|classroom|curricul|"
    r"kindergarten|elementary|secondary|homeschool|charter|"
    r"college|universit|campus|undergraduate|graduate|postsecondary|community college|"
    r"hbcu|historically black|tribal college|minority-serving|hispanic-serving|"
    r"tuition|pell|fafsa|financial aid|scholarship|student loan|loan forgiveness|work-study|"
    r"special education|individuals with disabilities education|title ix|ferpa|"
    r"career and technical|vocational|literacy|academ|child nutrition|head start",
    re.IGNORECASE,
)

# Only links on these official U.S. government domains are ever shown or fetched.
OFFICIAL_DOMAINS = {
    "congress.gov",
    "www.congress.gov",
    "api.congress.gov",
    "govinfo.gov",
    "www.govinfo.gov",
    "house.gov",
    "www.house.gov",
    "senate.gov",
    "www.senate.gov",
    "ed.gov",
    "www.ed.gov",
    "usa.gov",
    "www.usa.gov",
}

# Congress.gov API bill type -> (display label, congress.gov URL slug)
BILL_TYPES = {
    "hr": ("H.R.", "house-bill"),
    "s": ("S.", "senate-bill"),
    "hres": ("H.Res.", "house-resolution"),
    "sres": ("S.Res.", "senate-resolution"),
    "hjres": ("H.J.Res.", "house-joint-resolution"),
    "sjres": ("S.J.Res.", "senate-joint-resolution"),
    "hconres": ("H.Con.Res.", "house-concurrent-resolution"),
    "sconres": ("S.Con.Res.", "senate-concurrent-resolution"),
}

# Links shown with every bill so readers can follow up on their own.
CIVIC_LINKS = [
    {"label": "Find your U.S. Representative", "url": "https://www.house.gov/representatives/find-your-representative"},
    {"label": "Contact your U.S. Senators", "url": "https://www.senate.gov/senators/senators-contact.htm"},
    {"label": "U.S. Department of Education", "url": "https://www.ed.gov/"}
    if FOCUS == "education"
    else {"label": "Find the federal agency for a topic (USA.gov)", "url": "https://www.usa.gov/agency-index"},
    {"label": "How a bill becomes law (Congress.gov)", "url": "https://www.congress.gov/legislative-process"},
]

MAX_BILL_TEXT_CHARS = 400_000  # roughly 100k tokens


class CongressError(Exception):
    pass


class NotEducationBill(Exception):
    def __init__(self, policy_area: str | None):
        self.policy_area = policy_area
        super().__init__(policy_area)


def is_official(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme == "https" and (parsed.hostname or "").lower() in OFFICIAL_DOMAINS


def _official_or_none(url: str | None) -> str | None:
    return url if url and is_official(url) else None


def parse_bill_id(text: str) -> tuple[str, int]:
    """Turns input like 'H.R. 1234', 'hr1234' or 'S 55' into ('hr', 1234)."""
    cleaned = re.sub(r"[\s.]", "", text.lower())
    match = re.fullmatch(r"(hconres|sconres|hjres|sjres|hres|sres|hr|s)(\d{1,5})", cleaned)
    if not match:
        raise ValueError(
            "Enter a bill number like H.R. 1234 or S. 567."
        )
    return match.group(1), int(match.group(2))


def package_to_bill(package_id: str) -> tuple[int, str, int] | None:
    """'BILLS-119hr1967ih' -> (119, 'hr', 1967)."""
    match = re.fullmatch(r"BILLS-(\d+)([a-z]+?)(\d+)[a-z]+", package_id)
    if not match or match.group(2) not in BILL_TYPES:
        return None
    return int(match.group(1)), match.group(2), int(match.group(3))


def bill_label(bill_type: str, number: int) -> str:
    return f"{BILL_TYPES[bill_type][0]} {number}"


def ordinal(n: int) -> str:
    if n % 100 in (11, 12, 13):
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"


def congress_years(congress: int) -> str:
    start = 1789 + 2 * (congress - 1)
    return f"{start}–{start + 1}"


def bill_page_url(congress: int, bill_type: str, number: int) -> str:
    return f"https://www.congress.gov/bill/{ordinal(congress)}-congress/{BILL_TYPES[bill_type][1]}/{number}"


class CongressClient:
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.environ.get("CONGRESS_API_KEY")
        if not self.api_key:
            raise CongressError("CONGRESS_API_KEY is not set. See README.md.")
        self.session = requests.Session()
        self._detail_cache: dict[tuple, dict] = {}
        self._recent_cache: tuple[float, list] | None = None

    def _get(self, path: str, **params) -> dict:
        params.update({"api_key": self.api_key, "format": "json"})
        try:
            resp = self.session.get(f"{API_BASE}{path}", params=params, timeout=30)
        except requests.RequestException as e:
            raise CongressError(f"Could not reach Congress.gov: {e.__class__.__name__}") from e
        if resp.status_code == 404:
            raise CongressError("That bill was not found on Congress.gov.")
        if resp.status_code == 429:
            raise CongressError("Congress.gov rate limit reached. Try again in a little while.")
        if not resp.ok:
            raise CongressError(f"Congress.gov returned an error ({resp.status_code}).")
        return resp.json()

    def bill_detail(self, congress: int, bill_type: str, number: int) -> dict:
        key = (congress, bill_type, number)
        if key not in self._detail_cache:
            self._detail_cache[key] = self._get(f"/bill/{congress}/{bill_type}/{number}")["bill"]
        return self._detail_cache[key]

    def subjects(self, congress: int, bill_type: str, number: int) -> list[str]:
        data = self._get(f"/bill/{congress}/{bill_type}/{number}/subjects", limit=250)
        return [s["name"] for s in data.get("subjects", {}).get("legislativeSubjects", [])]

    def is_education(self, congress: int, bill_type: str, number: int) -> bool:
        detail = self.bill_detail(congress, bill_type, number)
        if (detail.get("policyArea") or {}).get("name") == POLICY_AREA:
            return True
        if EDUCATION_WORDS.search(detail.get("title") or ""):
            return True
        return any(EDUCATION_WORDS.search(s) for s in self.subjects(congress, bill_type, number))

    def latest_summary(self, congress: int, bill_type: str, number: int) -> dict | None:
        summaries = self._get(f"/bill/{congress}/{bill_type}/{number}/summaries").get("summaries", [])
        summaries.sort(key=lambda s: s.get("updateDate", ""))
        return summaries[-1] if summaries else None

    def search(
        self, phrases: list[str], congresses: list[int], limit: int = 10
    ) -> list[tuple[int, str, int]]:
        """Full-text search of bills on GovInfo in the given Congresses.

        Returns up to `limit` distinct bills, most relevant first.
        """
        quoted = " or ".join('"' + p.replace('"', "") + '"' for p in phrases if p.strip())
        congresses = sorted(
            {c for c in congresses if OLDEST_CONGRESS <= c <= CURRENT_CONGRESS}
        ) or [CURRENT_CONGRESS]
        if not quoted:
            return []
        body = {
            "query": (
                f"collection:(BILLS) and congress:({' or '.join(map(str, congresses))}) "
                f"and ({quoted})"
            ),
            "pageSize": "40",
            "offsetMark": "*",
            "sorts": [{"field": "score", "sortOrder": "DESC"}],
        }
        try:
            resp = self.session.post(
                GOVINFO_SEARCH, params={"api_key": self.api_key}, json=body, timeout=30
            )
        except requests.RequestException as e:
            raise CongressError(f"Could not reach GovInfo: {e.__class__.__name__}") from e
        if resp.status_code == 429:
            raise CongressError("GovInfo rate limit reached. Try again in a little while.")
        if not resp.ok:
            raise CongressError(f"GovInfo search returned an error ({resp.status_code}).")

        bills: list[tuple[int, str, int]] = []
        for result in resp.json().get("results", []):
            bill = package_to_bill(result.get("packageId", ""))
            if bill and bill not in bills:
                bills.append(bill)
            if len(bills) == limit:
                break
        return bills

    def brief(self, congress: int, bill_type: str, number: int) -> dict:
        """Short version of a bill for search results."""
        detail = self.bill_detail(congress, bill_type, number)
        summary = self.latest_summary(congress, bill_type, number)
        page = bill_page_url(congress, bill_type, number)
        return {
            "id": f"{congress}-{bill_type}{number}",
            "bill": f"{bill_type}{number}",
            "congress": congress,
            "congress_label": f"{ordinal(congress)} Congress, {congress_years(congress)}",
            "label": bill_label(bill_type, number),
            "title": detail.get("title"),
            "introduced": detail.get("introducedDate"),
            "latest_action": detail.get("latestAction") or {},
            "summary": html_to_text(summary["text"]) if summary else None,
            "links": [
                {"label": "Bill page on Congress.gov", "url": page},
                {"label": "Full bill text", "url": f"{page}/text"},
                {"label": "Every action taken on this bill", "url": f"{page}/all-actions"},
            ],
        }

    def get_bill(self, congress: int, bill_type: str, number: int) -> dict:
        """Everything needed to explain one bill.

        In education-only mode, raises NotEducationBill for bills on other topics.
        """
        detail = self.bill_detail(congress, bill_type, number)
        if FOCUS == "education" and not self.is_education(congress, bill_type, number):
            raise NotEducationBill((detail.get("policyArea") or {}).get("name"))

        latest_summary = self.latest_summary(congress, bill_type, number)

        text_versions = self._get(f"/bill/{congress}/{bill_type}/{number}/text").get("textVersions", [])
        bill_text, text_truncated, text_url, pdf_url = None, False, None, None
        if text_versions:
            # The API lists the newest version first.
            for fmt in text_versions[0].get("formats", []):
                if fmt.get("type") == "Formatted Text":
                    text_url = _official_or_none(fmt.get("url"))
                elif fmt.get("type") == "PDF":
                    pdf_url = _official_or_none(fmt.get("url"))
            if text_url:
                bill_text = self._fetch_text(text_url)
                if bill_text and len(bill_text) > MAX_BILL_TEXT_CHARS:
                    bill_text = bill_text[:MAX_BILL_TEXT_CHARS]
                    text_truncated = True

        sponsors = [
            f"{s.get('fullName')}" for s in detail.get("sponsors", []) if s.get("fullName")
        ]
        page = bill_page_url(congress, bill_type, number)
        links = [
            {"label": "Bill page on Congress.gov", "url": page},
            {"label": "Full bill text", "url": text_url or f"{page}/text"},
            {"label": "Every action taken on this bill", "url": f"{page}/all-actions"},
            {"label": "Cosponsors", "url": f"{page}/cosponsors"},
        ]
        if pdf_url:
            links.insert(2, {"label": "Bill text (PDF)", "url": pdf_url})
        links += CIVIC_LINKS

        return {
            "congress": congress,
            "type": bill_type,
            "number": number,
            "label": bill_label(bill_type, number),
            "title": detail.get("title"),
            "introduced": detail.get("introducedDate"),
            "sponsors": sponsors,
            "latest_action": detail.get("latestAction") or {},
            "update_date": detail.get("updateDateIncludingText") or detail.get("updateDate"),
            "summary_html": latest_summary.get("text") if latest_summary else None,
            "summary_stage": latest_summary.get("actionDesc") if latest_summary else None,
            "bill_text": bill_text,
            "text_truncated": text_truncated,
            "links": [link for link in links if is_official(link["url"])],
        }

    def _fetch_text(self, url: str) -> str | None:
        if not is_official(url):
            return None
        try:
            resp = self.session.get(url, timeout=60)
            resp.raise_for_status()
        except requests.RequestException:
            return None
        return html_to_text(resp.text)

    def recent_education_bills(self, scan: int = 150) -> list[dict]:
        """Recently updated bills whose policy area is Education or whose title is about schooling.

        The API can't filter by policy area, so this checks the most recently
        updated bills one by one and caches the result for an hour.
        """
        if self._recent_cache and time.time() - self._recent_cache[0] < 3600:
            return self._recent_cache[1]

        listing = self._get(
            f"/bill/{CURRENT_CONGRESS}", sort="updateDate desc", limit=min(scan, 250)
        ).get("bills", [])
        listing = [b for b in listing if b.get("type", "").lower() in BILL_TYPES]

        def check(item):
            bill_type, number = item["type"].lower(), int(item["number"])
            try:
                detail = self.bill_detail(int(item["congress"]), bill_type, number)
            except CongressError:
                return None
            in_scope = (detail.get("policyArea") or {}).get("name") == POLICY_AREA or bool(
                EDUCATION_WORDS.search(detail.get("title") or "")
            )
            if not in_scope:
                return None
            return {
                "id": f"{bill_type}{number}",
                "label": bill_label(bill_type, number),
                "title": item.get("title"),
                "latest_action": (item.get("latestAction") or {}).get("text"),
                "action_date": (item.get("latestAction") or {}).get("actionDate"),
            }

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = [r for r in pool.map(check, listing) if r]
        self._recent_cache = (time.time(), results)
        return results


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = html.unescape(raw)
    raw = re.sub(r"[ \t]+", " ", raw)
    return re.sub(r"\n\s*\n+", "\n\n", raw).strip()

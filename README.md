# CivicPathAI

Federal education bills explained in plain English, with links to official sources only.

## How it works

Someone asks a question in their own words, like *"Is there a bill about mandated school lunches?"*

1. **Understand the question.** Claude checks that it's about education, students, or schools from kindergarten through college, picks search phrases (for example "school lunch", "school meals"), and decides which years to search: current bills by default, or earlier Congresses back to 1993 if the question asks about the past.
2. **Search official records.** Those phrases are searched across the full text of every bill in those Congresses using the [GovInfo search API](https://api.govinfo.gov/docs/) from the U.S. Government Publishing Office.
3. **Look up official details.** For each match, the [Congress.gov API](https://api.congress.gov/) (Library of Congress) supplies the title, status, and official summary.
4. **Answer in plain English.** Claude (Haiku through the CENT portal, or Opus through the Anthropic API) writes a short answer, then lists only the bills that are really about K–college education and match the question, each with a simple explanation and where it stands. It can only pick from bills the official search found, so it can't make one up.
5. **Full breakdown.** Clicking "Full plain-English breakdown" reads the whole bill text and adds key points, who it affects, and a jargon glossary.

People can also type a bill number like `H.R. 1234` directly. A bill counts as in scope if Congress.gov files it under Education, or its official subjects or title mention schools, students, teachers, colleges, financial aid and similar topics (`EDUCATION_WORDS` in `congress.py`). That catches bills filed elsewhere, such as school meals under "Agriculture and Food".

**Official links only.** The AI never writes links. Every link comes from government data or a fixed list of official sites, and is checked against an allowlist of `.gov` domains in `congress.py`. If the AI writes a web address anyway, the app removes it.

Full explanations are saved in `cache/`, so each version of a bill is only sent to Claude once.

## Setup

You need **Python 3.10 or newer** (`python3 --version`), a Congress.gov key, and one AI key.

- **Congress.gov API key** (free): sign up at https://api.congress.gov/sign-up/. The same key also works for GovInfo search.
- **AI key, one of:**
  - **CENT IoT Portal key** (free for SU iSchool students): copy it from the Home page of https://portal.app.cent-su.org. CivicPathAI then uses Claude Haiku through the portal. Limits: 250 requests a day (cached repeats don't count), and about 4,000 tokens per request, so full breakdowns of long bills use the official summary plus the first part of the text.
  - **Anthropic API key** (pay-as-you-go): from https://platform.claude.com/. CivicPathAI then uses Claude Opus with the whole bill text.

```bash
cd civicpath
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # then open .env and paste in your keys
python app.py
```

Open http://localhost:5050 in your browser.

Each question uses 2 AI requests and each full breakdown uses 1, so the CENT limit covers roughly 100 questions a day.

## Files

| File | What it does |
|---|---|
| `app.py` | The web server: `/api/ask` (questions), `/api/explain` (one bill), `/api/recent` |
| `congress.py` | Congress.gov and GovInfo clients, education filter, official-link allowlist |
| `explainer.py` | The instructions for Claude and the explanation format |
| `llm.py` | Connects to Claude through the CENT portal or the Anthropic API |
| `templates/index.html`, `static/` | The website |

## Ideas for later

- Add other policy areas, or a state's legislature
- Let readers ask follow-up questions about a bill
- A reading-level switch (simple / standard / detailed)
- Translations, for example Spanish
- Weekly email digest of new education bills

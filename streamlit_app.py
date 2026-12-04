"""CivicPathAI as a Streamlit app, for Streamlit Community Cloud.

Uses the same search and AI code as the Flask site (congress.py, explainer.py,
llm.py). Run locally with:  streamlit run streamlit_app.py
"""
from __future__ import annotations

import datetime
import os
from concurrent.futures import ThreadPoolExecutor

import streamlit as st
from dotenv import load_dotenv


load_dotenv(".env")
try:
    for name in ("CONGRESS_API_KEY", "CENT_API_KEY", "CENT_MODEL", "ANTHROPIC_API_KEY", "AI_PROVIDER"):
        if name in st.secrets:
            os.environ.setdefault(name, str(st.secrets[name]))
except FileNotFoundError:
    pass  

from congress import CIVIC_LINKS, CURRENT_CONGRESS, CongressClient, CongressError, NotEducationBill, parse_bill_id  # noqa: E402
from explainer import ExplainError, answer_question, explain_bill, plan_search  # noqa: E402
from llm import LLMError, make_llm  
from pipeline import save_bills, save_explanation


QUESTIONS_PER_VISITOR = 15
AI_REQUESTS_PER_DAY = 220
SEARCH_LINK = {"label": "Search all bills on Congress.gov", "url": "https://www.congress.gov/search"}
NO_MATCH = (
    "I couldn't find a federal bill about that. Try different words, mention a year, "
    "or search every bill yourself on Congress.gov."
)

st.set_page_config(page_title="CivicPathAI", page_icon="📘", layout="centered")


@st.cache_resource
def services():
    return CongressClient(), make_llm()


@st.cache_resource
def daily_usage() -> dict:
    """AI requests made today, shared by every visitor."""
    return {"date": datetime.date.today(), "count": 0}


class DailyLimitReached(Exception):
    pass


def use_ai_requests(n: int) -> None:
    """Counts AI requests. Called only when an answer isn't already saved."""
    usage = daily_usage()
    if usage["date"] != datetime.date.today():
        usage.update(date=datetime.date.today(), count=0)
    if usage["count"] + n > AI_REQUESTS_PER_DAY:
        raise DailyLimitReached
    usage["count"] += n



@st.cache_data(ttl=86_400, show_spinner=False)
def ask(question: str) -> dict:
    congress, llm = services()
    use_ai_requests(2)
    plan = plan_search(llm, question)
    if not plan["about_education"]:
        return {"answer": plan["off_topic_reply"], "bills": [], "links": [SEARCH_LINK]}
    def safe_brief(found):
        try:
            return congress.brief(*found)
        except CongressError:
            return None

    
    with ThreadPoolExecutor(max_workers=5) as pool:
        candidates = [b for b in pool.map(safe_brief, congress.search(plan["search_phrases"], plan["congresses"])) if b]
    if not candidates:
        return {"answer": NO_MATCH, "bills": [], "links": [SEARCH_LINK]}
    result = answer_question(llm, question, candidates)
    by_id = {c["id"]: c for c in candidates}
    bills = [{**by_id[b["id"]], **b} for b in result["bills"] if b["id"] in by_id]
    # Newest bills first: by date introduced, then by date of the latest action.
    bills.sort(
        key=lambda b: (b.get("introduced") or "", b["latest_action"].get("actionDate") or ""),
        reverse=True,
    )
    if not bills:
        return {"answer": NO_MATCH, "bills": [], "links": [SEARCH_LINK]}
    return {"answer": result["answer"], "bills": bills, "links": CIVIC_LINKS}

@st.cache_data(ttl=86_400, show_spinner=False)
def breakdown(congress_num: int, bill_type: str, number: int) -> dict:
    congress, llm = services()
    bill = congress.get_bill(congress_num, bill_type, number)
    use_ai_requests(1)
    explanation = explain_bill(llm, bill)
    return {"bill": {k: v for k, v in bill.items() if k != "bill_text"}, "explanation": explanation}


def link_list(links: list[dict]) -> None:
    st.markdown("\n".join(f"- [{link['label']}]({link['url']})" for link in links))


def show_answer(data: dict) -> None:
    st.markdown(f"#### {data['answer']}")
    for i, b in enumerate(data["bills"]):
        with st.container(border=True):
            st.markdown(f"**{b['label']}: {b['title']}**")
            st.caption(b["congress_label"])
            st.write(b["simple_explanation"])
            st.caption(b["why_it_matches"])
            st.markdown(f"**Where it stands:** {b['status']}")
            link_list(b["links"])
            if st.button("Full plain-English breakdown", key=f"breakdown-{i}-{b['id']}"):
                st.session_state.view = ("breakdown", b["congress"], b["bill"])
                st.rerun()
    if data["links"]:
        st.markdown("##### " + ("Get involved" if data["bills"] else "Official sources"))
        link_list(data["links"])


def show_breakdown(data: dict) -> None:
    bill, ex = data["bill"], data["explanation"]
    st.markdown(f"### {bill['label']}: {bill['title']}")
    meta = [f"Introduced {bill['introduced']}"] + ([f"Sponsor: {', '.join(bill['sponsors'])}"] if bill["sponsors"] else [])
    st.caption(" · ".join(meta))
    st.info(ex["headline"])
    st.markdown("##### What it means")
    for paragraph in ex["plain_summary"].split("\n\n"):
        st.write(paragraph)
    st.markdown("##### Key points")
    st.markdown("\n".join(f"- {p}" for p in ex["key_points"]))
    st.markdown("##### Who it affects")
    st.markdown("\n".join(f"- {p}" for p in ex["who_it_affects"]))
    st.markdown("##### Where it stands")
    st.write(ex["where_it_stands"])
    if ex["glossary"]:
        st.markdown("##### Jargon, decoded")
        for g in ex["glossary"]:
            st.markdown(f"**{g['term']}:** {g['meaning']}")
    st.markdown("##### Official sources")
    link_list(bill["links"])
    if ex["limitations"]:
        st.warning(ex["limitations"])



st.markdown(
    "<h1 style='text-align:center'>Civic<span style='color:#1f4e8c'>Path</span>AI</h1>",
    unsafe_allow_html=True,
) 
with st.form("ask", clear_on_submit=False, border=False):
    left, right = st.columns([5, 1], vertical_alignment="bottom")
    question = left.text_input(
        "Ask about any bil!",
        placeholder="Ask about any bill!",
        label_visibility="collapsed",
        max_chars=500,
    )
    submitted = right.form_submit_button("Ask", type="primary", use_container_width=True)

if submitted and question.strip():
    st.session_state.view = ("question", question.strip())

st.session_state.setdefault("asked", 0)
view = st.session_state.get("view")

try:
    if view and view[0] == "question":
        q = view[1]
        try:
            bill_type, number = parse_bill_id(q)
            st.session_state.view = view = ("breakdown", CURRENT_CONGRESS, f"{bill_type}{number}")
        except ValueError:
            pass

    
    if view and view[0] == "question":
        if submitted:
            st.session_state.asked += 1

        if st.session_state.asked > QUESTIONS_PER_VISITOR:
            st.warning("You've reached the question limit for this visit. Please come back later.")
        else:
            with st.spinner("Searching official government records and writing a plain-English answer…"):
                data = ask(view[1])

                if data["bills"]:
                    try:
                        save_bills(data["bills"])
                    except (OSError, ValueError) as e:
                        st.warning(f"Results could not be saved: {e}")

                show_answer(data)

    elif view and view[0] == "breakdown":
        _, congress_num, bill_id = view

        bill_type, number = parse_bill_id(bill_id)

        with st.spinner("Reading the official bill text…"):
            data = breakdown(
                congress_num,
                bill_type,
                number
            )

            try:
                save_explanation(data)
            except (OSError, ValueError) as e:
                st.warning(
                    f"Explanation could not be saved: {e}"
                )

            show_breakdown(data)


except DailyLimitReached:
    st.warning("CivicPathAI has answered as many questions as it can today. Please come back tomorrow.")
except NotEducationBill as e:
    area = f" Its topic is listed as “{e.policy_area}.”" if e.policy_area else ""
    st.error("CivicPathAI covers education bills only." + area)
except (CongressError, ExplainError, LLMError) as e:
    st.error(str(e))

st.caption(
    "<div style='text-align:center'>Answers are written by AI from official government sources and may "
    "contain mistakes. Check the linked bill text.</div>",
    unsafe_allow_html=True,
)

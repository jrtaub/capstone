"""CivicPathAI: plain-language explanations of federal education bills."""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

load_dotenv()

from congress import (  # noqa: E402  (needs the .env loaded first)
    CIVIC_LINKS,
    CURRENT_CONGRESS,
    CongressClient,
    CongressError,
    NotEducationBill,
    parse_bill_id,
)
from explainer import ExplainError, answer_question, explain_bill, plan_search  # noqa: E402
from llm import make_llm  # noqa: E402

app = Flask(__name__)
congress = CongressClient()
claude = make_llm()  # CENT portal or Anthropic API, depending on .env

# Explanations are saved to disk so each bill version is only sent to Claude once.
CACHE_DIR = Path(__file__).parent / "cache"
CACHE_DIR.mkdir(exist_ok=True)


@app.get("/")
def index():
    return render_template("index.html", congress=CURRENT_CONGRESS)


@app.get("/api/recent")
def recent():
    try:
        return jsonify({"bills": congress.recent_education_bills()})
    except CongressError as e:
        return jsonify({"error": str(e)}), 502


NO_MATCH = (
    "I couldn't find a federal education bill about that. Try different words, mention a year, "
    "or search every bill yourself on Congress.gov."
)
CONGRESS_SEARCH_LINK = {"label": "Search all bills on Congress.gov", "url": "https://www.congress.gov/search"}


@app.get("/api/ask")
def ask():
    """Answers a plain-English question, like 'is there a bill about school lunches?'"""
    question = request.args.get("q", "").strip()[:500]
    if not question:
        return jsonify({"error": "Type a question or a bill number."}), 400

    # Someone typed a bill number: skip the search and explain that bill.
    try:
        bill_type, number = parse_bill_id(question)
    except ValueError:
        pass
    else:
        return explain_response(CURRENT_CONGRESS, bill_type, number)

    try:
        plan = plan_search(claude, question)
        if not plan["about_education"]:
            return jsonify({"answer": plan["off_topic_reply"], "bills": [], "links": [CONGRESS_SEARCH_LINK]})

        found = congress.search(plan["search_phrases"], plan["congresses"])

        def safe_brief(bill):
            try:
                return congress.brief(*bill)
            except CongressError:
                return None

        # Claude decides which of these are really about K-college education;
        # a keyword filter here would drop bills like financial aid changes
        # whose titles never say "school".
        with ThreadPoolExecutor(max_workers=4) as pool:
            candidates = [b for b in pool.map(safe_brief, found) if b]
        if not candidates:
            return jsonify({"answer": NO_MATCH, "bills": [], "links": [CONGRESS_SEARCH_LINK]})

        result = answer_question(claude, question, candidates)
    except (CongressError, ExplainError) as e:
        return jsonify({"error": str(e)}), 502

    by_id = {c["id"]: c for c in candidates}
    bills = []
    for item in result["bills"]:
        brief = by_id.get(item["id"])
        if brief and brief not in bills:
            bills.append({**brief, **item})
    return jsonify({
        "answer": result["answer"] if bills else NO_MATCH,
        "bills": [{k: v for k, v in b.items() if k != "summary"} for b in bills],
        "links": [CONGRESS_SEARCH_LINK] if not bills else CIVIC_LINKS,
    })


@app.get("/api/explain")
def explain():
    try:
        bill_type, number = parse_bill_id(request.args.get("bill", ""))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return explain_response(request.args.get("congress", CURRENT_CONGRESS, type=int), bill_type, number)


def explain_response(congress_num: int, bill_type: str, number: int):
    try:
        bill = congress.get_bill(congress_num, bill_type, number)
    except NotEducationBill as e:
        area = f" Its topic is listed as “{e.policy_area}.”" if e.policy_area else ""
        return jsonify({
            "error": "CivicPathAI currently covers education bills only." + area
        }), 422
    except CongressError as e:
        return jsonify({"error": str(e)}), 502

    # Saved per AI option, so switching keys doesn't reuse the other option's explanations.
    name = f"{type(claude).__name__}-{congress_num}-{bill_type}{number}-{bill['update_date']}"
    cache_file = CACHE_DIR / f"{name}.json".replace(":", "")
    if cache_file.exists():
        explanation = json.loads(cache_file.read_text())
    else:
        try:
            explanation = explain_bill(claude, bill)
        except ExplainError as e:
            return jsonify({"error": str(e)}), 502
        cache_file.write_text(json.dumps(explanation))

    return jsonify({
        "type": "bill",
        "bill": {
            "label": bill["label"],
            "title": bill["title"],
            "introduced": bill["introduced"],
            "sponsors": bill["sponsors"],
            "latest_action": bill["latest_action"],
        },
        "explanation": explanation,
        "links": bill["links"],
    })


if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5050)))
# CivicPathAI
CivicPathAI is a data pipeline and web application that I created to help make federal legislation easier for the general public to understand. Legislative documents often contain complex language that makes it difficult for people to understand what is happening in Congress and how certain bills may affect them. My goal was to create a website where users could ask questions in their own words, such as "Is there a bill about school lunches?" and receive an easy and understand response. The application retrieves legislative information from official government APIs, uses pandas to clean and organize the data, and uses AI to generate plain English explanations. Users are also provided with links to official government websites where they can learn more about each bill.

Live Website: https://civicpathai.streamlit.app

## How it works

Someone asks a question in their own words, like *"Is there a bill about mandated school lunches?"*

1. **Data Acquisition:** When a user submits a question, AI converts their question into relevant search terms. The GovInfo API searches legislative documents using these terms, and the Congress.gov API retrieves additional information about the bills.
2. **Data Transformation:** I use pandas in pipeline.py to clean and organize the retrieved legislative data. This includes using pd.json_normalize() to flatten nested JSON data, apply() and lambda functions to identify bill types and chambers, pd.to_datetime() to standardize dates, fillna() to handle missing values, and drop_duplicates() to remove duplicate records.
3. **AI Explanations:** The AI takes the retrieved legislative information and creates plain English explanations. I designed the application to limit the AI to bills returned by the official government APIs to reduce the possibility of inaccurate information and increase trustworthiness.
4. **Data Storage:** The transformed data is saved to data/bills.csv. I use pd.concat() to combine newly retrieved records with previously saved records and drop_duplicates() to prevent the same bill from being saved multiple times. More detailed AI explanations are saved in data/explanations.json.
5. **Displaying Results:** I use Streamlit to display the results through an interactive website. I also implemented caching to reduce unnecessary API requests and improve the website's performance, along with a request limit to manage AI usage.
6. **Answer in plain English:** Claude and ChatGPT-luna-6 through the CENT portal write short answers, then lists only the bills that match the question, each with a simple explanation and where it stands. It can only pick from bills the official search found, so it can't make one up.
7. **Full breakdown:** Clicking "Full plain English breakdown" reads the whole bill text and adds key points, who it affects, and a jargon glossary.
8. **Official links only:** The AI never writes links. Every link comes from government data or a fixed list of official sites, and is checked against an allowlist of `.gov` domains in `congress.py`. If the AI writes a web address anyway, the app removes it.

## Setup

### Requirements
-Python 3.10 or newer
-Congress.gov API key: https://api.congress.gov/sign-up/
-CENT IoT Portal API key

### Installing the Project
Clone the GitHub repository and install the required dependencies:

git clone https://github.com/jrtaub/capstone.git
cd capstone
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

Add the necessary API keys to the .env file.

### Running the Streamlit Application
-streamlit run streamlit_app.py
-Streamlit is the main version of CivicPathAI and the version that I deployed publicly.

### Running the Flask Application
-python apps.py
-The original Flask version can be accessed at http://localhost:5050.

### Running Automated Tests
-python -m pytest -v
-The pipeline automatically generates two output files:
-data/bills.csv
-data/explanations.json
-API keys are stored in the .env file and are not committed to GitHub. For the publicly deployed version, API keys are stored using Streamlit Secrets.

## Data Sources
1. **Congress.gov API** I used the Congress.gov API to retrieve official information about federal legislation, including bill titles, sponsors, legislative actions, summaries, and bill text. I chose this API because I wanted the information provided by CivicPathAI to come directly from an official government source.
https://api.congress.gov/
2. **GovInfo Search API** I used the GovInfo API to search the full text of legislative documents. This allows users to find relevant legislation without needing to know the exact title or number of a bill.
https://api.govinfo.gov/docs/
3. **AI Service** CivicPathAI uses the CENT IoT Portal provided by Syracuse University's iSchool and the gpt-6-luna model to generate plain English explanations. The purpose of the AI is to explain information retrieved from official government sources rather than serve as the original source of legislative information.
4. Each question uses 2 AI requests and each full breakdown uses 1, so the CENT limit covers roughly 100 questions a day.

## Project Files
| File | What it does |
|---|---|
| `congress.py` | Gets data from Congress.gov and GovInfo, with error handling and an allowlist of official links |
| `pipeline.py` | pandas cleaning and transforms, plus CSV/JSON export |
| `explainer.py` | AI instructions and answer formats |
| `llm.py` | Connects to the AI (CENT portal or Anthropic) and checks its answers |
| `streamlit_app.py` | The Streamlit app (deployed version) |
| `apps.py`, `templates/`, `static/` | The earlier Flask version of the website |
| `tests/` | pytest tests for parsing, link checks and the pandas pipeline |
| `civicai_rag_starter_not_used/`, `readable_texts_not_used/` | Earlier approaches I tried and didn't use (see below) |

## How the Project Evolved

CivicPathAI went through several different versions throughout the development process. My original idea was to create a Flask website that focused specifically on education related legislation.

I also experimented with a retrieval augmented generation (RAG) approach using legislative PDFs and another approach using New York City legislative text files. These earlier versions helped me explore different ways of retrieving and processing legislative information. I ultimately decided to focus on government APIs because they better aligned with my goal of providing users with access to official federal legislative information.

I later transitioned from Flask to Streamlit because I wanted to make the website publicly accessible and easier for people to use. I also expanded the scope of the website from education related legislation to all federal legislation.

Another challenge I faced was the amount of time it took the application to retrieve information. I implemented parallel API requests, which allows response time anywhere from approximately 17 seconds to 83 seconds.

For my final coding project, I expanded the application by creating a pandas data pipeline, saving legislative data to CSV and JSON files, and implementing automated tests. These additions allowed me to incorporate more of the techniques I learned throughout the semester while improving the overall functionality of CivicPathAI.

My GitHub commit history and earlier project folders show how the application developed over time.

## AI use statement

I used **Claude (Claude Code, Anthropic)** to [be specific: e.g. help design the structure, write first drafts of the API code and Streamlit app, debug errors, and deploy to Streamlit Cloud]. I [wrote/edited: e.g. pipeline.py, the tests, the README, design choices]. I checked AI-written code by running it, reading it, and testing it with real questions. Examples where the AI was wrong:

- The first version returned no bills for the school lunch question. The prompt had to be changed to include close matches.
- It assumed Claude was available on the CENT portal, but the portal returned an error. A fallback to gpt-6-luna was added.

The app itself also uses an AI model, through the CENT portal, to write the plain-English explanations. [Add any other tools you used, e.g. ChatGPT, GitHub Copilot.]

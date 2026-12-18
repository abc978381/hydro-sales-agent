Here is a production-grade `README.md` that perfectly captures the advanced engineering you just built. It is formatted to immediately signal to recruiters and senior engineers that you understand both AI and traditional backend systems.

Create a new file in the root of your project called **`README.md`** and paste this directly into it:

```markdown
# 💧 Autonomous Hydro Sales Agent

An intelligent, deterministic AI sales agent for water treatment systems. This project bridges the gap between Large Language Models (LLMs) and strict backend engineering by wrapping a conversational AI around a mathematical, rules-based state machine.

Unlike standard "ChatGPT wrappers," this system prevents LLM hallucinations by forcing the AI to act strictly as an intent-extractor and UI generator. All core logic, hardware sizing, spatial data indexing, and pricing calculations are handled by a deterministic Python backend.

## 🚀 Key Features

* **Semantic Data Extraction:** Utilizes Groq (Llama 3.1) to parse messy, multi-turn natural language into strict Pydantic JSON schemas.
* **Spatial Fallback Engine:** Implements an $O(\log N)$ **KD-Tree** algorithm using Scikit-learn to mathematically predict missing groundwater Total Dissolved Solids (TDS) based on Indian geographic coordinates (via Nominatim Geocoding).
* **Deterministic Routing logic:** A hardcoded Python state machine that evaluates pipe size, flow rate (LPH), and TDS thresholds to calculate exact product matches and append dynamic accessories.
* **Collision Resolution Engine:** Automatically detects when user parameters match multiple products and pauses the mathematical pipeline to ask the user context-aware tie-breaking questions.
* **Multi-Turn Memory Management:** Maintains session state across API calls to prevent "amnesia loops" and ensure seamless data merging.

## 🛠️ Tech Stack

* **Backend Framework:** FastAPI, Pydantic
* **Frontend UI:** Streamlit
* **AI / LLM:** Groq API (`llama-3.1-8b-instant` for extraction, `llama-3.3-70b-versatile` for conversational generation)
* **Spatial ML & Data:** Scikit-learn (KDTree), Pandas, Geopy (Nominatim)
* **Database:** Local JSON NoSQL structure

## 📂 Architecture Pipeline

1.  **User Input:** Natural language sent via Streamlit UI.
2.  **LLM Extraction:** Groq translates chat history into a strict JSON payload.
3.  **Feature Engineering:** Python derives missing variables (e.g., calculating Liters Per Hour from daily consumption and pump hours).
4.  **Spatial Indexing:** If TDS is missing, the system geocodes the location and queries the KD-Tree for the nearest neighbor's groundwater data.
5.  **Deterministic Router:** The payload passes through rigid business logic to select hardware and calculate exact MRP.
6.  **LLM Generation:** The raw JSON quote is translated back into a polite, human-readable response by Groq.

## Installation & Setup

### 1. Clone the repository
```bash
git clone [https://github.com/yourusername/hydro-sales-agent.git](https://github.com/yourusername/hydro-sales-agent.git)
cd hydro-sales-agent

```

### 2. Create a Virtual Environment

```bash
python -m venv venv
source venv/bin/activate  # On Windows use: venv\Scripts\activate

```

### 3. Install Dependencies

```bash
pip install fastapi uvicorn pydantic groq pandas scikit-learn geopy joblib streamlit requests httpx==0.27.2

```

### 4. Environment Variables

Create a `.env` file in the root directory and add your Groq API key:

```ini
GROQ_API_KEY=your_api_key_here

```

### 5. Build the Spatial Index

Before running the server, build the KD-Tree model from the raw groundwater data:

```bash
python spatial_engine/build_index.py

```

## 🏃‍♂️ Running the Application

This system utilizes a decoupled frontend and backend. You must run both simultaneously in separate terminal windows.

**Terminal 1: Start the FastAPI Backend**

```bash
uvicorn api.main:app --reload

```

*The API will be available at `http://127.0.0.1:8000` (Visit `/docs` for the Swagger UI).*

**Terminal 2: Start the Streamlit Frontend**

```bash
streamlit run frontend/app.py

```

*The UI will automatically open in your browser at `http://localhost:8501`.*

## Project Structure

```text
hydro-sales-agent/
├── api/
│   └── main.py                 # FastAPI server and LLM Agent controllers
├── core/
│   ├── feature_engine.py       # Derives mathematical variables (e.g., LPH)
│   ├── router.py               # Deterministic business logic & pricing
│   ├── schemas.py              # Pydantic data validation models
│   └── tools.py                # Geocoding and KD-Tree query tools
├── data/
│   ├── hydroenergiser.json     # Low-TDS product database
│   └── hydrosoft.json          # High-TDS product database
│   └── processed/              # Cleaned CGWB spatial data
├── frontend/
│   └── app.py                  # Streamlit chat interface
├── spatial_engine/
│   └── build_index.py          # Script to serialize the Scikit-learn KDTree
├── .env                        # Environment variables (Git-ignored)
└── README.md

```


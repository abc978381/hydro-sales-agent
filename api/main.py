import os
import json
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from dotenv import load_dotenv
from groq import Groq

from core.schemas import CustomerProfile
from core.feature_engine import derive_features
from core.tools import fetch_coordinates, get_nearest_tds
from core.router import generate_recommendation  # <-- Import the functional dispatcher

load_dotenv()

app = FastAPI(title="Autonomous Hydro Sales Agent")
client = Groq(api_key=os.environ.get("GROQ_API_KEY"))

class ChatMessage(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    messages: list[ChatMessage]

EXTRACTION_PROMPT = """
You are a data extractor for a water treatment company. 
Extract the following variables from the user's message and output ONLY a valid JSON object:
- location_or_village (string)
- district_or_city (string)
- state (string)
- tds (integer, parts per million / ppm)
- pipe_size (float, in inches)
- daily_consumption (integer, in liters)
- pumping_hours (integer)
- use_case (Must be exactly one of: "Residential", "Agriculture", "Dairy/Poultry", "Commercial")
- selected_model (string)
If a value is missing, output null. DO NOT invent information. DO NOT output conversational text.
"""

@app.post("/chat")
async def chat_with_agent(request: ChatRequest):
    try:
        chat_history = [{"role": msg.role, "content": msg.content} for msg in request.messages]
        extraction_messages = [{"role": "system", "content": EXTRACTION_PROMPT}] + chat_history

        print("\n[1] Calling Groq to parse user intent")
        extract_response = client.chat.completions.create(
            messages=extraction_messages,
            model="llama-3.1-8b-instant", 
            temperature=0.0, 
            response_format={"type": "json_object"}
        )
        
        extracted_data = json.loads(extract_response.choices[0].message.content)
        profile = CustomerProfile(**extracted_data)
        features = derive_features(profile)
        
        if features.get('tds') is not None:
            tds = features['tds']
        else:
            if not features.get('district_or_city') or not features.get('state'):
                return {"agent_message": "Could you please tell me your District and State (or exact TDS) so I can recommend the right model?"}
                
            lat, lon = fetch_coordinates(features.get('location_or_village', ''), features.get('district_or_city'), features.get('state'))
            if not lat or not lon:
                return {"agent_message": "I'm having trouble finding that location. Could you double-check the spelling?"}
            
            tds = get_nearest_tds(lat, lon)
        
        # Execute Functional Router
        routing_result = generate_recommendation(features, tds)
        
        print("\n[5] Generating final customer response...")
        generation_prompt = f"""
        You are a polite technical sales agent. Explain this system output to the customer using pointers. Don't use paragraphs.  
        Backend Output: {json.dumps(routing_result)}
        If status is 'clarification_needed', ask the instruction provided. 
        If status is 'complete', present the quote, total MRP (in Indian rupees), and explain we recommended it because the TDS is {tds}. Do not invent pricing. Terminate with a polite sign-off.
        """
        
        final_response = client.chat.completions.create(
            messages=[{"role": "system", "content": generation_prompt}],
            model="llama-3.3-70b-versatile", 
            temperature=0.5
        )
        
        return {
            "backend_data": routing_result,
            "agent_message": final_response.choices[0].message.content
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
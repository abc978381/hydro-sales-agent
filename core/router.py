import json
import os
from typing import Dict, Any

def load_db(filename: str) -> list[Dict[str, Any]]:
    path = os.path.join("data", filename)
    with open(path, 'r', encoding='utf-8') as file:
        return json.load(file)

HYDROENERGISER_DB = load_db("hydroenergiser.json")
HYDROSOFT_DB = load_db("hydrosoft.json")

def process_hydroenergiser(features: Dict[str, Any]) -> Dict[str, Any]:
    pipe_size = features.get('pipe_size')
    selected_model = features.get('selected_model')
    
    if not pipe_size:
        return {"status": "clarification_needed", "instruction": "Ask the user for their main pipe size in inches."}

    # Match ONLY on pipe size. Ignore use_case entirely.
    matches = [m for m in HYDROENERGISER_DB if m.get("pipe_size") == pipe_size and m.get("type") != "Accessory"]
    
    if not matches:
        available_sizes = sorted(list(set(
            m["pipe_size"] for m in HYDROENERGISER_DB 
            if "pipe_size" in m and m.get("type") != "Accessory"
        )))
        
        size_options = ", ".join(str(size) for size in available_sizes)
        
        return {
            "status": "clarification_needed", 
            "instruction": f"Inform the user we don't manufacture systems for a {pipe_size}-inch pipe. Ask if they can adapt their plumbing to one of our available sizes: {size_options} inches."
        }
    
    # Handle Conflicts: Multiple models for the exact same pipe size
    if len(matches) > 1:
        if selected_model:
            # If they previously picked one, narrow it down
            matches = [m for m in matches if m['model'] == selected_model]
        
        if len(matches) > 1:
            # Still a conflict? Let the user decide based on application description
            options = [f"{m['model']} (designed for {m['application_desc']})" for m in matches]
            return {
                "status": "clarification_needed",
                "instruction": f"We have multiple models that fit a {pipe_size}-inch pipe. Ask the user which of these fits their setup best: {' OR '.join(options)}"
            }
            
    # 5. Build the final quote
    final_model = matches[0]
    quote = {"primary_system": final_model, "accessories": []}
    
    # Deterministic accessory logic
    if pipe_size <= 1.5:
        quote["accessories"].append(next(m for m in HYDROENERGISER_DB if m.get("model") == "HJF-1"))
    else:
        quote["accessories"].append(next(m for m in HYDROENERGISER_DB if m.get("model") == "HJF-2"))
        
    quote["total_mrp"] = final_model["price"] + sum(a["price"] for a in quote["accessories"])
    return {"status": "complete", "system_type": "Hydroenergiser", "quote": quote}


def process_hydrosoft(features: Dict[str, Any]) -> Dict[str, Any]:
    flow_rate = features.get('flow_rate')
    
    if not flow_rate:
        return {
            "status": "clarification_needed", 
            "instruction": "Ask the user for their daily water consumption and pumping hours to calculate flow rate."
        }
        
    suitable_models = [m for m in HYDROSOFT_DB if m["max_lph"] >= flow_rate]
    
    if not suitable_models:
        return {"status": "error", "message": f"Required flow rate {flow_rate} LPH exceeds our maximum catalog."}
        
    # Sort by capacity and pick the smallest one that fits the requirement
    suitable_models.sort(key=lambda x: x["max_lph"])
    final_model = suitable_models[0]
    
    quote = {"primary_system": final_model, "total_mrp": final_model["price"]}
    return {"status": "complete", "system_type": "Hydro-soft", "quote": quote}

def generate_recommendation(features: Dict[str, Any], tds: int) -> Dict[str, Any]:
    print(f"\n--- Functional Routing Engine Triggered ---")
    print(f"Evaluating TDS: {tds}")
    
    # Clean, early-return logic flow
    if tds <= 650:
        return process_hydroenergiser(features)
    
    return process_hydrosoft(features)
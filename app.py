import streamlit as st
import requests

API_URL = "http://127.0.0.1:8000/chat"

st.set_page_config(page_title="Hydro Sales Agent", page_icon="💧", layout="centered")

st.title("Autonomous Hydro Sales Agent")
st.markdown("Chat with our bot to find the exact water treatment system for your needs.")

if "messages" not in st.session_state:
    st.session_state.messages = [
        {"role": "assistant", "content": "Hello! I can help you size a Hydroenergiser or Hydro-soft system. To start, could you tell me your District, State, main pipe size, and what you'll be using the water for?"}
    ]

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

if prompt := st.chat_input("E.g., I have a farm in Palghar, Maharashtra with a 2-inch pipe."):
    
    with st.chat_message("user"):
        st.markdown(prompt)
        
    st.session_state.messages.append({"role": "user", "content": prompt})

    with st.chat_message("assistant"):
        with st.spinner("Analyzing parameters and calculating quote..."):
            try:
                response = requests.post(API_URL, json={"messages": st.session_state.messages})                
                if response.status_code == 200:
                    data = response.json()
                    agent_message = data.get("agent_message", "Error: No message returned.")
                    backend_data = data.get("backend_data", {})
                    
                    # Display the friendly LLM response
                    st.markdown(agent_message)
                    
                    # Flex your engineering: Show the raw backend data in an expander
                    with st.expander("🛠️ View Deterministic Backend Data"):
                        st.json(backend_data)
                        
                    # Add assistant response to state
                    st.session_state.messages.append({"role": "assistant", "content": agent_message})
                    
                else:
                    st.error(f"Backend Error {response.status_code}: Make sure your FastAPI server is running!")
                    
            except requests.exceptions.ConnectionError:
                st.error("Could not connect to the backend. Please ensure your FastAPI server (`uvicorn api.main:app`) is running in another terminal.")
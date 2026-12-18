import os
import pickle
from geopy.geocoders import Nominatim
from geopy.exc import GeocoderTimedOut, GeocoderServiceError

geolocator = Nominatim(user_agent="hydro_sales_agent_project")

def fetch_coordinates(location: str, district: str, state: str):
    query_string = f"{location}, {district}, {state}, India"
    print(f"Geocoding highly structured query: {query_string}...")
    
    try:
        location_data = geolocator.geocode(query_string, timeout=10)
        if location_data:
            return location_data.latitude, location_data.longitude
            
        print("Geocoding failed. Falling back to District-level only...")
        fallback_data = geolocator.geocode(f"{district}, {state}, India", timeout=10)
        
        if fallback_data:
             return fallback_data.latitude, fallback_data.longitude
        return None, None
            
    except (GeocoderTimedOut, GeocoderServiceError) as e:
        print(f"Geocoding API Error: {e}")
        return None, None

def get_nearest_tds(lat: float, lon: float, index_path="spatial_engine/groundwater_index.pkl") -> int:
    if not os.path.exists(index_path):
        raise FileNotFoundError(f"Spatial index not found. Run build_index.py first.")
    
    print("Loading Custom KD-Tree spatial index...")
    with open(index_path, 'rb') as f:
        tree = pickle.load(f)
    
    predicted_tds = tree.nearest_neighbor((lat, lon))
    return predicted_tds
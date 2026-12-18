from core.schemas import CustomerProfile

def derive_features(profile: CustomerProfile) -> dict:
    print("Running feature engineering pipeline...")
    features = profile.model_dump()

    if features.get('flow_rate') is None:
        daily_req = features.get('daily_consumption')
        hours = features.get('pumping_hours')
        if daily_req and hours and hours > 0:
            features['flow_rate'] = int(daily_req / hours)
            print(f"Derived Flow Rate: {features['flow_rate']} LPH")
        else:
            features['flow_rate'] = None 
            print("Insufficient data to derive Flow Rate.")

    if features.get('city_or_village'):
        features['city_or_village'] = features['city_or_village'].strip().title()
        
    if features.get('state'):
        features['state'] = features['state'].strip().title()
    return features

if __name__ == "__main__":
    mock_llm_output = CustomerProfile(
        city_or_village="Rampur",
        state="Maharashtra",
        daily_consumption=6000,
        pumping_hours=3
    )
    
    final_features = derive_features(mock_llm_output)
    print("\nFinal derived features ready for routing:")
    print(final_features)
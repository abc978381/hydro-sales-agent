import pandas as pd
import pickle
import os
import sys

# Ensure Python can find our core module
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from core.kdtree import CustomKDTree

def build_spatial_index(csv_path: str, output_model_path: str):
    print(f"Loading clean data from {csv_path}...")
    df = pd.read_csv(csv_path)

    # Convert to a list of tuples: [ ((lat, lon), tds), ... ]
    data_list = []
    for _, row in df.iterrows():
        # Plain Python floats: numpy scalars would make the pickle require numpy at runtime.
        point = (float(row['Latitude']), float(row['Longitude']))
        tds = int(row['TDS_Calculated'])
        data_list.append((point, tds))

    # Build our custom DSA tree
    tree = CustomKDTree()
    tree.build(data_list)

    print("Serializing custom KD-Tree to disk...")
    with open(output_model_path, 'wb') as f:
        pickle.dump(tree, f)
        
    print(f"\nSuccess! Custom KD-Tree saved to {output_model_path}")

if __name__ == "__main__":
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    csv_path = os.path.join(root, "data", "processed", "clean_groundwater_data.csv")
    output_path = os.path.join(root, "spatial_engine", "groundwater_index.pkl")
    build_spatial_index(csv_path, output_path)
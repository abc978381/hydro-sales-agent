import pdfplumber
import pandas as pd
import os

def extract_and_clean_cgwb(pdf_path: str, output_csv: str):
    print(f"Starting data pipeline extraction from {pdf_path}...")
    all_data = []
    
    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages):
            table = page.extract_table()
            if table:
                all_data.extend(table)
                            
    if not all_data:
        raise ValueError("No table data found. Ensure the PDF contains standard gridlines.")

    df = pd.DataFrame(all_data[1:], columns=all_data[0])
    print("\nRaw extraction complete. Applying transformations...")
    
    try:
        df = df[['Latitude', 'Longitude', 'EC (µS/cm at']]
        
        for col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')
            
        df = df.dropna()
        
        # Convert EC to TDS
        df['TDS_Calculated'] = (df['EC (µS/cm at'] * 0.64).astype(int)
        
        final_df = df[['Latitude', 'Longitude', 'TDS_Calculated']]
        
        final_df.to_csv(output_csv, index=False)
        print(f"\nSuccess! Pipeline complete. Cleaned data saved to {output_csv}")
        print(f"Total valid spatial points extracted: {len(final_df)}")
        print("\nSample Data:")
        print(final_df.head())
        
    except KeyError as e:
        print(f"\nSchema mismatch. Check the exact PDF column headers. Error: {e}")
        print("Available columns in the extracted data:", df.columns.tolist())

if __name__ == "__main__":
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    os.makedirs(os.path.join(root, "data", "processed"), exist_ok=True)
    input_pdf = os.path.join(root, "data", "raw", "cgwb_data.pdf")
    output_csv = os.path.join(root, "data", "processed", "clean_groundwater_data.csv")
    extract_and_clean_cgwb(input_pdf, output_csv)
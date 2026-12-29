"""
Converts seed CSVs to gse_data.json for the React frontend
Run this locally or via GitHub Actions before deploy
"""

import numpy as np
import pandas as pd
import json
import os
from datetime import datetime
from pathlib import Path

# Paths - works both locally and in GitHub Actions
SCRIPT_DIR = Path(__file__).parent.resolve()
PROJECT_ROOT = SCRIPT_DIR.parent
SEEDS_FOLDER = PROJECT_ROOT / "seeds"
OUTPUT_FILE = PROJECT_ROOT / "public" / "gse_data.json"

# Column mapping
COL_MAP = {
    "Daily Date": "date",
    "Share Code": "symbol",
    "Year High (GH¢)": "year_high",
    "Year Low (GH¢)": "year_low",
    "Previous Closing Price - VWAP (GH¢)": "prev_close",
    "Opening Price (GH¢)": "open",
    "Closing Price - VWAP (GH¢)": "close",
    "Price Change (GH¢)": "change",
    "Total Shares Traded": "volume",
    "Total Value Traded (GH¢)": "turnover"
}

# Stock name mapping
STOCK_NAMES = {
    "ACCESS": "Access Bank Ghana",
    "AADS": "AngloGold Ashanti (Dep)",
    "ADB": "Agricultural Development Bank",
    "AGA": "AngloGold Ashanti",
    "ALLGH": "Atlantic Lithium Limited",
    "ALW": "Aluworks Limited",
    "ASG": "Asante Gold Corporation",
    "BOPP": "Benso Oil Palm Plantation",
    "CAL": "CalBank Limited",
    "CLYD": "Clydestone Ghana",
    "CMLT": "Camelot Ghana",
    "CPC": "Cocoa Processing Company",
    "DASPHARMA": "Dannex Ayrton Starwin",
    "DIGICUT": "Digicut Advertising and Production",
    "EGH": "Ecobank Ghana",
    "EGL": "Enterprise Group Limited",
    "ETI": "Ecobank Transnational Inc",
    "FML": "Fan Milk Limited",
    "GCB": "GCB Bank Limited",
    "GGBL": "Guinness Ghana Breweries",
    "GLD": "NewGold ETF",
    "GOIL": "Ghana Oil Company",
    "HORDS": "Hords Limited",
    "IIL": "Intravenous Infusions",
    "MAC": "Mega African Capital",
    "MMH": "Meridian-Marshalls Holdings",
    "MTNGH": "MTN Ghana",
    "PBC": "Produce Buying Company",
    "RBGH": "Republic Bank Ghana",
    "SAMBA": "Samba Foods",
    "SCB": "Standard Chartered Bank Ghana",
    "SIC": "SIC Insurance Company",
    "SOGEGH": "Societe Generale Ghana",
    "SWL": "Sam Woode Limited",
    "FAB": "First Atlantic Bank",
    "FBG": "Fidelity Bank Ghana",
    "KASA": "Kasapreko",
    "SCBPREF": "Standard Chartered Bank Ghana (Preference)",
    "ZEN": "ZEN Petroleum Holdings",
    "TBL": "Trust Bank Limited (The Gambia)",
    "TLW": "Tullow Oil",
    "TOTAL": "TotalEnergies Ghana",
    "UNIL": "Unilever Ghana"
}

STOCK_SECTORS = {
    "ACCESS": "Banking",
    "ADB": "Banking",
    "CAL": "Banking",
    "EGH": "Banking",
    "ETI": "Banking",
    "GCB": "Banking",
    "RBGH": "Banking",
    "SCB": "Banking",
    "SOGEGH": "Banking",
    "TBL": "Banking",
    "SIC": "Insurance",
    "EGL": "Insurance",
    "ALLGH": "Mining",
    "MTNGH": "Telecommunications",
    "GOIL": "Oil & Gas",
    "TOTAL": "Oil & Gas",
    "TLW": "Oil & Gas",
    "GGBL": "Manufacturing",
    "FML": "Manufacturing",
    "UNIL": "Manufacturing",
    "ALW": "Manufacturing",
    "CPC": "Manufacturing",
    "CMLT": "Manufacturing",
    "BOPP": "Agriculture",
    "PBC": "Agriculture",
    "SAMBA": "Food & Beverage",
    "AGA": "Mining",
    "AADS": "Mining",
    "GLD": "ETF",
    "ASG": "Mining",
    "DASPHARMA": "Healthcare",
    "DIGICUT": "Media & Advertising",
    "HORDS": "Real Estate",
    "IIL": "Healthcare",
    "MAC": "Financial Services",
    "MMH": "Financial Services",
    "SWL": "Publishing",
    "CLYD": "Technology",
    "FAB": "Banking",
    "FBG": "Banking",
    "SCBPREF": "Banking",
    "KASA": "Food & Beverage",
    "ZEN": "Oil & Gas"
}


def load_all_csvs():
    """Load and combine all seed CSVs"""
    all_dfs = []
    
    if not SEEDS_FOLDER.exists():
        print(f"Error: Seeds folder not found at {SEEDS_FOLDER}")
        return pd.DataFrame()
    
    csv_files = list(SEEDS_FOLDER.glob("*.csv"))
    print(f"Found {len(csv_files)} CSV files")
    
    for file in csv_files:
        try:
            df = pd.read_csv(file)
            df = df.rename(columns=COL_MAP)
            # GSE marks some share codes with asterisks (e.g. **ALW**, PBC**)
            if 'symbol' in df.columns:
                df['symbol'] = df['symbol'].astype(str).str.replace('*', '', regex=False).str.strip()
            all_dfs.append(df)
            print(f"  Loaded {file.name}: {len(df)} rows")
        except Exception as e:
            print(f"  Error loading {file.name}: {e}")
    
    if not all_dfs:
        return pd.DataFrame()
    
    return pd.concat(all_dfs, ignore_index=True)


def resolve_conflicts(group):
    """Keep one row per date when the source lists the same date twice.

    The GSE's own daily table repeats some dates with a second row whose
    prices belong to another day (for example 24/09/2024 and 12/02/2024).
    Keep the row whose close is nearest the previous trading day's close.
    """
    group = group.sort_values('date')
    keep = []
    prev_close = None
    for _, rows in group.groupby('date', sort=True):
        if len(rows) == 1 or prev_close is None:
            row = rows.iloc[-1] if prev_close is None else rows.iloc[0]
        else:
            dist = (np.log(rows['close'] / prev_close)).abs()
            row = rows.loc[dist.idxmin()]
        keep.append(row.name)
        prev_close = row['close']
    return group.loc[keep]


def drop_one_day_spikes(group, jump=0.5, settle=0.15):
    """Drop single misdated rows that jump away and straight back.

    A close more than 50% away from both neighbours, while the neighbours
    are within 15% of each other, is a data error in the source, not a trade.
    """
    group = group.sort_values('date')
    c = group['close'].to_numpy()
    bad = np.zeros(len(c), dtype=bool)
    for i in range(1, len(c) - 1):
        a, b, n = c[i - 1], c[i], c[i + 1]
        if abs(np.log(n / a)) < np.log(1 + settle) and \
           abs(np.log(b / a)) > np.log(1 + jump) and abs(np.log(b / n)) > np.log(1 + jump):
            bad[i] = True
    return group[~bad]


def clean_data(df):
    """Clean and validate data"""
    if df.empty:
        return df
    
    # Parse dates
    df['date'] = pd.to_datetime(df['date'], format='%d/%m/%Y', errors='coerce')
    df = df.dropna(subset=['date'])
    
    # Clean numeric columns
    numeric_cols = ['year_high', 'year_low', 'prev_close', 'open', 'close', 
                    'change', 'volume', 'turnover']
    
    for col in numeric_cols:
        if col in df.columns:
            df[col] = df[col].astype(str).str.replace(',', '')
            df[col] = pd.to_numeric(df[col], errors='coerce')
    
    # Filter bad rows
    df = df[(df['close'] > 0.001) & (df['close'] < 10000)]

    # The GSE trades Monday to Friday; weekend-dated rows are mislabelled
    df = df[df['date'].dt.weekday < 5]

    # Sort, then resolve rows that share a symbol and date
    df = df.sort_values(['symbol', 'date']).reset_index(drop=True)
    df = df.drop_duplicates(subset=['symbol', 'date', 'close'], keep='last')
    df = pd.concat([drop_one_day_spikes(resolve_conflicts(g))
                    for _, g in df.groupby('symbol')], ignore_index=True)
    
    # Calculate change percent
    df['change_pct'] = df.apply(
        lambda row: (row['change'] / row['prev_close'] * 100) 
        if pd.notna(row['prev_close']) and row['prev_close'] > 0 and pd.notna(row['change'])
        else 0, 
        axis=1
    )
    
    return df


def build_stock_data(df, symbol):
    """Build JSON structure for a single stock"""
    stock_df = df[df['symbol'] == symbol].copy()
    stock_df = stock_df.sort_values('date')
    
    if stock_df.empty:
        return None
    
    latest = stock_df.iloc[-1]
    
    # Calculate metrics
    current_price = float(latest['close'])
    prev_close = float(latest['prev_close']) if pd.notna(latest['prev_close']) else current_price
    change = float(latest['change']) if pd.notna(latest['change']) else 0
    change_pct = float(latest['change_pct']) if pd.notna(latest['change_pct']) else 0
    
    # 52-week high/low from closing prices over the 52 weeks to the latest date
    last_52w = stock_df[stock_df['date'] > latest['date'] - pd.Timedelta(weeks=52)]
    year_high = float(last_52w['close'].max())
    year_low = float(last_52w['close'].min())
    
    # Volume
    volume = int(latest['volume']) if pd.notna(latest['volume']) else 0
    avg_vol_10d = int(stock_df.tail(10)['volume'].mean()) if len(stock_df) >= 10 else 0
    avg_vol_30d = int(stock_df.tail(30)['volume'].mean()) if len(stock_df) >= 30 else 0
    
    # History - ALL available data
    history = stock_df[['date', 'close', 'volume', 'change', 'change_pct']].copy()
    history['date'] = history['date'].dt.strftime('%Y-%m-%d')
    
    # Build history list with changePercent
    history_list = []
    for _, row in history.iterrows():
        history_list.append({
            'date': row['date'],
            'close': round(float(row['close']), 2),
            'volume': int(row['volume']) if pd.notna(row['volume']) else 0,
            'change': round(float(row['change']), 2) if pd.notna(row['change']) else 0,
            'changePercent': round(float(row['change_pct']), 2) if pd.notna(row['change_pct']) else 0
        })
    
    return {
        "symbol": symbol,
        "name": STOCK_NAMES.get(symbol, symbol),
        "sector": STOCK_SECTORS.get(symbol, "General"),
        "price": round(current_price, 2),
        "prevClose": round(prev_close, 2),
        "change": round(change, 2),
        "changePercent": round(change_pct, 2),
        "yearHigh": round(year_high, 2),
        "yearLow": round(year_low, 2),
        "volume": volume,
        "avgVolume10d": avg_vol_10d,
        "avgVolume30d": avg_vol_30d,
        "history": history_list
    }


def main():
    print("=" * 50)
    print("Building gse_data.json")
    print("=" * 50)
    
    # Load data
    df = load_all_csvs()
    if df.empty:
        print("No data loaded. Exiting.")
        return
    
    # Clean data
    df = clean_data(df)
    print(f"\nCleaned data: {len(df)} rows, {df['symbol'].nunique()} stocks")
    
    # Build stock data
    stocks = []
    for symbol in sorted(df['symbol'].unique()):
        stock_data = build_stock_data(df, symbol)
        if stock_data:
            stocks.append(stock_data)
            print(f"  {symbol}: GH₵{stock_data['price']:.2f} ({stock_data['changePercent']:+.2f}%)")
    
    # Get latest date
    last_updated = df['date'].max().strftime('%d %b %Y')
    
    # Build output
    output = {
        "last_updated": last_updated,
        "generated_at": datetime.now().isoformat(),
        "stock_count": len(stocks),
        "stocks": stocks
    }
    
    # Ensure output directory exists
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    
    # Write JSON
    with open(OUTPUT_FILE, 'w') as f:
        json.dump(output, f, indent=2)
    
    print(f"\nWrote {OUTPUT_FILE}")
    print(f"Total stocks: {len(stocks)}")
    print("Done!")


if __name__ == "__main__":
    main()

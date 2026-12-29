# GSE Market Watch

A market intelligence terminal for the Ghana Stock Exchange. Live at [gse-market-watch.vercel.app](https://gse-market-watch.vercel.app).

![GSE Market Watch](https://img.shields.io/badge/GSE-Market%20Watch-yellow)

## Features

- 📈 Interactive price charts with moving averages
- 📊 Yahoo Finance-style metrics (52-week high/low, volume, volatility)
- 🔍 Stock search and filtering
- 📥 CSV download for any stock
- 🌙 Dark theme
- 🔄 Automated daily updates

## Data and Methodology

- **Prices:** the Ghana Stock Exchange's official Daily Shares & ETFs data ([gse.com.gh/trading-and-data](https://gse.com.gh/trading-and-data/)). Coverage starts on 25 June 2007, the earliest daily data the GSE publishes, and runs to the latest trading day in `seeds/`. Closing prices are the GSE's volume-weighted average price (VWAP).
- **Cleaning:** the GSE's table contains a few errors, such as the same date listed twice with another day's prices (for example 12/02/2024 and 24/09/2024) and rows dated on weekends. `build_data.py` drops weekend-dated rows, keeps the row nearest the previous close when a date repeats, and drops single-day spikes of more than 50% that reverse the next day.
- **52-week high and low:** highest and lowest closing price in the 52 weeks to the latest date.
- **Volatility (30d):** sample standard deviation of the last 30 daily returns, annualised by √252.
- **Sharpe ratio (30d):** annualised mean daily return over the same 30 days, less the risk-free rate, divided by annualised volatility.
- **Risk-free rate:** Bank of Ghana 91-day Treasury bill interest rate, 4.8299% at tender 2038 of 21 December 2026 ([source](https://www.bog.gov.gh/treasury-and-the-markets/treasury-bill-rates/)). Update `RISK_FREE_RATE` in `src/App.jsx` periodically.
- **Returns:** period returns count trading days (1W = 5, 1M = 21, 3M = 63, 6M = 126, 1Y = 252). YTD compares the latest close with the last close of the previous year.

For education only, not investment advice.

## Project Structure

```
gse-market-watch/
├── public/
│   ├── gse_data.json      # Generated data file
│   └── favicon.svg
├── seeds/                  # Your historical CSV files
│   ├── ACCESS.csv
│   ├── GCB.csv
│   └── ...
├── scripts/
│   ├── fetch_gse_daily.py # Adds new trading days from the GSE site
│   ├── process_upload.py  # Imports CSVs dropped in uploads/
│   └── build_data.py      # Converts CSVs to JSON
├── src/
│   ├── App.jsx            # Main React component
│   ├── main.jsx
│   └── index.css
├── .github/
│   └── workflows/
│       └── daily_update.yml
├── index.html
├── package.json
├── vite.config.js
├── tailwind.config.js
└── README.md
```

## Setup

### 1. Clone and install dependencies

```bash
git clone https://github.com/NanaMartinson/gse-market-watch.git
cd gse-market-watch
npm install
```

### 2. Add your seed data

Place your stock CSV files in the `seeds/` folder. Each CSV should have columns:
- `Daily Date` (DD/MM/YYYY)
- `Share Code`
- `Closing Price - VWAP (GH¢)`
- Plus other columns (volume, year high/low, etc.)

### 3. Generate the data file

```bash
python scripts/build_data.py
```

This creates `public/gse_data.json` which the React app reads.

### 4. Run locally

```bash
npm run dev
```

Open http://localhost:5173

## Deploy to Vercel

### Option 1: One-Click Deploy

[![Deploy with Vercel](https://vercel.com/button)](https://vercel.com/new/clone?repository-url=https://github.com/NanaMartinson/gse-market-watch)

### Option 2: Manual Setup

1. Push your repo to GitHub
2. Go to [vercel.com](https://vercel.com) and sign in with GitHub
3. Click "Add New Project"
4. Import your repository
5. Vercel auto-detects Vite - just click Deploy
6. Done! Your site is live.

## Automated Updates

The GitHub Action (`.github/workflows/daily_update.yml`) runs at 6 PM UTC, Monday to Friday:

1. Runs `scripts/fetch_gse_daily.py`, which reads the official Daily Shares & ETFs table on [gse.com.gh](https://gse.com.gh/trading-and-data/) and adds every new trading day to `seeds/`
2. Runs `build_data.py` to regenerate the JSON
3. Commits and pushes, and Vercel redeploys

The GSE site sits behind a security check that can block requests from GitHub's servers. When that happens the fetch step shows a warning and nothing new is added; use the upload method below, or run the fetch script from your own computer:

```bash
python scripts/fetch_gse_daily.py
```

To trigger manually: Go to Actions → Daily Data Update → Run workflow

## Easy Upload Method

You can update the stock data by uploading CSV files directly on GitHub:

1. Download the Daily Shares & ETFs CSV from the [GSE Trading & Data page](https://gse.com.gh/trading-and-data/) (any number of days)
2. Go to the [`uploads/`](./uploads) folder in this repository
3. Click "Add file" → "Upload files"
4. Drag and drop your CSV file(s)
5. Click "Commit changes"
6. The GitHub Action will automatically:
   - Update all seed files
   - Regenerate the JSON data
   - Delete the uploaded CSV
   - Deploy the changes

Check the [Actions tab](../../actions) to monitor progress.

## Adding New Stocks

1. Add the CSV file to `seeds/` folder
2. (Optional) Add the stock name and sector to `scripts/build_data.py`:
   ```python
   STOCK_NAMES = {
       "NEWSTOCK": "New Stock Company Ltd",
       ...
   }
   ```
3. Run `python scripts/build_data.py`
4. Commit and push

## Tech Stack

- **Frontend**: React + Vite + Tailwind CSS
- **Charts**: Recharts
- **Icons**: Lucide React
- **Data Processing**: Python + Pandas
- **Hosting**: Vercel
- **CI/CD**: GitHub Actions

## License

MIT

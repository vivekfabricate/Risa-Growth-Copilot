"""Optional: re-export the original Attendee workbook to the CSV seed files used by the app.
Needs pandas + openpyxl (not needed to run the app).  python scripts/export_seed.py [path-to-xlsx]
"""
import os, sys
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'data', 'original', 'Attendee_Dataset_1.xlsx')
OUT = os.path.join(ROOT, 'data', 'seed')
SHEETS = {  # sheet name -> csv name
    'Event': 'event', 'Targets': 'targets', 'Campaigns': 'campaigns', 'Daily Marketing': 'daily_marketing',
    'People': 'people', 'Interest and Engagement': 'interactions', 'Registrations': 'registrations',
    'Registration History': 'reg_history', 'Check-ins': 'checkins',
}
os.makedirs(OUT, exist_ok=True)
book = pd.read_excel(SRC, sheet_name=None)
for sheet, name in SHEETS.items():
    df = book[sheet].copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime('%Y-%m-%d %H:%M:%S')
    df.to_csv(os.path.join(OUT, name + '.csv'), index=False)
    print(name, df.shape)

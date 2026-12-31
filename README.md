# ☕ First Cup

*Your morning, freshly brewed.*

Headlines, local news, weather and alerts, markets and radio for any US ZIP code,
with accounts and "remember me". No API keys are needed for the data.

## Run on your computer
    pip install -r requirements.txt
    streamlit run app.py
Accounts are saved to `startpage.db` next to the app.

## Put it on Streamlit Community Cloud
Cloud storage is wiped when the app restarts, so keep accounts in Supabase (free tier).
1. Create a Supabase project (or reuse one; if it already has `users` or `sessions`
   tables, use a separate project).
2. SQL Editor: run `supabase_setup.sql`.
3. Copy the project URL and the **secret** (or `service_role`) key from the API settings.
4. Push this folder to a GitHub repository.
5. At share.streamlit.io, create an app pointing to `app.py`.
6. In the app's Settings > Secrets, paste the two lines from
   `.streamlit/secrets.toml.example` with your values.

## Make it your start page
Sign in once with "Remember me" checked, then set the app's address as your browser's
home page. You stay signed in for 90 days per browser, until you sign out or clear site data.

## Data sources
| What | Source |
|---|---|
| ZIP to city | zippopotam.us |
| Weather, air quality | Open-Meteo (free for non-commercial use) |
| Weather alerts | National Weather Service (api.weather.gov) |
| News | Google News, NPR and BBC RSS feeds |
| Markets | Yahoo Finance through `yfinance` (unofficial; can be rate limited) |
| Radio | radio-browser.info |

## Good to know
- There is no "forgot password" option yet.
- The remember-me token lives in browser storage. Don't use "Remember me" on a shared computer.
- Free Streamlit apps go to sleep when unused and need a moment to wake.
- Some radio streams are offline or won't play in every browser; try another.

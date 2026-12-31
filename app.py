"""First Cup: run with `streamlit run app.py`."""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import auth
import services as svc

st.set_page_config(page_title="First Cup", page_icon="☕", layout="wide")
store = auth.get_store()
ss = st.session_state

# KPI boxes: applies to every st.metric on the page
st.html("""<style>
[data-testid="stMetric"] {
  background: #FFFFFF; border: 1px solid #E6D5BF; border-top: 4px solid #9A5B22;
  border-radius: 12px; padding: 14px 16px; text-align: center;
  box-shadow: 0 2px 8px rgba(59, 36, 23, 0.08); height: 100%;
}
[data-testid="stMetric"] * { justify-content: center; }
[data-testid="stMetricLabel"] { width: 100%; }
[data-testid="stMetricValue"] { font-size: 1.9rem; font-weight: 700; }
</style>""")


def safe(fn, *args, what="This section", **kwargs):
    """One failing data source should never take down the whole page."""
    try:
        return fn(*args, **kwargs)
    except Exception as e:
        print(f"{what}: {e!r}")
        st.info(f"{what} is unavailable right now. Try Refresh in a minute.")
        return None


def md(text):
    return re.sub(r"([\\`*_{}\[\]<>()#+!|$~:])", r"\\\1", text)


def show_news(items):
    if items is None:
        return
    if not items:
        st.caption("No recent stories found.")
    for i in items:
        url = i["link"].replace("(", "%28").replace(")", "%29").replace(" ", "%20")
        st.markdown(f"**[{md(i['title'])}]({url})**")
        meta = " · ".join(x for x in (i["source"], svc.age(i["when"])) if x)
        if meta:
            st.caption(md(meta))


# ---------- sign in ----------
def start_session(username, remember):
    ss.username = username
    ss.token = auth.issue_token(store, username) if remember else ""
    ss.token_write = ss.token  # "" clears any older token in this browser


def login_screen():
    st.title("☕ First Cup")
    st.markdown("**Your morning, freshly brewed.**")
    st.write("News, weather, markets and radio for your ZIP code.")
    signin, signup = st.tabs(["Sign in", "Create account"])
    with signin, st.form("signin"):
        u = st.text_input("Username or email", autocomplete="username")
        p = st.text_input("Password", type="password", autocomplete="current-password")
        keep = st.checkbox("Remember me on this device", value=True)
        if st.form_submit_button("Sign in", type="primary"):
            try:
                start_session(auth.check_password(store, u, p), keep)
                st.rerun()
            except ValueError as e:
                st.error(str(e))
    with signup, st.form("signup"):
        u = st.text_input("Choose a username or email")
        p = st.text_input("Password (8+ characters)", type="password", autocomplete="new-password")
        z = st.text_input("Your ZIP code", max_chars=5)
        keep = st.checkbox("Remember me on this device", value=True, key="keep_new")
        if st.form_submit_button("Create account", type="primary"):
            try:
                if not svc.lookup_zip(z):
                    raise ValueError("Enter a valid 5-digit US ZIP code.")
                start_session(auth.create_account(store, u, p, z), keep)
                st.rerun()
            except ValueError as e:
                st.error(str(e))
            except Exception as e:
                print(f"signup: {e!r}")
                st.error("Couldn't create the account right now. Please try again.")


saved = auth.browser_token(ss.get("token_write"))
if "username" not in ss:
    if saved and not ss.get("signed_out"):
        name = safe(auth.user_for_token, store, saved, what="Automatic sign-in")
        if name:
            ss.username, ss.token = name, saved
if "username" not in ss:
    login_screen()
    st.stop()

user = safe(store.get_user, ss.username, what="Your account")
if not user:
    st.stop()
prefs = {**auth.DEFAULT_PREFS, **user["prefs"]}


def save(zip_code=None):
    store.update_user(ss.username, zip_code or user["zip"], prefs)


# ---------- header ----------
place = safe(svc.lookup_zip, user["zip"], what="ZIP lookup")

with st.sidebar:
    st.write(f"Signed in as **{md(ss.username)}**")
    with st.form("zipform"):
        new_zip = st.text_input("ZIP code", value=user["zip"], max_chars=5)
        if st.form_submit_button("Change location"):
            if safe(svc.lookup_zip, new_zip, what="ZIP lookup"):
                save(new_zip)
                st.rerun()
            else:
                st.error("That ZIP code wasn't found.")
    with st.expander("🔗 Manage my apps"):
        with st.form("addapp", clear_on_submit=True):
            app_name = st.text_input("Name", placeholder="Waves", max_chars=30)
            app_url = st.text_input("Web address", placeholder="https://your-app.streamlit.app")
            if st.form_submit_button("Add link"):
                app_name, app_url = app_name.strip(), app_url.strip()
                if app_url and "://" not in app_url:
                    app_url = "https://" + app_url
                if app_name and re.fullmatch(r"https?://[^\s/]+\.[^\s]+", app_url):
                    prefs["apps"] = [a for a in prefs.get("apps", []) if a["name"] != app_name]
                    prefs["apps"].append({"name": app_name, "url": app_url})
                    save()
                    st.rerun()
                else:
                    st.error("Enter a name and a full web address.")
        if prefs.get("apps"):
            gone = st.selectbox("Remove a link", [a["name"] for a in prefs["apps"]])
            if st.button("Remove", width="stretch"):
                prefs["apps"] = [a for a in prefs["apps"] if a["name"] != gone]
                save()
                st.rerun()
    if st.button("🔄 Refresh", width="stretch"):
        st.cache_data.clear()
        st.rerun()
    if st.button("Sign out", width="stretch"):
        if ss.get("token"):
            safe(auth.revoke_token, store, ss.token, what="Sign out")
        ss.clear()
        ss.signed_out, ss.token_write = True, ""
        st.rerun()
    if not store.persistent_on_cloud:
        st.caption("⚠️ Accounts are saved in a local file. On Streamlit Cloud, set up Supabase "
                   "(see README) or accounts will be lost on restart.")

if not place:
    st.warning("Set a valid ZIP code in the sidebar.")
    st.stop()

weather = safe(svc.get_weather, place["lat"], place["lon"], what="Weather")
now = datetime.now(ZoneInfo(weather["timezone"] if weather else "America/New_York"))
greeting = "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 18 else "Good evening"
st.caption("☕ FIRST CUP · Your morning, freshly brewed.")
st.title(f"{greeting}, {md(ss.username.split('@')[0].title())}")
st.caption(f"{now:%A, %B %d} · {place['city']}, {place['state_abbr']} {place['zip']}")

for a in (safe(svc.get_alerts, place["lat"], place["lon"], what="Weather alerts") or [])[:4]:
    show = st.error if a.get("severity") in ("Severe", "Extreme") else st.warning
    show(f"⚠️ {md(a.get('headline') or a.get('event', 'Weather alert'))}")

# links to my other apps
apps = prefs.get("apps", [])
if apps:
    st.markdown("**My apps**")
    for row in range(0, len(apps), 4):
        for col, a in zip(st.columns(4), apps[row:row + 4]):
            col.link_button(f"🚀 {md(a['name'])}", a["url"], width="stretch")
else:
    st.caption("🔗 Add links to your other apps under **Manage my apps** in the sidebar.")

# radio player sits above the tabs so it keeps playing while you browse
if ss.get("playing"):
    st.markdown(f"📻 **Now playing:** {md(ss.playing['name'])}")
    st.audio(ss.playing["url"], autoplay=True)
    if st.button("Stop radio"):
        del ss.playing
        st.rerun()

today, wx, markets, radio = st.tabs(["📰 Today", "🌤️ Weather & local", "📈 Markets", "📻 Radio"])

# ---------- today ----------
with today:
    if weather:
        c, d = weather["current"], weather["daily"]
        text, icon = svc.describe(c["weather_code"])
        st.markdown("**Weather now**")
        cols = st.columns(4)
        cols[0].metric(f"{icon} {text}", f"{c['temperature_2m']:.0f}°F")
        cols[1].metric("Feels like", f"{c['apparent_temperature']:.0f}°F")
        cols[2].metric("High / low", f"{d['temperature_2m_max'][0]:.0f}° / {d['temperature_2m_min'][0]:.0f}°")
        cols[3].metric("Chance of rain", f"{d['precipitation_probability_max'][0] or 0}%")
    quotes = safe(svc.get_quotes, ("^GSPC", "^DJI", "^IXIC", "^RUT"), what="Market data")
    if quotes:
        st.markdown("**Markets**")
        for col, (sym, q) in zip(st.columns(4), quotes.items()):
            col.metric(svc.INDEXES[sym], f"{q['last']:,.0f}", f"{q['pct']:+.2f}%")
    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Major headlines")
        feed = st.selectbox("Source", list(svc.HEADLINE_FEEDS), label_visibility="collapsed")
        show_news(safe(svc.get_feed, svc.HEADLINE_FEEDS[feed], 12, what="Headlines"))
    with right:
        st.subheader(f"Around {place['city']}")
        topic = st.selectbox("Topic", ["All local news", "schools", "sports", "traffic",
                                       "events", "business"], label_visibility="collapsed")
        show_news(safe(svc.local_news, place,
                       "" if topic == "All local news" else topic, 12, what="Local news"))

# ---------- weather & local ----------
with wx:
    if weather:
        d = weather["daily"]
        st.subheader("7-day forecast")
        st.dataframe(pd.DataFrame({
            "Day": [f"{datetime.fromisoformat(x):%a %b %d}" for x in d["time"]],
            "Sky": [" ".join(reversed(svc.describe(x))) for x in d["weather_code"]],
            "High °F": [round(x) for x in d["temperature_2m_max"]],
            "Low °F": [round(x) for x in d["temperature_2m_min"]],
            "Rain %": d["precipitation_probability_max"],
        }), hide_index=True, width="stretch")

        h = weather["hourly"]
        hourly = pd.DataFrame({"time": pd.to_datetime(h["time"]), "°F": h["temperature_2m"]})
        start = now.replace(tzinfo=None, minute=0, second=0, microsecond=0)
        hourly = hourly[(hourly.time >= start) & (hourly.time < start + timedelta(hours=24))]
        st.subheader("Next 24 hours")
        st.line_chart(hourly, x="time", y="°F")

        st.subheader("Local conditions")
        aqi = safe(svc.get_air_quality, place["lat"], place["lon"], what="Air quality")
        cols = st.columns(4)
        cols[0].metric("Sunrise", f"{datetime.fromisoformat(d['sunrise'][0]):%I:%M %p}")
        cols[1].metric("Sunset", f"{datetime.fromisoformat(d['sunset'][0]):%I:%M %p}")
        cols[2].metric("Peak UV", f"{d['uv_index_max'][0] or 0:.0f}")
        cols[3].metric("Air quality (AQI)", "n/a" if aqi is None else f"{aqi:.0f}")
    st.map(pd.DataFrame({"lat": [place["lat"]], "lon": [place["lon"]]}), zoom=10)
    a, b, c = st.columns(3)
    a.link_button("NWS forecast", f"https://forecast.weather.gov/MapClick.php?lat={place['lat']}&lon={place['lon']}")
    b.link_button("Elected officials", "https://www.usa.gov/elected-officials")
    c.link_button("State government", "https://www.usa.gov/state-governments")

# ---------- markets ----------
with markets:
    data = safe(svc.get_quotes, tuple(svc.INDEXES), what="Market data")
    if data:
        cols = st.columns(4)
        for n, (sym, q) in enumerate(data.items()):
            cols[n % 4].metric(svc.INDEXES[sym], f"{q['last']:,.2f}", f"{q['change']:+,.2f} ({q['pct']:+.2f}%)")

    st.subheader("Your watchlist")
    entry = st.text_input("Ticker symbols, separated by commas", ", ".join(prefs["watchlist"]))
    if st.button("Save watchlist"):
        prefs["watchlist"] = [s for s in (x.strip().upper() for x in entry.split(","))
                              if re.fullmatch(r"[A-Z0-9.^=-]{1,12}", s)][:15]
        save()
        st.rerun()
    if prefs["watchlist"]:
        mine = safe(svc.get_quotes, tuple(prefs["watchlist"]), what="Watchlist")
        if mine:
            for sym, q in mine.items():
                left, right = st.columns([1, 3])
                left.metric(sym, f"${q['last']:,.2f}", f"{q['pct']:+.2f}%")
                right.line_chart(q["history"], height=130)
            missing = [s for s in prefs["watchlist"] if s not in mine]
            if missing:
                st.caption("No data for: " + ", ".join(missing))
    st.caption("Data from Yahoo Finance; may be delayed. For information only.")


# ---------- radio ----------
def station_row(s, where):
    name_col, play_col, fav_col = st.columns([6, 1, 1], vertical_alignment="center")
    detail = [f"{s['miles']:.0f} mi"] if s.get("miles") is not None else []
    detail += [s["tags"].replace(",", ", ")[:80]] if s.get("tags") else []
    name_col.markdown(f"**{md(s['name'])}**")
    if detail:
        name_col.caption(md(" · ".join(detail)))
    if play_col.button("▶", key=f"play-{where}-{s['id']}", help="Play"):
        ss.playing = s
        st.rerun()
    is_fav = any(f["id"] == s["id"] for f in prefs["favorites"])
    if fav_col.button("★" if is_fav else "☆", key=f"fav-{where}-{s['id']}", help="Favorite"):
        if is_fav:
            prefs["favorites"] = [f for f in prefs["favorites"] if f["id"] != s["id"]]
        else:
            prefs["favorites"].append({k: s[k] for k in ("id", "name", "url", "tags")})
        save()
        st.rerun()


with radio:
    if prefs["favorites"]:
        st.subheader("Favorites")
        for s in prefs["favorites"]:
            station_row(s, "fav")
    st.subheader("Find stations")
    c1, c2, c3 = st.columns(3)
    scope = c1.selectbox("Where", [f"Near me ({place['state']})", "All US"])
    genre = c2.selectbox("Genre", ["Any", "public radio", "news", "talk", "country", "gospel",
                                   "christian", "classical", "jazz", "rock", "pop", "sports", "oldies"])
    name = c3.text_input("Station name or call letters")
    stations = safe(svc.search_stations, place["state"] if scope.startswith("Near") else "",
                    name.strip(), "" if genre == "Any" else genre,
                    place["lat"], place["lon"], what="Radio directory")
    if stations is not None:
        if not stations:
            st.caption("No stations matched. Try All US or another genre.")
        for s in stations[:25]:
            station_row(s, "find")

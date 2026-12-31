"""All outside data sources. No Streamlit UI code here. None of these need an API key."""
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus

import requests
import streamlit as st

UA = {"User-Agent": "FirstCup/1.0 (personal Streamlit app)"}
TIMEOUT = 12


def _get(url, **params):
    r = requests.get(url, params=params or None, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    return r


# ---------- ZIP code -> place ----------
@st.cache_data(ttl=86400, show_spinner=False)
def lookup_zip(zip_code: str):
    """Return a place dict, or None if the ZIP does not exist."""
    if not re.fullmatch(r"\d{5}", zip_code or ""):
        return None
    r = requests.get(f"https://api.zippopotam.us/us/{zip_code}", headers=UA, timeout=TIMEOUT)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    p = r.json()["places"][0]
    return {
        "zip": zip_code,
        "city": p["place name"],
        "state": p["state"],
        "state_abbr": p["state abbreviation"],
        "lat": float(p["latitude"]),
        "lon": float(p["longitude"]),
    }


# ---------- Weather ----------
WEATHER_CODES = {
    0: ("Clear", "☀️"), 1: ("Mostly clear", "🌤️"), 2: ("Partly cloudy", "⛅"), 3: ("Cloudy", "☁️"),
    45: ("Fog", "🌫️"), 48: ("Freezing fog", "🌫️"),
    51: ("Light drizzle", "🌦️"), 53: ("Drizzle", "🌦️"), 55: ("Heavy drizzle", "🌧️"),
    56: ("Freezing drizzle", "🌧️"), 57: ("Freezing drizzle", "🌧️"),
    61: ("Light rain", "🌦️"), 63: ("Rain", "🌧️"), 65: ("Heavy rain", "🌧️"),
    66: ("Freezing rain", "🌧️"), 67: ("Freezing rain", "🌧️"),
    71: ("Light snow", "🌨️"), 73: ("Snow", "🌨️"), 75: ("Heavy snow", "❄️"), 77: ("Snow grains", "❄️"),
    80: ("Showers", "🌦️"), 81: ("Showers", "🌧️"), 82: ("Heavy showers", "🌧️"),
    85: ("Snow showers", "🌨️"), 86: ("Heavy snow showers", "❄️"),
    95: ("Thunderstorms", "⛈️"), 96: ("Storms with hail", "⛈️"), 99: ("Storms with hail", "⛈️"),
}


def describe(code):
    return WEATHER_CODES.get(code, ("Unknown", "🌡️"))


@st.cache_data(ttl=600, show_spinner=False)
def get_weather(lat, lon):
    return _get(
        "https://api.open-meteo.com/v1/forecast",
        latitude=lat, longitude=lon, timezone="auto", forecast_days=7,
        temperature_unit="fahrenheit", wind_speed_unit="mph", precipitation_unit="inch",
        current="temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code",
        hourly="temperature_2m,precipitation_probability",
        daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
              "sunrise,sunset,uv_index_max",
    ).json()


@st.cache_data(ttl=1800, show_spinner=False)
def get_air_quality(lat, lon):
    data = _get("https://air-quality-api.open-meteo.com/v1/air-quality",
                latitude=lat, longitude=lon, current="us_aqi").json()
    return data.get("current", {}).get("us_aqi")


@st.cache_data(ttl=300, show_spinner=False)
def get_alerts(lat, lon):
    """Active National Weather Service alerts for this point."""
    data = _get("https://api.weather.gov/alerts/active", point=f"{lat:.4f},{lon:.4f}").json()
    return [f["properties"] for f in data.get("features", [])]


# ---------- News (RSS) ----------
def parse_rss(content: bytes, limit=15):
    items = []
    for item in ET.fromstring(content).iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title or not link.startswith(("https://", "http://")):
            continue
        source = (item.findtext("source") or "").strip()
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3]
        try:
            when = parsedate_to_datetime(item.findtext("pubDate"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            when = None
        items.append({"title": title, "link": link, "source": source, "when": when})
        if len(items) >= limit:
            break
    return items


def age(when):
    if not when:
        return ""
    mins = int((datetime.now(timezone.utc) - when).total_seconds() // 60)
    if mins < 60:
        return f"{max(mins, 0)}m ago"
    if mins < 1440:
        return f"{mins // 60}h ago"
    return f"{mins // 1440}d ago"


HEADLINE_FEEDS = {
    "Top stories": "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en",
    "NPR": "https://feeds.npr.org/1001/rss.xml",
    "BBC World": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "Business": "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=en-US&gl=US&ceid=US:en",
    "Sports": "https://news.google.com/rss/headlines/section/topic/SPORTS?hl=en-US&gl=US&ceid=US:en",
    "Technology": "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-US&gl=US&ceid=US:en",
}


@st.cache_data(ttl=600, show_spinner=False)
def get_feed(url, limit=15):
    return parse_rss(_get(url).content, limit)


@st.cache_data(ttl=86400, show_spinner=False)
def get_county(lat, lon):
    """County name (for example "Vance County") from the FCC's free area lookup."""
    results = _get("https://geo.fcc.gov/api/census/area", lat=lat, lon=lon, format="json").json()["results"]
    name = results[0]["county_name"].strip()
    return name if re.search(r"(County|Parish|Borough|Area|city|Municipality)$", name) else f"{name} County"


def is_lookalike(item, city, county):
    """True for stories about e.g. Hendersonville or Henderson County when you live in Henderson."""
    text = f"{item['title']} {item['source']}".lower()
    city, county = city.lower(), county.lower()
    if re.search(rf"\b{re.escape(city)}ville\b", text):
        return True
    return county != f"{city} county" and f"{city} county" in text


def local_news(place, extra="", limit=15):
    city, state, abbr = place["city"], place["state"], place["state_abbr"]
    try:
        county = get_county(place["lat"], place["lon"])
    except Exception as e:  # news still works without the county
        print(f"County lookup: {e!r}")
        county = ""
    # two simple searches work more predictably than one with nested AND / OR
    searches = [f'"{city} {abbr}" OR "{city}, {state}"']
    if county:
        searches.append(f'"{county}" "{state}"')
    exclude = f'-"{city}ville"'
    if county and county.lower() != f"{city} county".lower():
        exclude += f' -"{city} County"'
    found = {}
    for search in searches:
        query = f"{search} {extra} {exclude} when:30d"
        for i in get_feed("https://news.google.com/rss/search?q="
                          f"{quote_plus(query)}&hl=en-US&gl=US&ceid=US:en", 60):
            if not is_lookalike(i, city, county):
                found.setdefault(i["title"].lower(), i)
    items = list(found.values())
    oldest = datetime.min.replace(tzinfo=timezone.utc)
    return sorted(items, key=lambda i: i["when"] or oldest, reverse=True)[:limit]


# ---------- Markets ----------
INDEXES = {
    "^GSPC": "S&P 500", "^DJI": "Dow", "^IXIC": "Nasdaq", "^RUT": "Russell 2000",
    "^TNX": "10-yr yield", "CL=F": "Crude oil", "GC=F": "Gold", "BTC-USD": "Bitcoin",
}


@st.cache_data(ttl=300, show_spinner=False)
def get_quotes(symbols: tuple):
    """Daily closes for the past month. Uses yfinance (unofficial Yahoo Finance data)."""
    import yfinance as yf

    out = {}
    for sym in symbols:
        try:
            closes = yf.Ticker(sym).history(period="1mo", interval="1d")["Close"].dropna()
        except Exception:  # one bad symbol must not break the rest
            continue
        if len(closes) >= 2:
            last, prev = float(closes.iloc[-1]), float(closes.iloc[-2])
            out[sym] = {"last": last, "change": last - prev,
                        "pct": (last - prev) / prev * 100 if prev else 0.0,
                        "asof": closes.index[-1].date(), "history": closes}
    if not out:
        raise RuntimeError("No market data returned")  # raising keeps the failure out of the cache
    return out


# ---------- Radio (radio-browser.info, a free community directory) ----------
RADIO_SERVERS = [
    "https://de1.api.radio-browser.info",
    "https://de2.api.radio-browser.info",
    "https://nl1.api.radio-browser.info",
    "https://at1.api.radio-browser.info",
]


def _miles(lat1, lon1, lat2, lon2):
    from math import asin, cos, radians, sin, sqrt
    a = (sin(radians(lat2 - lat1) / 2) ** 2
         + cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lon2 - lon1) / 2) ** 2)
    return 7917.6 * asin(sqrt(a))


def clean_stations(raw, lat=None, lon=None):
    """Keep streams a browser on an https page can play; nearest first when location is known."""
    seen, out = set(), []
    for s in raw:
        url = s.get("url_resolved") or ""
        name = (s.get("name") or "").strip()
        if not name or not url.startswith("https://") or s.get("hls") or name.lower() in seen:
            continue
        seen.add(name.lower())
        miles = None
        if lat is not None and s.get("geo_lat") is not None and s.get("geo_long") is not None:
            miles = _miles(lat, lon, float(s["geo_lat"]), float(s["geo_long"]))
        out.append({"id": s.get("stationuuid"), "name": name, "url": url,
                    "tags": s.get("tags") or "", "codec": (s.get("codec") or "").upper(),
                    "miles": miles})
    out.sort(key=lambda s: (s["miles"] is None, s["miles"] or 0))
    return out


@st.cache_data(ttl=3600, show_spinner=False)
def search_stations(state="", name="", tag="", lat=None, lon=None):
    params = {"countrycode": "US", "hidebroken": "true", "order": "clickcount",
              "reverse": "true", "limit": 200}
    if state:
        params.update(state=state, stateExact="true")
    if name:
        params["name"] = name
    if tag:
        params["tag"] = tag
    error = None
    for server in RADIO_SERVERS:
        try:
            raw = _get(f"{server}/json/stations/search", **params).json()
            return clean_stations(raw, lat, lon)[:60]
        except (requests.RequestException, ValueError) as e:
            error = e
    raise RuntimeError(f"Radio directory unavailable: {error}")

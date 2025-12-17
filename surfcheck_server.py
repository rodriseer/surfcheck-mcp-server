import os
import logging
from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta, timezone

import httpx
from pydantic import BaseModel, Field
from mcp.server.fastmcp import FastMCP

# logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# MCP server
mcp = FastMCP(
    name="surfcheck-server",
    instructions=(
        "A Model Context Protocol server that checks surf conditions by "
        "combining marine forecast (waves & wind) and tide data for a given "
        "latitude/longitude. Use this tool whenever the user asks about surf, "
        "waves, or conditions for a specific spot."
    ),
)

# helper: API keys here
def get_stormglass_api_key() -> Optional[str]:
    return os.getenv("STORMGLASS_API_KEY")

def get_worldtides_api_key() -> Optional[str]:
    # make sure your env var is named exactly like this
    return os.getenv("WORLDTIDES_API_KEY")

# open meteo client (no key required here)
async def fetch_open_meteo(lat: float, lon: float, hours: int = 6) -> Dict[str, Any]:
    """Fetch wave height/direction/period from Open-Meteo Marine."""
    base_url = "https://marine-api.open-meteo.com/v1/marine"

    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": "wave_height,wave_direction,wave_period",
        "timezone": "auto",
    }

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(base_url, params=params)
        resp.raise_for_status()
        data = resp.json()

    # trim requested number of hours if available
    hourly = data.get("hourly", {})
    result = {
        "time": hourly.get("time", [])[:hours],
        "wave_height": hourly.get("wave_height", [])[:hours],
        "wave_direction": hourly.get("wave_direction", [])[:hours],
        "wave_period": hourly.get("wave_period", [])[:hours],
    }
    return result


# helper stormGlass client (requires API key)
async def fetch_stormglass(lat: float, lon: float, hours: int = 6) -> Optional[Dict[str, Any]]:
    """Fetch wave + wind + water temp from StormGlass, if API key is present."""
    api_key = get_stormglass_api_key()
    if not api_key:
        logger.info("STORMGLASS_API_KEY not set; skipping StormGlass data.")
        return None

    url = "https://api.stormglass.io/v2/weather/point"

    start = datetime.now(timezone.utc)
    end = start + timedelta(hours=hours)

    params_list = [
        "waveHeight",
        "waveDirection",
        "wavePeriod",
        "windSpeed",
        "waterTemperature",
    ]

    params = {
        "lat": lat,
        "lng": lon,
        "params": ",".join(params_list),
        "start": int(start.timestamp()),
        "end": int(end.timestamp()),
    }

    headers = {"Authorization": api_key}

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(url, params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    hours_data = data.get("hours", [])[:hours]
    return {"hours": hours_data}


# helper WorldTides client (requires API key)
async def fetch_worldtides(lat: float, lon: float, hours: int = 24) -> Optional[Dict[str, Any]]:
    """Fetch tide heights for the next period from WorldTides, if API key is present."""
    api_key = get_worldtides_api_key()
    if not api_key:
        logger.info("WORLDTIDES_API_KEY not set; skipping WorldTides data.")
        return None

    base_url = "https://www.worldtides.info/api/v3"

    params = {
        "heights": "",
        "lat": lat,
        "lon": lon,
        "key": api_key,
        "start": int(datetime.now(timezone.utc).timestamp()),
        "length": hours * 3600,
    }

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(base_url, params=params)
        resp.raise_for_status()
        data = resp.json()

    heights = data.get("heights", [])
    return {
        "heights": heights
    }

# helper NOAA water temp fetcher
async def fetch_noaa_water_temp_c(station: str) -> Optional[float]:
    """
    Uses NOAA CO-OPS Data API to fetch latest water temperature (JSON).
    Docs: https://api.tidesandcurrents.noaa.gov/api/prod/ (CO-OPS Data API)
    """
    url = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
    params = {
        "product": "water_temperature",
        "application": "surfcheck-mcp",
        "station": station,
        "date": "latest",
        "time_zone": "gmt",
        "units": "metric",
        "format": "json",
    }

    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(url, params=params)
        r.raise_for_status()
        data = r.json()

    # Typical structure: {"data":[{"t":"YYYY-MM-DD HH:MM","v":"5.0",...}]}
    rows = data.get("data") or []
    if not rows:
        return None

    v = rows[0].get("v")
    try:
        return float(v)
    except Exception:
        return None



# fixed spots, my local surfing spot, ocean city md
SPOTS: Dict[str, Dict[str, Any]] = {
    "ocean city": {
        "lat": 38.3280,
        "lon": -75.0849,
        "noaa_station": "8570283",
        "ndbc_station": "ocim2",
        "aliases": [
            "ocean city",
            "ocean city md",
            "ocean city maryland",
            "ocmd",
            "oc md",
        ],
    }
}

def resolve_spot_name(name: str) -> Optional[Dict[str, Any]]:
    key = (name or "").strip().lower()
    if not key:
        return None

    # direct match
    if key in SPOTS:
        return SPOTS[key]

    # alias match
    for spot_key, spot in SPOTS.items():
        for a in spot.get("aliases", []):
            if key == a.lower():
                return spot
    return None

class SurfCheckResult(BaseModel):
    wetsuit_recommendation: Optional[str] = None
    wetsuit_confidence: Optional[str] = None

    """Overall surf check result combining multiple data sources."""
    lat: float
    lon: float
    hours_requested: int = Field(..., description="Forecast horizon in hours")
    sources_used: List[str]
    open_meteo: Optional[Dict[str, Any]] = None
    stormglass: Optional[Dict[str, Any]] = None
    worldtides: Optional[Dict[str, Any]] = None
    notes_for_model: str = Field(
        ...,
        description=(
            "Guidance for the LLM on how to interpret this data. The model should "
            "turn this structured info into a user-facing explanation about surf "
            "conditions, including wave size, period, wind, and tide timing."
        ),
    )

# wetsuit recommendation logic
def c_to_f(c: float) -> float:
    return (c * 9.0 / 5.0) + 32.0

def recommend_wetsuit_from_water_temp_f(water_f: float, wind_speed_mps: Optional[float] = None) -> str:
    # simple, practical rules surfers actually use
    # optional wind bump: if windy, go one step warmer
    windy = (wind_speed_mps is not None and wind_speed_mps >= 8.0)  # ~18 mph

    # base recommendation by water temp
    if water_f >= 75:
        rec = "No wetsuit (trunks/bikini)."
    elif 70 <= water_f < 75:
        rec = "Springsuit or 2mm top (optional)."
    elif 65 <= water_f < 70:
        rec = "2/2mm or 3/2mm full suit (comfort choice)."
    elif 60 <= water_f < 65:
        rec = "3/2mm full suit."
    elif 55 <= water_f < 60:
        rec = "4/3mm full suit (consider booties if you run cold)."
    elif 50 <= water_f < 55:
        rec = "5/4mm full suit + booties (gloves optional)."
    elif 45 <= water_f < 50:
        rec = "5/4mm hooded (or 6/5) + booties + gloves."
    else:
        rec = "6/5mm hooded + thick booties + gloves."

    if windy and water_f < 70:
        rec += " Wind is strong—consider going one step warmer."
    return rec

def extract_stormglass_water_temp_c(stormglass_data: Optional[Dict[str, Any]]) -> Optional[float]:
    """
    StormGlass returns hours like:
    {"waterTemperature": {"sg": 12.3, ...}, "windSpeed": {"sg": 5.1, ...}}
    We'll grab the first hour and a common provider key if present.
    """
    if not stormglass_data:
        return None
    hours = stormglass_data.get("hours") or []
    if not hours:
        return None

    first = hours[0]
    wt = first.get("waterTemperature")
    if isinstance(wt, dict):
        # try common keys
        for k in ("sg", "noaa", "meto", "dwd", "icon", "ecmwf"):
            if k in wt and isinstance(wt[k], (int, float)):
                return float(wt[k])
    elif isinstance(wt, (int, float)):
        return float(wt)

    return None

def extract_stormglass_wind_speed_mps(stormglass_data: Optional[Dict[str, Any]]) -> Optional[float]:
    if not stormglass_data:
        return None
    hours = stormglass_data.get("hours") or []
    if not hours:
        return None
    first = hours[0]
    ws = first.get("windSpeed")
    if isinstance(ws, dict):
        for k in ("sg", "noaa", "meto", "dwd", "icon", "ecmwf"):
            if k in ws and isinstance(ws[k], (int, float)):
                return float(ws[k])
    elif isinstance(ws, (int, float)):
        return float(ws)
    return None

# MCP tool: surf check general
@mcp.tool()
async def surf_check(
    lat: float = Field(description="Latitude of the surf spot, in decimal degrees."),
    lon: float = Field(description="Longitude of the surf spot, in decimal degrees."),
    hours: int = Field(
        default=6,
        ge=1,
        le=24,
        description="How many hours ahead to look at conditions (1–24).",
    ),
) -> SurfCheckResult:
    """
    Get surf conditions for a given latitude and longitude.

    Combines:
    - Open-Meteo Marine: wave height, direction, period
    - StormGlass (if available): wave, wind, and water temperature
    - WorldTides (if available): tide heights over time

    The LLM should summarize this into: wave size, quality, tide stage,
    wind conditions, and whether it's likely good, okay, or bad for surfing.
    """
    logger.info(f"surf_check called for lat={lat}, lon={lon}, hours={hours}")

    sources_used: List[str] = []
    open_meteo_data: Optional[Dict[str, Any]] = None
    stormglass_data: Optional[Dict[str, Any]] = None
    worldtides_data: Optional[Dict[str, Any]] = None
    water_c: Optional[float] = None
    wind_mps: Optional[float] = None

    # Open-Meteo
    try:
        open_meteo_data = await fetch_open_meteo(lat, lon, hours=hours)
        sources_used.append("open-meteo-marine")
    except Exception as e:
        logger.error(f"Open-Meteo error: {e}")

    # StormGlass
    try:
        sg = await fetch_stormglass(lat, lon, hours=hours)
        if sg is not None:
            stormglass_data = sg
            sources_used.append("stormglass")
            water_c = extract_stormglass_water_temp_c(stormglass_data)
            wind_mps = extract_stormglass_wind_speed_mps(stormglass_data)
    except Exception as e:
        logger.error(f"StormGlass error: {e}")

    # WorldTides
    try:
        wt = await fetch_worldtides(lat, lon, hours=hours)
        if wt is not None:
            worldtides_data = wt
            sources_used.append("worldtides")
    except Exception as e:
        logger.error(f"WorldTides error: {e}")

    if not sources_used:
        notes = (
            "No surf data sources were available. The model should explain this "
            "to the user and ask them to check API keys or try again later."
        )
    else:
        notes = (
            "Use open_meteo.wave_height and wave_period as the primary wave info. "
            "Use stormglass.windSpeed and waterTemperature if present. "
            "Use worldtides.heights to infer if the tide is rising or falling. "
            "Summarize for a surfer: how big the waves are (in meters and feet), their "
            "period (short < 7s = weak wind swell; 8–11s = decent; 12s+ = powerful), "
            "wind strength (strong onshore wind is bad; light/offshore is good), "
            "and how the current tide stage affects the spot in general."
        )

    # wetsuit recommendation
    wetsuit_rec = None
    wetsuit_conf = None

    if water_c is None:
        # fallback: Ocean City NOAA station
        try:
            water_c = await fetch_noaa_water_temp_c("8570283")
            if water_c is not None:
                sources_used.append("noaa-coops-water-temp")
        except Exception as e:
            logger.error(f"NOAA water temp error: {e}")

    if water_c is not None:
        water_f = c_to_f(water_c)
        wetsuit_rec = recommend_wetsuit_from_water_temp_f(water_f, wind_speed_mps=wind_mps)
        wetsuit_conf = "high"
    else:
        wetsuit_rec = "No water temperature available—wetsuit recommendation is uncertain. If you add StormGlass waterTemperature, I can be precise."
        wetsuit_conf = "low"

    return SurfCheckResult(
        lat=lat,
        lon=lon,
        hours_requested=hours,
        sources_used=sources_used,
        open_meteo=open_meteo_data,
        stormglass=stormglass_data,
        worldtides=worldtides_data,
        notes_for_model=notes,
        wetsuit_recommendation=wetsuit_rec,
        wetsuit_confidence=wetsuit_conf,
    )

# MCP tool: surf check by spot name
@mcp.tool()
async def surf_check_spot(
    spot: str = Field(description="Spot name, e.g. 'Ocean City'."),
    hours: int = Field(default=6, ge=1, le=24, description="How many hours ahead (1–24)."),
) -> SurfCheckResult:
    resolved = resolve_spot_name(spot)
    if not resolved:
        # Return a helpful response without crashing
        return SurfCheckResult(
            lat=0.0,
            lon=0.0,
            hours_requested=hours,
            sources_used=[],
            notes_for_model=(
                f"Unknown spot name '{spot}'. Ask the user for a lat/lon, or tell them "
                "the supported spot names (e.g., Ocean City) and suggest adding new spots."
            ),
        )

    return await surf_check(lat=resolved["lat"], lon=resolved["lon"], hours=hours)

def main():
    logger.info("Starting SurfCheck MCP Server...")
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

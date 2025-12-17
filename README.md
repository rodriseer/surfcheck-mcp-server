# SurfCheck MCP Server

SurfCheck is a **Model Context Protocol (MCP) server** that provides real-time surf condition data by combining multiple marine data sources into a single, structured response.

It is designed to be used by LLM-based agents or applications that need reliable surf forecasts, tide context, and wetsuit recommendations.

---

## What This Server Does

Given a surf spot (latitude/longitude or supported spot name), the server aggregates:

-  Wave height, direction, and period (Open-Meteo Marine)
-  Wind speed and water temperature (StormGlass, optional)
-  Tide height data (WorldTides, optional)
-  Wetsuit recommendations based on water temperature and wind

The MCP server returns structured data that an LLM can turn into a clear, surfer-friendly explanation.

---

## Tech Stack

- Python
- FastAPI
- Model Context Protocol (FastMCP)
- httpx (async HTTP requests)
- Pydantic

---

## Requirements

- Python 3.10+
- `uv` (recommended) or `pip`
- Optional API keys:
  - StormGlass (`STORMGLASS_API_KEY`)
  - WorldTides (`WORLDTIDES_API_KEY`)

The server still works without paid APIs using Open-Meteo and NOAA fallback data.

---

## Installation

Clone the repository:

```bash
git clone https://github.com/rodriseer/surfcheck-mcp-server.git

Create and activate a virtual environment:
cd surfcheck-mcp-server
python -m venv .venv
source .venv/bin/activate  # macOS/Linux
.venv\Scripts\Activate.ps1 # Windows

Install dependencies:
pip install -r requirements.txt

or, if using uv:
uv sync

Running the MCP Server
Start the server locally:
python main.py

The server will run at:
http://127.0.0.1:10000

The MCP HTTP endpoint is mounted at:
/surf

Using with MCP Clients
This server is compatible with MCP-enabled tools and agents.
Example MCP client configuration:

{
  "servers": {
    "surfcheck": {
      "type": "http",
      "url": "http://127.0.0.1:10000/surf"
    }
  }
}

Once connected, agents can call:
surf_check
surf_check_spot

Supported Surf Spots
Currently supported:
Ocean City, MD

More spots can be added easily in surfcheck_server.py.

Why This Project
This project explores:
- Tool-based LLM integration using MCP
- Structured data contracts for AI agents
- Async API aggregation
- Practical decision logic (surf quality + wetsuits)
- Built as a learning and portfolio project.




























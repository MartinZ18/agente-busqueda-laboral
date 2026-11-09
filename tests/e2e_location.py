"""E2E: searches without country/province fall back to the profile location.

Needs a profile.json with a location like "Argentina (Mendoza)". Run: python tests/e2e_location.py
"""
import asyncio, json, sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent; cfg = json.loads((ROOT/".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["busqueda-laboral"]
async def main():
    async with stdio_client(StdioServerParameters(command=cfg["command"], args=cfg["args"], env=cfg["env"], cwd=str(ROOT))) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            res = (await s.call_tool("search_many", {"searches": [{"query": "python", "source": "getonboard"}, {"query": "ia", "source": "getonboard"}, {"query": "programador", "source": "computrabajo"}]})).content[0].text
            d = json.loads(res)
            bad = [x for x in d.get("resultados", []) if x["source"] == "getonboard" and x.get("remote") != "fully_remote" and "argentina" not in str(x.get("location","")).lower()]
            ct = [x["location"] for x in d.get("resultados", []) if x["source"] == "computrabajo"]
            print("getonboard items:", sum(x["source"]=="getonboard" for x in d.get("resultados", [])), "bad:", bad)
            print("computrabajo locations:", ct[:6])
            print("FAIL" if bad else "OK")
            return 1 if bad else 0
sys.exit(asyncio.run(main()))

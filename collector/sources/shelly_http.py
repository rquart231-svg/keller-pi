"""Shelly Gen2/Gen3 ueber die lokale RPC-API (kein Cloud-Zugriff)."""
import requests


class Source:
    def __init__(self, name, cfg):
        self.url = f"http://{cfg['host']}/rpc/Shelly.GetStatus"

    def read(self):
        st = requests.get(self.url, timeout=5).json()
        sw = st.get("switch:0", {})
        out = [("relay_on", 1.0 if sw.get("output") else 0.0, None)]
        if "temperature" in sw:
            out.append(("device_temp", sw["temperature"].get("tC"), "°C"))
        return out

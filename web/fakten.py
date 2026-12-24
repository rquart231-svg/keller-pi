"""Faktenpflege (Nutzerwunsch 21.12.2026): alle festen Annahmen an EINEM Ort, mit Quelle, Stand und Pruefdatum,
dazu ein leichter Plausibilitaetswaechter fuer Live-Werte. Keine KI im Betrieb:
- /api/fakten liefert die Liste; die Energie-Seite zeigt „Stand“ und markiert ueberfaellige Eintraege.
- Ueberfaellige Fakten und unplausible Live-Werte landen im Quellen-Zustand (factsx.SRC) -> der Waechter schickt
  nach 24 h einen Push, wie bei ausgefallenen Quellen.
- Einmal im Monat gleicht eine kurze automatische Pruefung NUR diese Liste mit den Quellen ab und meldet sich nur bei
  Aenderungen. Wo ein Wert im Code steht, sagt `ort`."""
import time
from datetime import date

from fastapi import APIRouter

from energy import vm_instant
from factsx import mark

router = APIRouter(prefix="/api")

# id, Beschreibung, Wert, Einheit, Quelle, URL, Stand (Datum der Quelle), naechste Pruefung, Ort im Code
FAKTEN = [
    ("ntc", "Grenzkuppelkapazität Deutschland (Summe)", 29, "GW", "Modo Energy, 2025",
     "https://modoenergy.com/research/de/german-grid-balancing-interconnection-or-batteries-july-2025",
     "2025-07-01", "2027-01-31", "web/static/netz.js NF.ntc"),
    ("pump_gw", "Pumpspeicher-Turbinenleistung Deutschland", 6.5, "GW", "Fraunhofer ISE Energy-Charts / BNetzA, gerundet",
     "https://www.energy-charts.info", "2025-01-01", "2027-01-31", "web/static/netz.js NF.pump"),
    ("pump_gwh", "Speicherinhalt aller deutschen Pumpspeicher", 40, "GWh", "Fraunhofer ISE / BNetzA, gerundet",
     "https://www.energy-charts.info", "2025-01-01", "2027-01-31", "web/netzplus.py PUMP_GWH"),
    ("fcr", "Primärregelleistung Kontinentaleuropa je mHz", 15, "MW/mHz", "ENTSO-E (3000 MW bei 200 mHz)",
     "https://www.entsoe.eu", "2024-01-01", "2027-12-31", "web/netzplus.py FCR_MW_PER_MHZ"),
    ("kohleausstieg", "Kohleausstieg spätestens", 2038, "Jahr", "Kohleverstromungsbeendigungsgesetz (KVBG)",
     "https://www.gesetze-im-internet.de/kvbg/", "2020-08-08", "2027-06-30", "netz.js Gedankenexperiment (Text)"),
    ("kernkraft_aus", "Letzte Kernkraftwerke abgeschaltet", "2023-04-15", "Datum", "Atomgesetz / BMUV",
     "https://www.base.bund.de", "2023-04-15", "2028-12-31", "netz.js Gedankenexperiment (Text)"),
    ("ziel_pv_2030", "Ausbauziel Photovoltaik 2030", 215, "GW", "EEG 2023 §4 (Energy-Charts Plan-Pfad)",
     "https://www.gesetze-im-internet.de/eeg_2014/__4.html", "2023-01-01", "2027-01-31", "Energy-Charts installed_power (automatisch)"),
    ("ziel_won_2030", "Ausbauziel Wind an Land 2030", 115, "GW", "EEG 2023 §4",
     "https://www.gesetze-im-internet.de/eeg_2014/__4.html", "2023-01-01", "2027-01-31", "Energy-Charts installed_power (automatisch)"),
    ("ziel_woff_2030", "Ausbauziel Wind auf See 2030", 30, "GW", "WindSeeG §1",
     "https://www.gesetze-im-internet.de/windseeg/__1.html", "2023-01-01", "2027-01-31", "Energy-Charts installed_power (automatisch)"),
    ("strompreis_anteile", "Haushaltsstrompreis und Bestandteile", 37.3, "ct/kWh", "BDEW-Strompreisanalyse 10/2026",
     "https://www.bdew.de/service/daten-und-grafiken/bdew-strompreisanalyse/", "2026-10-01", "2027-02-28", "web/grid.py price_parts"),
    ("stromsteuer", "Stromsteuer", 2.05, "ct/kWh", "StromStG §3",
     "https://www.gesetze-im-internet.de/stromstg/__3.html", "2026-01-01", "2027-01-31", "config/app.yaml tariff.stromsteuer"),
    ("netzentgelt", "Netzentgelt E.DIS (Arbeitspreis netto)", 5.47, "ct/kWh", "E.DIS-Preisblatt 2026, Niederspannung ohne Leistungsmessung",
     "https://www.e-dis-netz.de/content/dam/revu-global/e-dis-netz/dokumente/Preisblaetter_Netzentgelte_Strom_20260101.pdf", "2026-01-01", "2027-01-31", "config/app.yaml tariff.dynamic.netzentgelt"),
    ("umlagen", "Umlagen (KWKG, besondere Netznutzung, Offshore), netto", "2026: 2,946 · ab 01.01.2027: 3,621", "ct/kWh",
     "Übertragungsnetzbetreiber (netztransparenz.de)", "https://www.netztransparenz.de", "2026-10-25", "2027-11-15",
     "config/app.yaml tariff.dynamic (umlagen, ab)"),
    ("eeg_konto", "EEG-Förderung (Konto der Netzbetreiber)", 16.5, "Mrd. €/Jahr", "Übertragungsnetzbetreiber, EEG-Konto",
     "https://www.netztransparenz.de/de-de/Erneuerbare-Energien-und-Umlagen/EEG/EEG-Konto", "2026-10-15", "2027-01-31", "web/static/netz.js KOST.eeg"),
    ("netzengpass", "Kosten Netzengpassmanagement", 3.08, "Mrd. €/Jahr", "Bundesregierung, BT-Drs. 21/7804",
     "https://dip.bundestag.de", "2026-10-01", "2027-06-30", "web/static/netz.js KOST.eng"),
    ("einwohner", "Einwohner Deutschland", 83.5, "Mio.", "Destatis",
     "https://www.destatis.de", "2025-12-31", "2027-06-30", "web/static/netz.js KOST.ew"),
    ("co2_faktoren", "CO₂ je kWh nach Energieträger (direkt)", "Braunkohle 1119, Steinkohle 860, Gas 394, Sonstige 600 (Annahme)", "g/kWh",
     "Umweltbundesamt, Climate Change 16/2026 (Werte 2025, vorläufig; Bezug dort: Stromverbrauch)",
     "https://www.umweltbundesamt.de/system/files/medien/11850/publikationen/2026-03/16_2026_CC.pdf", "2026-03-31", "2027-06-30", "web/energy.py MIX"),
    ("einspeiseverguetung", "Einspeisevergütung eigene Anlage", 7.51, "ct/kWh", "DGS-Arbeitshilfe EEG-Vergütungssätze ab 01.08.2026",
     "https://www.bundesnetzagentur.de", "2026-08-01", "2027-12-31", "config/app.yaml feed_in.ct_kwh"),
    ("wind_laender", "Wind an Land je Bundesland (installiert, Ende 2025)", 68067, "MW",
     "FA Wind und Solar, Status Windenergieausbau an Land 2025 (MaStR), Tabelle 5",
     "https://www.fachagentur-wind-solar.de/fileadmin/Veroeffentlichungen/Wind/Analysen/FA_Wind_Solar_Status_des_Windenergieausbaus_an_Land_Jahr_2025.pdf",
     "2025-12-31", "2027-02-28", "web/netzplus.py WIND_LAND"),
    ("offshore_see", "Wind auf See: Nordsee 7910 MW, Ostsee 1831 MW", 9741, "MW", "Deutsche WindGuard / BWE, Status Offshore 2025",
     "https://www.wind-energie.de/fileadmin/redaktion/dokumente/pressemitteilungen/2026/Status_des_Offshore-Windenergieausbaus_Jahr_2025.pdf",
     "2025-12-31", "2027-02-28", "web/netzplus.py OFFSHORE"),
    ("wea_anzahl", "Windräder in Betrieb Ende 2025: 29.226 an Land, 1.680 auf See", 30906, "Anlagen",
     "FA Wind und Solar (an Land, Tabelle 1) und Deutsche WindGuard / BWE (auf See), Status 2025",
     "https://www.fachagentur-wind-solar.de/fileadmin/Veroeffentlichungen/Wind/Analysen/FA_Wind_Solar_Status_des_Windenergieausbaus_an_Land_Jahr_2025.pdf",
     "2025-12-31", "2027-02-28", "web/static/netz.js WKA"),
    ("pv_anlagen", "Photovoltaikanlagen mit Netzeinspeisung Ende 2025 (Balkonkraftwerke meist nicht erfasst)", 4.8, "Mio.",
     "Statistisches Bundesamt, Pressemitteilung 12.03.2026 (Marktstammdatenregister)",
     "https://www.destatis.de/DE/Presse/Pressemitteilungen/2026/03/PD26_N017_43.html", "2025-12-31", "2027-03-31",
     "web/static/netz.js WKA"),
    ("flaeche_2pct", "2 % der Landesfläche reichen für Wind an Land", 157, "GW", "Umweltbundesamt, 2-Prozent-Ziel (WindBG: Flächen bis Ende 2032; 157 GW = EEG-Ziel 2035)",
     "https://www.umweltbundesamt.de/themen/ausbau-der-windenergie-an-land-2-prozent-ziel", "2025-01-01", "2027-06-30",
     "web/netzplus.py WIND_2PCT_GW"),
    ("laender_anteile", "Stromverbrauch je Bundesland (Anteile, grob)", "NRW 24 %, BY 15 %, BW 13 % …", "%",
     "Länderarbeitskreis Energiebilanzen, gerundet", "https://www.lak-energiebilanzen.de", "2022-12-31", "2027-12-31",
     "web/static/netz.js NF.shares"),
]

# Plausible Bereiche fuer Live-Werte (sonst Messfehler oder Quelle defekt)
CHECKS = [
    ("Netzfrequenz am Haus", "last_over_time(deye_grid_frequency[5m])", 49.0, 51.0, "Hz"),
    ("Verbrauch Deutschland", "last_over_time(energy_charts_power_load[6h])", 25000, 95000, "MW"),
    ("Börsenpreis", "last_over_time(energy_charts_price_day_ahead[6h])", -50, 100, "ct/kWh"),   # gespeichert in ct/kWh, nicht €/MWh
]
_CHK = {"t": 0}


def run_checks():
    """Hoechstens alle 10 min: Live-Werte in plausiblen Grenzen? Faktenliste ueberfaellig (> 30 Tage nach Pruefdatum)?"""
    if time.time() - _CHK["t"] < 600:
        return
    _CHK["t"] = time.time()
    for name, q, lo, hi, unit in CHECKS:
        try:
            r = vm_instant(q)
            if not r:
                continue           # fehlende Daten meldet schon der Quellen-Waechter
            v = float(r[0]["value"][1])
            ok = lo <= v <= hi
            mark("Plausibel: " + name, ok, None if ok else ValueError(f"{v:g} {unit} außerhalb {lo:g}…{hi:g}"))
        except Exception:
            pass
    late = [f[0] for f in FAKTEN if (date.today() - date.fromisoformat(f[7])).days > 30]
    mark("Faktenliste aktuell", not late, None if not late else ValueError("überfällig: " + ", ".join(late)))


@router.get("/fakten")
def fakten():
    today = date.today()
    return {"today": today.isoformat(), "items": [
        {"id": i, "text": t, "value": v, "unit": u, "source": s, "url": url, "stand": st, "check_by": pb, "where": ort,
         "overdue": today > date.fromisoformat(pb)}
        for i, t, v, u, s, url, st, pb, ort in FAKTEN]}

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

# Zahlen der Ansicht „Energiewende auf einen Blick“ (Energie-Seite). Jeder Block hat unten in FAKTEN einen Eintrag „ew_…“ mit
# Quelle, Stand und Pruefdatum. Beim Nachtragen beides aendern; tests/web/test_auf_einen_blick.py prueft, ob „laeuft gut“ und
# „laeuft schlecht“ noch zu den Zahlen passen.
EW = {
    "jahr": 2026,                                   # letztes Jahr, vorlaeufig
    # CO2 der Stromerzeugung im Inland, Mio. t
    "co2": {1990: 367, 1995: 336, 2000: 328, 2005: 334, 2010: 314, 2015: 305, 2016: 304, 2017: 286, 2018: 272, 2019: 222, 2020: 187,
            2021: 215, 2022: 223, 2023: 172, 2024: 158, 2025: 154},
    # Erneuerbare am Bruttostromverbrauch, %
    "oeko": {2015: 31.6, 2016: 31.8, 2017: 36.2, 2018: 37.9, 2019: 42.2, 2020: 45.4, 2021: 41.7, 2022: 46.3, 2023: 52.9, 2024: 54.4,
             2025: 55.1, 2026: 58.6},
    # Stromausfall je Kunde und Jahr (SAIDI, ungeplant, ab 3 Minuten), Minuten
    "ausfall": {2014: 12.3, 2015: 12.7, 2016: 12.8, 2017: 15.1, 2018: 13.9, 2019: 12.2, 2020: 10.7, 2021: 12.7, 2022: 12.2, 2023: 12.8,
                2024: 11.7},
    # Erneuerbare am gesamten Energieverbrauch (Primaerenergie), %
    "primaer": {2015: 12.6, 2016: 12.5, 2017: 13.3, 2018: 13.9, 2019: 14.9, 2020: 16.6, 2021: 15.8, 2022: 17.5, 2023: 19.3, 2024: 20.1,
                2025: 20.8, 2026: 22.4},
    # Installiert und Ziel in GW; zubau = netto im Jahr „jahr“ nach „monate“ Monaten; noetig = GW je Jahr bis 2030 (Bundesnetzagentur)
    "solar": {"ist": 134.3, "ziel": 215, "zubau": 16.2, "noetig": 19.6, "jahr": 2026, "monate": 11, "stand": "November 2026"},
    "wind": {"ist": 72.5, "ziel": 115, "zubau": 4.4, "noetig": 9.4, "jahr": 2026, "monate": 11, "stand": "November 2026"},
    # Vorhaben nach EnLAG und BBPlG, km
    "netz": {"gesamt": 16879, "betrieb": 2983, "fertig": 1865, "stand": "Juni 2026"},
    # Haushalte 2.500 bis 5.000 kWh/Jahr mit Steuern, ct/kWh; Deutschland zuerst
    "preis": {"werte": [["Deutschland", 36.2], ["EU-Schnitt", 28.3], ["Frankreich", 24.9]], "stand": "1. Halbjahr 2026"},
    # Veraenderung der Treibhausgase gegenueber dem Vorjahr, Mio. t
    "sektor": {"werte": [["Verkehr", 2.1], ["Gebäude", 3.4]], "jahr": 2025},
    "quellen_gut": "Umweltbundesamt, Bundesnetzagentur, Ökostrom 2026 BDEW",
    "quellen_schlecht": "Eurostat, Bundesnetzagentur, Umweltbundesamt, AG Energiebilanzen",
}

# id, Beschreibung, Wert, Einheit, Quelle, URL, Stand (Datum der Quelle), naechste Pruefung, Ort im Code
FAKTEN = [
    ("ntc", "Grenzkuppelkapazität Deutschland (Summe)", 29, "GW", "Modo Energy, 2025",
     "https://modoenergy.com/research/de/german-grid-balancing-interconnection-or-batteries-july-2025",
     "2025-07-01", "2027-01-31", "web/static/netz.js NF.ntc"),
    ("pump_gw", "Pumpspeicher-Turbinenleistung Deutschland", 6.5, "GW", "Fraunhofer ISE Energy-Charts / BNetzA, gerundet",
     "https://www.energy-charts.info", "2025-01-01", "2027-01-31", "web/static/netz.js NF.pump"),
    ("pump_gwh", "Speicherinhalt aller deutschen Pumpspeicher", 40, "GWh", "Fraunhofer ISE / BNetzA, gerundet",
     "https://www.energy-charts.info", "2025-01-01", "2027-01-31", "web/netzplus.py PUMP_GWH, web/highlights.py SPEICHER_GWH"),
    ("batterie_gwh", "Alle Batteriespeicher in Deutschland zusammen (Heim-, Gewerbe- und Großspeicher), mindestens", 36, "GWh", "BSW-Solar vom 19.12.2026, zitiert nach Cleanthinking",
     "https://www.cleanthinking.de/drei-millionen-batteriespeicher/", "2026-12-19", "2027-06-30", "web/highlights.py SPEICHER_GWH"),
    ("kernkraft_gw", "Die drei letzten Kernkraftwerke (Isar 2, Emsland, Neckarwestheim 2) zusammen", 4, "GW", "Enerdata, April 2023 (gerundet)",
     "https://www.enerdata.net/publications/daily-energy-news/germany-shuts-down-its-last-remaining-nuclear-reactors-4-gw.html",
     "2023-04-15", "2028-12-31", "web/highlights.py KERNKRAFT_GW"),
    ("fcr", "Primärregelleistung Kontinentaleuropa je mHz", 15, "MW/mHz", "ENTSO-E (3000 MW bei 200 mHz)",
     "https://www.entsoe.eu", "2024-01-01", "2027-12-31", "web/netzplus.py FCR_MW_PER_MHZ"),
    ("kernkraft_aus", "Letzte Kernkraftwerke abgeschaltet", "2023-04-15", "Datum", "Atomgesetz / BMUV",
     "https://www.base.bund.de", "2023-04-15", "2028-12-31", "web/static/netz.js factsChart (Text)"),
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
     "web/netzplus.py WIND_2PCT_GW, web/highlights.py („gut doppelt so viele“)"),
    ("laender_anteile", "Stromverbrauch je Bundesland (Anteile, grob)", "NRW 24 %, BY 15 %, BW 13 % …", "%",
     "Länderarbeitskreis Energiebilanzen, gerundet", "https://www.lak-energiebilanzen.de", "2022-12-31", "2027-12-31",
     "web/static/netz.js NF.shares"),
    ("gas_tag", "Gasverbrauch Deutschland je Tag (864 TWh im Jahr 2025)", 2367, "GWh", "Bundesnetzagentur, 09.01.2026",
     "https://www.bundesnetzagentur.de/SharedDocs/Pressemitteilungen/DE/2026/20260109_JahresRueckblickGAS.html", "2025-12-31", "2027-02-28",
     "web/static/netz.js GAS_TAG"),
    ("ew_co2", "CO₂ der Stromerzeugung 2025 (1990: 367 Mio. t)", EW["co2"][2025], "Mio. t", "Umweltbundesamt, Climate Change 16/2026 (2025 geschätzt)",
     "https://www.umweltbundesamt.de/system/files/medien/11850/publikationen/2026-03/16_2026_CC.pdf", "2026-03-31", "2027-04-30", "web/fakten.py EW.co2"),
    ("ew_oeko", "Ökostrom am Stromverbrauch 2026, vorläufig", EW["oeko"][2026], "%", "BDEW, Stand 08.12.2026 (2015 bis 2025: Umweltbundesamt, AGEE-Stat)",
     "https://www.bdew.de/media/documents/STRERZ_Tabelle_2026_12_08.pdf", "2026-12-08", "2027-03-31", "web/fakten.py EW.oeko"),
    ("ew_ausfall", "Stromausfall je Kunde im Jahr 2024 (ungeplant, ab 3 Minuten)", EW["ausfall"][2024], "Minuten", "Bundesnetzagentur über BDEW",
     "https://www.bdew.de/media/documents/Versorgungszuverlaessigkeit_Strom_Entw_10J_o_jaehrlich_dw_online_FS_09102025.pdf", "2025-10-09", "2027-02-28", "web/fakten.py EW.ausfall"),
    ("ew_primaer", "Erneuerbare am gesamten Energieverbrauch 2026, vorläufig", EW["primaer"][2026], "%", "AG Energiebilanzen, 16.12.2026 (2015 bis 2025: Umweltbundesamt, AGEE-Stat)",
     "https://ag-energiebilanzen.de/der-energieverbrauch-ist-2026-deutlich-gesunken/", "2026-12-16", "2027-04-30", "web/fakten.py EW.primaer"),
    ("ew_solar", "Solar installiert (brutto)", EW["solar"]["ist"], "GW", "Bundesnetzagentur, EE-Statistik MaStR (letzter Monat geschätzt)",
     "https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/ErneuerbareEnergien/EE-Statistik/DL/EEStatistikMaStR.pdf?__blob=publicationFile",
     "2026-11-30", "2027-02-28", "web/fakten.py EW.solar"),
    ("ew_wind", "Wind an Land installiert (brutto)", EW["wind"]["ist"], "GW", "Bundesnetzagentur, EE-Statistik MaStR",
     "https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/ErneuerbareEnergien/EE-Statistik/DL/EEStatistikMaStR.pdf?__blob=publicationFile",
     "2026-11-30", "2027-02-28", "web/fakten.py EW.wind"),
    ("ew_noetig", "Nötiger Zubau bis 2030 je Jahr: Solar 19,6 GW, Wind an Land", EW["wind"]["noetig"], "GW", "Bundesnetzagentur, 08.01.2026",
     "https://www.bundesnetzagentur.de/SharedDocs/Pressemitteilungen/DE/2026/20260108_EEG.html", "2026-01-08", "2027-02-28", "web/fakten.py EW.solar, EW.wind"),
    ("ew_netz", "Neue Stromleitungen in Betrieb (von 16.879 km geplant)", EW["netz"]["betrieb"], "km", "Bundesnetzagentur, Netzausbau-Monitoring",
     "https://www.netzausbau.de/monitoring", "2026-06-30", "2027-02-28", "web/fakten.py EW.netz"),
    ("ew_preis", "Strompreis für Haushalte in Deutschland (EU 28,3, Frankreich 24,9)", EW["preis"]["werte"][0][1], "ct/kWh", "Eurostat, 1. Halbjahr 2026",
     "https://ec.europa.eu/eurostat/statistics-explained/index.php/Electricity_price_statistics", "2026-06-30", "2027-05-31", "web/fakten.py EW.preis"),
    ("ew_sektor", "Treibhausgase 2025 gegenüber 2024: Gebäude (Verkehr +2,1)", EW["sektor"]["werte"][1][1], "Mio. t", "Umweltbundesamt, März 2026",
     "https://www.umweltbundesamt.de/presse/pressemitteilungen/treibhausgasdaten-zeigen-klimaschutz-braucht-neuen", "2026-03-31", "2027-04-30", "web/fakten.py EW.sektor"),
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
    return {"today": today.isoformat(), "ew": EW, "items": [
        {"id": i, "text": t, "value": v, "unit": u, "source": s, "url": url, "stand": st, "check_by": pb, "where": ort,
         "overdue": today > date.fromisoformat(pb)}
        for i, t, v, u, s, url, st, pb, ort in FAKTEN]}

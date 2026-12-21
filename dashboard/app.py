import os
from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st
from dotenv import load_dotenv
from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

st.set_page_config(page_title="Navigation MSC Seaside", layout="wide")


@st.cache_data(ttl=600)
def query(cypher):
    auth = (os.environ["NEO4J_USERNAME"], os.environ["NEO4J_PASSWORD"])
    with GraphDatabase.driver(os.environ["NEO4J_URI"], auth=auth) as driver:
        return [r.data() for r in driver.execute_query(cypher)[0]]


ship = query("MATCH (s:Ship) RETURN s.name AS name, s.length_m AS length_m, "
             "s.beam_m AS beam_m, s.draft_m AS draft_m, "
             "s.speed_service_kn AS v_service, s.speed_max_kn AS v_max, "
             "s.passengers AS passengers")[0]
legs = pd.DataFrame(query("""
    MATCH (l:Leg)-[:DEPARTS_FROM]->(a:Port), (l)-[:ARRIVES_AT]->(b:Port)
    OPTIONAL MATCH (l)-[:CROSSES]->(z:WeatherZone)
    RETURN l.leg_id AS leg_id, l.order AS n, a.name AS depart_port,
           b.name AS arrivee_port, a.lat AS lat1, a.lon AS lon1,
           b.lat AS lat2, b.lon AS lon2, l.distance_nm AS milles,
           collect(z.name) AS zones, max(z.avg_wave_m) AS vague,
           max(z.avg_wind_kn) AS vent
    ORDER BY n"""))
regs = pd.DataFrame(query("""
    MATCH (:Ship)-[:SUBJECT_TO]->(g:Regulation)
    OPTIONAL MATCH (g)-[:APPLIES_TO]->(p:Port)
    RETURN g.name AS regle, g.max_sulphur_pct AS soufre_max_pct,
           collect(p.name) AS ports"""))

results_file = ROOT / "data" / "results.csv"
if not results_file.exists():
    st.error("Lancez d'abord : python optimization/speed_model.py")
    st.stop()
res = pd.read_csv(results_file)

st.title(f"Aide à la navigation : {ship['name']}")
st.caption("Données météo, distances, horaires et consommation : estimations et hypothèses.")

total, ref = res["carburant_t"].sum(), res["reference_t"].sum()
c1, c2, c3, c4 = st.columns(4)
c1.metric("Distance totale", f"{legs['milles'].sum():.0f} milles")
c2.metric("Carburant optimisé", f"{total:.0f} t")
c3.metric("CO2 émis", f"{total * 3.206:.0f} t")
c4.metric("Écart avec 21 nœuds partout", f"-{ref - total:.0f} t")

tab_map, tab_perf, tab_alert, tab_ship = st.tabs(
    ["Carte", "Performances", "Alertes et règles", "Fiche navire"])

with tab_map:
    ports = legs.rename(columns={"lat1": "lat", "lon1": "lon", "depart_port": "port"})
    st.pydeck_chart(pdk.Deck(
        map_style=None,
        initial_view_state=pdk.ViewState(latitude=39.5, longitude=4.5, zoom=4.3),
        layers=[
            pdk.Layer("LineLayer", legs, get_source_position="[lon1, lat1]",
                      get_target_position="[lon2, lat2]", get_color=[30, 100, 200],
                      get_width=3),
            pdk.Layer("ScatterplotLayer", ports, get_position="[lon, lat]",
                      get_radius=14000, get_fill_color=[220, 60, 60], pickable=True),
            pdk.Layer("TextLayer", ports, get_position="[lon, lat]", get_text="port",
                      get_size=13, get_pixel_offset=[0, -14]),
        ],
        tooltip={"text": "{port}"},
    ))
    st.caption("Les traits relient les ports en ligne droite : ce ne sont pas les routes réelles.")

with tab_perf:
    st.subheader("Carburant par tronçon (tonnes)")
    chart = res.set_index("leg_id")[["carburant_t", "reference_t"]]
    chart.columns = ["Optimisé", "21 nœuds"]
    st.bar_chart(chart, stack=False)
    st.dataframe(res, hide_index=True)

with tab_alert:
    seuil = st.slider("Seuil d'alerte pour les vagues (m)", 0.5, 3.0, 1.2, 0.1)
    for leg in legs.itertuples():
        nom = f"{leg.leg_id} {leg.depart_port} → {leg.arrivee_port}"
        if pd.notna(leg.vague) and leg.vague >= seuil:
            st.warning(f"{nom} : vagues {leg.vague} m, vent {leg.vent:.0f} nœuds "
                       f"({', '.join(leg.zones)})")
    st.subheader("Réglementations applicables")
    for reg in regs.itertuples():
        st.info(f"**{reg.regle}** : soufre maximal {reg.soufre_max_pct} %  \n"
                f"Ports concernés : {', '.join(reg.ports)}")

with tab_ship:
    st.table(pd.DataFrame({
        "Caractéristique": ["Longueur (m)", "Largeur (m)", "Tirant d'eau (m)",
                            "Vitesse de service (nœuds)", "Vitesse maximale (nœuds)",
                            "Passagers"],
        "Valeur": [f"{ship[k]:g}" for k in
                   ["length_m", "beam_m", "draft_m", "v_service", "v_max", "passengers"]],
    }))

import streamlit as st
import pandas as pd
from supabase import create_client
import google.generativeai as genai
import json
from datetime import datetime, date

# --- CONFIGURAZIONE PAGINA ---
st.set_page_config(page_title="Garage Famiglia", page_icon="🚗", layout="wide")

# --- CONNESSIONE DATABASE & AI ---
# Quando metterai l'app online, inserirai queste chiavi nei "Secrets" di Streamlit
SUPABASE_URL = st.secrets["SUPABASE_URL"]
SUPABASE_KEY = st.secrets["SUPABASE_KEY"]
GEMINI_API_KEY = st.secrets["GEMINI_API_KEY"]
APP_PASSWORD = st.secrets["APP_PASSWORD"]

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
genai.configure(api_key=GEMINI_API_KEY)

# --- SICUREZZA (LOGIN FAMIGLIA) ---
if "autenticato" not in st.session_state:
    st.session_state.autenticato = False

if not st.session_state.autenticato:
    st.title("🔐 Accesso Garage Famiglia")
    pwd = st.text_input("Inserisci la password di famiglia", type="password")
    if st.button("Entra"):
        if pwd == APP_PASSWORD:
            st.session_state.autenticato = True
            st.rerun()
        else:
            st.error("Password errata")
    st.stop()

# --- FUNZIONI DATABASE ---
def get_veicoli():
    res = supabase.table("veicoli").select("*").order("id").execute()
    return pd.DataFrame(res.data)

def get_spese():
    res = supabase.table("spese").select("*, veicoli(nome)").order("data", desc=True).execute()
    df = pd.DataFrame(res.data)
    if not df.empty:
        df["veicolo_nome"] = df["veicoli"].apply(lambda x: x["nome"] if x else "Sconosciuto")
    return df

# --- INTERFACCIA PRINCIPALE ---
st.title("🚗 Gestione Veicoli Famiglia")

tab1, tab2, tab3, tab4 = st.tabs(["⚡ Inserimento Rapido", "🤖 Agente AI", "🏍️ Schede Veicoli", "📊 Dashboard & Costi"])

df_veicoli = get_veicoli()

# ==========================================
# TAB 1: INSERIMENTO CLASSICO (PER FAMILIARI)
# ==========================================
with tab1:
    st.subheader("Registra una nuova spesa")
    if df_veicoli.empty:
        st.warning("Vai nella scheda 'Schede Veicoli' per aggiungere prima la tua prima auto o moto!")
    else:
        with st.form("form_spesa", clear_on_submit=True):
            col1, col2 = st.columns(2)
            with col1:
                veicolo_scelto = st.selectbox("Veicolo", df_veicoli["nome"].tolist())
                utente = st.selectbox("Chi ha pagato?", ["Io", "Partner", "Figlio/a", "Altro"])
                tipo_spesa = st.radio("Frequenza", ["Mensile / Corrente", "Annuale / Straordinaria"], horizontal=True)
            with col2:
                if tipo_spesa == "Mensile / Corrente":
                    categoria = st.selectbox("Categoria", ["Benzina / Carburante", "Pedaggi", "Lavaggio", "Parcheggio", "Varie"])
                else:
                    categoria = st.selectbox("Categoria", ["Assicurazione", "Bollo", "Revisione", "Tagliando", "Gomme", "Riparazione Extra"])
                
                importo = st.number_input("Importo (€)", min_value=0.0, step=0.50, format="%.2f")
                data_spesa = st.date_input("Data", value=date.today())

            with st.expander("Dettagli aggiuntivi (opzionali per rifornimenti/manutenzione)"):
                c1, c2, c3 = st.columns(3)
                litri = c1.number_input("Litri riforniti", min_value=0.0, step=0.1)
                km = c2.number_input("Km attuali veicolo", min_value=0, step=100)
                note = c3.text_input("Note (es. Distributore, officina...)")

            if st.form_submit_button("💾 Salva Spesa", use_container_width=True):
                v_id = int(df_veicoli[df_veicoli["nome"] == veicolo_scelto]["id"].values[0])
                nuova_spesa = {
                    "veicolo_id": v_id,
                    "data": str(data_spesa),
                    "utente": utente,
                    "tipo_spesa": "Mensile" if "Mensile" in tipo_spesa else "Annuale",
                    "categoria": categoria,
                    "importo": importo,
                    "litri": litri if litri > 0 else None,
                    "km_rilevati": km if km > 0 else None,
                    "note": note
                }
                supabase.table("spese").insert(nuova_spesa).execute()
                if km > 0:
                    supabase.table("veicoli").update({"km_attuali": km}).eq("id", v_id).execute()
                st.success(f"Spesa di {importo}€ salvata per {veicolo_scelto}!")
                st.rerun()

# ==========================================
# TAB 2: AGENTE AI (INSERIMENTO VOCALE/TESTO)
# ==========================================
with tab2:
    st.subheader("🤖 Scrivi all'Agente")
    st.write("Scrivi una frase come faresti su WhatsApp. Esempio: *'Ho fatto 45 euro di benzina alla Panda, erano 25 litri, pagato io'*")
    
    prompt_utente = st.text_area("Messaggio per l'agente:")
    if st.button("Elabora e Salva con AI"):
        if df_veicoli.empty:
            st.error("Aggiungi prima un veicolo!")
        elif prompt_utente:
            lista_v = df_veicoli[["id", "nome"]].to_dict(orient="records")
            istruzioni = f"""
            Estrai i dati della spesa dal testo dell'utente e restituisci SOLO un oggetto JSON valido (senza markdown o ```json).
            Veicoli disponibili: {lista_v}
            Campi JSON richiesti:
            - veicolo_id (int, scegli l'id più pertinente dalla lista)
            - utente (stringa: "Io", "Partner", "Figlio/a" o "Altro", default "Io")
            - tipo_spesa (stringa: "Mensile" o "Annuale")
            - categoria (stringa: scegli tra "Benzina / Carburante", "Pedaggi", "Lavaggio", "Varie", "Assicurazione", "Bollo", "Revisione", "Tagliando", "Gomme", "Riparazione Extra")
            - importo (float)
            - litri (float o null)
            - km_rilevati (int o null)
            - note (stringa o null)
            
            Testo utente: "{prompt_utente}"
            """
            try:
                model = genai.GenerativeModel("gemini-2.5-flash")
                risposta = model.generate_content(istruzioni)
                dati_estratti = json.loads(risposta.text.strip())
                dati_estratti["data"] = str(date.today())
                
                supabase.table("spese").insert(dati_estratti).execute()
                st.success("✅ Spesa interpretata e salvata nel database!")
                st.json(dati_estratti)
            except Exception as e:
                st.error(f"Non sono riuscito a capire bene la frase. Riprova scrivendo importo e veicolo. Dettaglio: {e}")

# ==========================================
# TAB 3: GESTIONE SCHEDE VEICOLI
# ==========================================
with tab3:
    st.subheader("I nostri veicoli")
    if not df_veicoli.empty:
        for _, v in df_veicoli.iterrows():
            with st.expander(f"{'🏍️' if v['tipo']=='Moto' else '🚗'} {v['nome']} - Targa: {v['targa']}", expanded=True):
                c1, c2, c3 = st.columns(3)
                c1.write(f"**Anno:** {v['anno']} | **Carburante:** {v['carburante']}")
                c1.write(f"**Telaio:** {v['telaio']}")
                c1.write(f"**Km Attuali:** {v['km_attuali']} km")
                
                c2.write(f"🛡️ **Assicurazione:** {v['scadenza_assicurazione']}")
                c2.write(f"📄 **Bollo:** {v['scadenza_bollo']}")
                c2.write(f"🔧 **Revisione:** {v['scadenza_revisione']}")
                
                c3.info(f"**Note Tecniche:**\n{v['note_tecniche']}")

    st.divider()
    st.subheader("➕ Aggiungi nuovo veicolo")
    with st.form("nuovo_veicolo", clear_on_submit=True):
        col1, col2, col3 = st.columns(3)
        nome = col1.text_input("Nome (es. Fiat Panda, Yamaha MT-07)")
        tipo = col1.selectbox("Tipo", ["Auto", "Moto"])
        targa = col1.text_input("Targa")
        
        telaio = col2.text_input("Numero Telaio (VIN)")
        anno = col2.number_input("Anno Immatricolazione", min_value=1950, max_value=2030, value=2020)
        km_attuali = col2.number_input("Chilometri attuali", min_value=0, step=1000)
        carburante = col2.selectbox("Alimentazione", ["Benzina", "Diesel", "GPL/Metano", "Ibrida", "Elettrica"])
        
        scad_ass = col3.date_input("Scadenza Assicurazione")
        scad_bollo = col3.date_input("Scadenza Bollo")
        scad_rev = col3.date_input("Scadenza Revisione")
        note_tec = st.text_area("Note tecniche (es. Misura gomme, codice olio motore, codice colore...)")
        
        if st.form_submit_button("Aggiungi Veicolo"):
            supabase.table("veicoli").insert({
                "nome": nome, "tipo": tipo, "targa": targa, "telaio": telaio,
                "anno": anno, "km_attuali": km_attuali, "carburante": carburante,
                "scadenza_assicurazione": str(scad_ass), "scadenza_bollo": str(scad_bollo),
                "scadenza_revisione": str(scad_rev), "note_tecniche": note_tec
            }).execute()
            st.success("Veicolo aggiunto!")
            st.rerun()

# ==========================================
# TAB 4: DASHBOARD E REPORT
# ==========================================
with tab4:
    st.subheader("Analisi Spese")
    df_spese = get_spese()
    if df_spese.empty:
        st.info("Nessuna spesa registrata finora.")
    else:
        filtro_v = st.multiselect("Filtra per veicolo", df_veicoli["nome"].tolist(), default=df_veicoli["nome"].tolist())
        df_filtrato = df_spese[df_spese["veicolo_nome"].isin(filtro_v)]
        
        totale = df_filtrato["importo"].sum()
        mensile = df_filtrato[df_filtrato["tipo_spesa"] == "Mensile"]["importo"].sum()
        annuale = df_filtrato[df_filtrato["tipo_spesa"] == "Annuale"]["importo"].sum()
        
        m1, m2, m3 = st.columns(3)
        m1.metric("Spesa Totale Selezionata", f"{totale:.2f} €")
        m2.metric("Costi Correnti / Mensili", f"{mensile:.2f} €")
        m3.metric("Costi Fissi / Annuali", f"{annuale:.2f} €")
        

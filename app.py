import os
import re
import sqlite3

import pandas as pd
import streamlit as st
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By

st.set_page_config(page_title="Data Collection - Books & Gaaraas", page_icon="📊", layout="wide")

DB_PATH = "data/data_collection.db"
LIEN_KOBO = "https://ee.kobotoolbox.org/x/wmNRScR0"
LIEN_GOOGLE = "https://docs.google.com/forms/d/e/1FAIpQLSd7YQ3-2jd_NKtI6Aosz6M8Xac1NP-HrZwOiL088IpxSoVF9g/viewform"
MARQUES_2_MOTS = ["Land Rover", "Alfa Romeo", "Mercedes-Benz", "Great Wall"]


# ---------------------------------------------------------------- navigateur
def get_driver():
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1400,1000")
    # sur Streamlit Cloud, chromium est installé via packages.txt
    if os.path.exists("/usr/bin/chromium"):
        options.binary_location = "/usr/bin/chromium"
        return webdriver.Chrome(service=Service("/usr/bin/chromedriver"), options=options)
    return webdriver.Chrome(options=options)


# ---------------------------------------------------------------- scraping
def scraper_books(nb_pages, progression):
    driver = get_driver()
    livres = []
    try:
        for page in range(1, nb_pages + 1):
            driver.get(f"https://books.toscrape.com/catalogue/page-{page}.html")
            liens = [a.get_attribute("href") for a in driver.find_elements(By.CSS_SELECTOR, "article.product_pod h3 a")]
            if not liens:
                break
            for lien in liens:
                driver.get(lien)
                infos = {}
                for ligne in driver.find_elements(By.CSS_SELECTOR, "table.table-striped tr"):
                    infos[ligne.find_element(By.TAG_NAME, "th").text] = ligne.find_element(By.TAG_NAME, "td").text
                desc = driver.find_elements(By.XPATH, "//div[@id='product_description']/following-sibling::p")
                livres.append({
                    "titre": driver.find_element(By.CSS_SELECTOR, "h1").text,
                    "prix": driver.find_element(By.CSS_SELECTOR, "p.price_color").text,
                    "disponibilite": driver.find_element(By.CSS_SELECTOR, "p.availability").text,
                    "nb_produits_page": len(liens),
                    "note": driver.find_element(By.CSS_SELECTOR, "p.star-rating").get_attribute("class"),
                    "nb_reviews": infos.get("Number of reviews"),
                    "description": desc[0].text if desc else "",
                    "categorie": driver.find_element(By.CSS_SELECTOR, "ul.breadcrumb li:nth-child(3) a").text,
                    "tax": infos.get("Tax"),
                })
            progression(page / nb_pages)
    finally:
        driver.quit()
    return pd.DataFrame(livres)


def nettoyer_books(df):
    df = df.drop_duplicates().copy()
    df["prix"] = df["prix"].str.replace(r"[^0-9.]", "", regex=True).astype(float)
    df["tax"] = df["tax"].str.replace(r"[^0-9.]", "", regex=True).astype(float)
    df["nb_reviews"] = df["nb_reviews"].astype(int)
    notes = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}
    df["note"] = df["note"].str.split().str[-1].map(notes)
    df["disponibilite"] = df["disponibilite"].apply(lambda x: "En stock" if "In stock" in x else "Rupture de stock")
    return df.reset_index(drop=True)


def scraper_gaaraas(nb_pages, progression):
    driver = get_driver()
    annonces = []
    try:
        for page in range(1, nb_pages + 1):
            driver.get(f"https://www.gaaraas.com/fr/users/dakar-auto?page={page}")
            cartes = driver.find_elements(By.CSS_SELECTOR, "a[href*='/vehicle_listings/']")
            if len(cartes) == 0:
                break
            for carte in cartes:
                annonces.append(carte.text)
            progression(page / nb_pages)
    finally:
        driver.quit()
    return annonces


def nettoyer_gaaraas(annonces):
    lignes = []
    for texte in annonces:
        l = texte.split("\n")
        try:
            i_prix = l.index("PRIX")
            region = l[i_prix - 1]
            titre = l[i_prix - 2].replace("‒", "-")
            prix = l[i_prix + 1]
            m_annee = re.match(r"((?:19|20)\d{2}) (.+)", titre)
            annee = None
            if m_annee:
                annee, titre = int(m_annee.group(1)), m_annee.group(2)
            km = l[l.index("KILOMÉTRAGE") + 1] if "KILOMÉTRAGE" in l else ""
            boite = next((x for x in l if x.lower() in ("automatique", "manuelle")), None)
            marque, modele = titre.split(" ", 1) if " " in titre else (titre, None)
            for m in MARQUES_2_MOTS:
                if titre.lower().startswith(m.lower()):
                    marque, modele = m, titre[len(m):].strip()
            chiffres_prix = re.sub(r"\D", "", prix)
            chiffres_km = re.sub(r"\D", "", km)
            lignes.append({
                "marque": marque, "modele": modele, "annee": annee,
                "prix": int(chiffres_prix) if chiffres_prix else None,
                "kilometrage": int(chiffres_km) if chiffres_km else None,
                "boite_vitesses": boite.capitalize() if boite else None,
                "region_vente": region,
            })
        except (IndexError, ValueError):
            pass
    df = pd.DataFrame(lignes).drop_duplicates()
    for col in ["annee", "prix", "kilometrage"]:
        df[col] = df[col].astype("Int64")
    return df.reset_index(drop=True)


# ---------------------------------------------------------------- base SQL
@st.cache_data
def lire_table(nom):
    if not os.path.exists(DB_PATH):
        return pd.DataFrame()
    with sqlite3.connect(DB_PATH) as con:
        try:
            return pd.read_sql(f"SELECT * FROM {nom}", con)
        except Exception:
            return pd.DataFrame()


def enregistrer_table(df, nom):
    os.makedirs("data", exist_ok=True)
    with sqlite3.connect(DB_PATH) as con:
        df.to_sql(nom, con, if_exists="replace", index=False)
    lire_table.clear()


# ---------------------------------------------------------------- pages
def page_accueil():
    st.title("📊 Data Collection : Books to Scrape & Gaaraas")
    st.write(
        "Application de collecte et d'analyse de données : scraping avec Selenium, "
        "nettoyage, stockage dans une base SQL et visualisation."
    )
    books, gaaraas = lire_table("books"), lire_table("gaaraas")
    c1, c2 = st.columns(2)
    c1.metric("Livres en base (Books to Scrape)", len(books))
    c2.metric("Annonces en base (Gaaraas)", len(gaaraas))
    st.info("Utilise le menu à gauche : scraper des pages, télécharger les données brutes, "
            "voir le dashboard ou remplir le formulaire d'évaluation.")


def page_scraping():
    st.title("🕷️ Scraper des données")
    source = st.selectbox("Source", ["Books to Scrape", "Gaaraas (annonces auto Dakar)"])
    if source == "Books to Scrape":
        nb_pages = st.slider("Nombre de pages (20 livres par page, environ 1 minute par page)", 1, 3, 1)
    else:
        nb_pages = st.slider("Nombre de pages (20 annonces par page)", 1, 13, 2)

    if st.button("Lancer le scraping"):
        barre = st.progress(0.0)
        try:
            with st.spinner("Scraping en cours..."):
                if source == "Books to Scrape":
                    df = nettoyer_books(scraper_books(nb_pages, barre.progress))
                    st.session_state["resultat"] = ("books_scrape", df)
                else:
                    df = nettoyer_gaaraas(scraper_gaaraas(nb_pages, barre.progress))
                    st.session_state["resultat"] = ("gaaraas_scrape", df)
        except Exception as e:
            st.error(f"Erreur pendant le scraping : {e}")

    if "resultat" in st.session_state:
        nom, df = st.session_state["resultat"]
        st.success(f"{len(df)} lignes récupérées et nettoyées")
        st.dataframe(df, width="stretch")
        c1, c2 = st.columns(2)
        c1.download_button("Télécharger en CSV", df.to_csv(index=False).encode("utf-8"), f"{nom}.csv", "text/csv")
        if c2.button("Enregistrer dans la base SQL"):
            enregistrer_table(df, nom)
            st.success(f"Table « {nom} » enregistrée dans la base")


def page_brut():
    st.title("⬇️ Données brutes (Web Scraper)")
    st.write("Données collectées avec l'extension Chrome Web Scraper, sans aucun nettoyage.")
    for titre, fichier in [("Books to Scrape", "data/books_brut.csv"), ("Gaaraas", "data/gaaraas_brut.csv")]:
        st.subheader(titre)
        if os.path.exists(fichier):
            df = pd.read_csv(fichier)
            st.caption(f"{len(df)} enregistrements")
            st.dataframe(df.head(20), width="stretch")
            st.download_button(f"Télécharger {os.path.basename(fichier)}", df.to_csv(index=False).encode("utf-8"),
                               os.path.basename(fichier), "text/csv", key=fichier)
        else:
            st.warning(f"Fichier introuvable : {fichier}")


def dashboard_books():
    df = lire_table("books")
    if df.empty:
        st.warning("Aucune donnée Books en base.")
        return
    categories = sorted(df["categorie"].dropna().unique())
    choix = st.sidebar.multiselect("Catégories (Books)", categories)
    pmin, pmax = float(df["prix"].min()), float(df["prix"].max())
    prix = st.sidebar.slider("Prix (£)", pmin, pmax, (pmin, pmax))
    f = df[(df["prix"] >= prix[0]) & (df["prix"] <= prix[1])]
    if choix:
        f = f[f["categorie"].isin(choix)]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Livres", len(f))
    c2.metric("Prix moyen (£)", f"{f['prix'].mean():.2f}" if len(f) else "-")
    c3.metric("Note moyenne", f"{f['note'].mean():.2f}" if len(f) else "-")
    c4.metric("En stock", f"{(f['disponibilite'] == 'En stock').mean() * 100:.0f} %" if len(f) else "-")

    g1, g2 = st.columns(2)
    g1.subheader("Top 10 des catégories")
    g1.bar_chart(f["categorie"].value_counts().head(10))
    g2.subheader("Répartition des notes")
    g2.bar_chart(f["note"].value_counts().sort_index())
    g3, g4 = st.columns(2)
    g3.subheader("Distribution des prix")
    g3.bar_chart(pd.cut(f["prix"], bins=10).value_counts().sort_index().rename(lambda x: f"{x.left:.0f}-{x.right:.0f}"))
    g4.subheader("Prix moyen par catégorie (top 10)")
    g4.bar_chart(f.groupby("categorie")["prix"].mean().sort_values(ascending=False).head(10))
    with st.expander("Voir les données"):
        st.dataframe(f, width="stretch")


def dashboard_gaaraas():
    df = lire_table("gaaraas")
    if df.empty:
        st.warning("Aucune donnée Gaaraas en base.")
        return
    marques = sorted(df["marque"].dropna().unique())
    choix = st.sidebar.multiselect("Marques (Gaaraas)", marques)
    annees = df["annee"].dropna()
    amin, amax = int(annees.min()), int(annees.max())
    plage = st.sidebar.slider("Année", amin, amax, (amin, amax))
    f = df[df["annee"].isna() | ((df["annee"] >= plage[0]) & (df["annee"] <= plage[1]))]
    if choix:
        f = f[f["marque"].isin(choix)]

    c1, c2, c3 = st.columns(3)
    c1.metric("Annonces", len(f))
    c2.metric("Prix médian (FCFA)", f"{f['prix'].median():,.0f}".replace(",", " ") if f["prix"].notna().any() else "-")
    c3.metric("Kilométrage médian", f"{f['kilometrage'].median():,.0f}".replace(",", " ") if f["kilometrage"].notna().any() else "-")

    g1, g2 = st.columns(2)
    g1.subheader("Top 10 des marques")
    g1.bar_chart(f["marque"].value_counts().head(10))
    g2.subheader("Annonces par année")
    g2.bar_chart(f["annee"].dropna().astype(int).value_counts().sort_index())
    g3, g4 = st.columns(2)
    g3.subheader("Boîte de vitesses")
    g3.bar_chart(f["boite_vitesses"].value_counts())
    g4.subheader("Prix médian par marque (top 10 des marques)")
    top = f["marque"].value_counts().head(10).index
    g4.bar_chart(f[f["marque"].isin(top)].groupby("marque")["prix"].median())
    with st.expander("Voir les données"):
        st.dataframe(f, width="stretch")


def page_dashboard():
    st.title("📈 Dashboard des données nettoyées")
    onglet1, onglet2 = st.tabs(["Books to Scrape", "Gaaraas"])
    with onglet1:
        dashboard_books()
    with onglet2:
        dashboard_gaaraas()


def page_formulaires():
    st.title("📝 Évaluation de l'application")
    st.write("Donne ton avis sur l'application avec l'un des deux formulaires :")
    c1, c2 = st.columns(2)
    c1.link_button("Formulaire Kobo", LIEN_KOBO, width="stretch")
    c2.link_button("Formulaire Google Forms", LIEN_GOOGLE, width="stretch")


# ---------------------------------------------------------------- navigation
pages = {
    "Accueil": page_accueil,
    "Scraper des données": page_scraping,
    "Données brutes (Web Scraper)": page_brut,
    "Dashboard": page_dashboard,
    "Évaluation de l'application": page_formulaires,
}
choix_page = st.sidebar.radio("Navigation", list(pages))
pages[choix_page]()

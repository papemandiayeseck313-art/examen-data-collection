# Projet d'examen - Data Collection

Application Streamlit : scraping Selenium (Books to Scrape, Gaaraas), données brutes Web Scraper,
dashboard des données nettoyées, base SQLite et formulaires d'évaluation (Kobo, Google Forms).

## Lancer en local
```
pip install -r requirements.txt
streamlit run app.py
```

## Fichiers
- `app.py` : application
- `data/data_collection.db` : base SQLite (tables `books` et `gaaraas`)
- `data/books_brut.csv`, `data/gaaraas_brut.csv` : données brutes Web Scraper

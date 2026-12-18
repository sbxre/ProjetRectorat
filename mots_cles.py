import re
import subprocess
import sys
import unicodedata
from pathlib import Path


# Paramètres (à modifier selon vos besoins)

DOSSIER = Path("C:/Users/pc/Desktop/Projet")      # dossier du projet
FICHIER_ENTREE = DOSSIER / "Tableau_FIE.xlsx"
FEUILLE = 0
COLONNES = ["Descriptif objectif", "Module", "Thême", "mots_cles_Manuels"]
NB_MOTS_CLES = 30
FICHIER_SORTIE = DOSSIER / "mon_fichier_mots_cles.xlsx"

LEMMATISER = True                   # True = "compétences" -> "compétence"
CATEGORIES = {"NOUN", "PROPN"}      # noms communs + noms propres (retirer "PROPN" si besoin)

# Mots vides supplémentaires (spaCy a déjà sa propre liste)
MOTS_VIDES = {"etc", "cours", "module"}  # à compléter selon vos données

MODELE_SPACY = "fr_core_news_sm"

# Expressions polylexicales (mots composés)
DETECTER_MOTIFS = True              # repère "gestion de projet", "analyse statistique"...


 
# Installation automatique des dépendances
 
def installer(*paquets):
    print(f"Installation de : {', '.join(paquets)} ...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", *paquets])


try:
    import pandas as pd
    import openpyxl  # noqa: F401  (nécessaire pour lire/écrire les .xlsx)
    import spacy
    from sklearn.feature_extraction.text import TfidfVectorizer
except ImportError:
    installer("spacy", "pandas", "openpyxl", "scikit-learn")
    import pandas as pd
    import spacy
    from sklearn.feature_extraction.text import TfidfVectorizer


def charger_modele():
    try:
        return spacy.load(MODELE_SPACY, disable=["parser", "ner"])
    except OSError:
        print(f"Téléchargement du modèle {MODELE_SPACY} ...")
        subprocess.check_call([sys.executable, "-m", "spacy", "download", MODELE_SPACY])
        return spacy.load(MODELE_SPACY, disable=["parser", "ner"])


 
# Traitement
 
MOT_VALIDE = re.compile(r"^[a-zàâäçéèêëîïôöùûüÿœæ-]{3,}$")


def normaliser(texte):
    """Minuscules, sans accents ni espaces superflus (pour comparer les noms de colonnes)."""
    texte = unicodedata.normalize("NFD", str(texte).strip().lower())
    return "".join(c for c in texte if unicodedata.category(c) != "Mn")


def trouver_colonne(df, nom):
    """Retrouve une colonne même si accents / majuscules / espaces diffèrent."""
    if nom in df.columns:
        return nom
    for col in df.columns:
        if normaliser(col) == normaliser(nom):
            return col
    return None


PREPOSITIONS = ["de", "d'", "d’", "du", "des", "à", "au", "aux", "en"]


def preparer_matcher(nlp):
    """Prépare la détection des expressions par motifs grammaticaux."""
    from spacy.matcher import Matcher

    if not DETECTER_MOTIFS:
        return None
    matcher = Matcher(nlp.vocab)
    matcher.add("MOTIF", [
        # NOM + ADJ (+ ADJ) : analyse statistique, langue étrangère appliquée
        [{"POS": "NOUN"}, {"POS": "ADJ"}, {"POS": "ADJ", "OP": "?"}],
        # NOM + de/à/en + NOM : gestion de projet, prise de parole
        [{"POS": "NOUN"}, {"LOWER": {"IN": PREPOSITIONS}}, {"POS": "NOUN"}],
        # NOM + de + NOM + ADJ : traitement du langage naturel
        [{"POS": "NOUN"}, {"LOWER": {"IN": PREPOSITIONS}}, {"POS": "NOUN"}, {"POS": "ADJ"}],
    ])
    return matcher


def forme_expression(span):
    """Forme de base d'une expression : seul le 1er nom (et ses adjectifs) passe au singulier.
    On ne lemmatise pas tout, sinon l'accord est perdu
    ("langue étrangère" deviendrait "langue étranger")."""
    mots = [t.text.lower() for t in span]
    if not LEMMATISER:
        return mots
    mots[0] = span[0].lemma_.lower()
    if span[0].morph.get("Number") == ["Plur"]:
        for k in range(1, len(span)):
            t = span[k]
            if t.pos_ != "ADJ":
                break                       # on s'arrête au complément ("de projets")
            if mots[k].endswith("s"):
                mots[k] = mots[k][:-1]      # statistiques -> statistique
    return mots


def garder_noms(nlp, textes, matcher=None):
    """Analyse les textes avec spaCy : garde les expressions polylexicales et les noms."""
    resultats = []
    for doc in nlp.pipe(textes, batch_size=50):
        spans = []
        if matcher is not None:
            spans = [doc[d:f] for _, d, f in matcher(doc)]
        spans = spacy.util.filter_spans(spans)   # garde les plus longues, sans chevauchement

        termes, dans_expression = [], set()
        for span in spans:
            expr = "_".join(forme_expression(span))
            expr = expr.replace("’", "'").replace("'_", "'")
            if span[0].lemma_.lower() in MOTS_VIDES:
                continue
            termes.append(expr)
            dans_expression.update(range(span.start, span.end))

        noms = []
        for token in doc:
            if token.i in dans_expression:      # déjà compté dans une expression
                continue
            if token.pos_ not in CATEGORIES or token.is_stop:
                continue
            mot = (token.lemma_ if LEMMATISER else token.text).lower()
            if MOT_VALIDE.match(mot) and mot not in MOTS_VIDES:
                noms.append(mot)
        resultats.append(" ".join(termes + noms))
    return resultats


def extraire_mots_cles(nlp, df, colonne, matcher=None):
    # On garde la casse d'origine : spaCy reconnaît mieux les noms propres
    textes = df[colonne].fillna("").astype(str).tolist()
    textes_noms = garder_noms(nlp, textes, matcher)

    vectoriseur = TfidfVectorizer(
        token_pattern=r"\S{3,}",   # les expressions sont reliées par "_"
        lowercase=False,
    )
    try:
        matrice = vectoriseur.fit_transform(textes_noms)
    except ValueError:  # colonne sans aucun nom trouvé
        return [[] for _ in textes]

    vocabulaire = vectoriseur.get_feature_names_out()
    resultats = []
    for i in range(matrice.shape[0]):
        ligne = matrice[i].toarray().ravel()
        meilleurs = ligne.argsort()[::-1][:NB_MOTS_CLES]
        resultats.append([vocabulaire[j].replace("_", " ") for j in meilleurs if ligne[j] > 0])
    return resultats


def main():
    if not FICHIER_ENTREE.exists():
        sys.exit(f"Fichier introuvable : {FICHIER_ENTREE}\n"
                 f"Placez le fichier Excel dans le même dossier que ce script.")

    df = pd.read_excel(FICHIER_ENTREE, sheet_name=FEUILLE)

    colonnes_trouvees = []
    for nom in COLONNES:
        col = trouver_colonne(df, nom)
        if col is None:
            print(f"Attention : colonne « {nom} » introuvable, ignorée.")
        else:
            colonnes_trouvees.append(col)
    if not colonnes_trouvees:
        sys.exit("Aucune colonne trouvée. Colonnes disponibles :\n- "
                 + "\n- ".join(map(str, df.columns)))

    nlp = charger_modele()
    matcher = preparer_matcher(nlp)

    listes_par_colonne = []
    for colonne in colonnes_trouvees:
        listes_par_colonne.append(extraire_mots_cles(nlp, df, colonne, matcher))
        print(f"Colonne traitée : {colonne}")

    total = []
    for i in range(len(df)):
        tous = []
        for listes in listes_par_colonne:
            for mot in listes[i]:
                if mot not in tous:
                    tous.append(mot)
        total.append(", ".join(tous))

    df["mots_cles_Automatiques"] = total

    try:
        df.to_excel(FICHIER_SORTIE, index=False)
    except PermissionError:
        sys.exit(f"Impossible d'écrire {FICHIER_SORTIE.name} : "
                 f"fermez-le dans Excel puis relancez le script.")
    print(f"Terminé ! Résultat enregistré dans : {FICHIER_SORTIE}")


if __name__ == "__main__":
    main()

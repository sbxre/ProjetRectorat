#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import csv
import math
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path


# PARAMÈTRES À ADAPTER

CATALOGUES_PAR_DEFAUT = ["annotation_catalogue_-_FIE.tsv", "mon_fichier_mots_cles.xlsx"]
THEMES_PAR_DEFAUT = "themes_Colibris.xlsx"

# Pour chaque information, les noms de colonnes possibles (le premier trouvé est utilisé).
# Cela permet de lire aussi bien le TSV du notebook que le fichier Excel du script.
COLONNES = {
    "mc":     ["mots clés", "mots cles", "mots_cles_Manuels"],
    "total":  ["mots_cles - total", "mots cles - total", "mots_cles_Automatiques"],
    "module": ["Module (annotation faite)", "Module"],
    "theme":  ["Thême (annotation faite)", "Thême", "Thème"],
    "action": ["Intitulé Action"],
    "code":   ["Code", "", "Unnamed: 0"],   # dans le TSV, le code est dans une colonne sans nom
}
COLS_NIVEAU = [  # colonnes où l'on cherche le niveau (les absentes sont ignorées)
    "Cible", "Module (annotation faite)", "Module", "mots clés", "mots_cles - total",
    "Descriptif objectif (annotation faite)", "Contenu", "Intitulé Action",
]
COL_THEME_COLIBRIS = "Thême Libellé long"
COL_INGENIEUR = "RO_Nom"

NB_RESULTATS = 5
POIDS_MC = 3.0            # un mot trouvé dans « mots clés » compte 3x plus...
POIDS_TOTAL = 1.0         # ... qu'un mot trouvé dans « mots_cles - total »
BONUS_EXPRESSION = 1.5    # expression de plusieurs mots retrouvée en entier
BONUS_BON_NIVEAU = 1.2    # formation qui mentionne le niveau demandé (vs non précisé)
INCLURE_SANS_NIVEAU = True  # garder les formations sans niveau quand un niveau est demandé, si volonté d'exclure noter False

SEUIL_FLOU = 0.85         # tolérance aux fautes de frappe (1 = identique)
POIDS_FLOU = 0.8          # un mot reconnu « à peu près » compte un peu moins qu'un mot exact
LONGUEUR_MIN_FLOU = 5     # pas de correspondance approximative pour les mots plus courts

# Abréviations / synonymes : appliqués à la demande ET au catalogue.
# Ajoutez-en au besoin (clé et valeur en minuscules, sans accents).
SYNONYMES = {
    "math": "mathematiques",
    "maths": "mathematiques",
    "EVARS": "education a la vie affective et relationnelle, et a la sexualite",
}

# Titres de rubrique du formulaire de demande (ignorés quand on analyse un texte long).
# Écrits en minuscules, sans accents ni ponctuation. Ajoutez-en si besoin.
TITRES_FORMULAIRE = {
    "situation de depart", "attentes et objectifs", "les effets attendus sont",
}

STOPWORDS = set("""
a ai au aux avec avoir alors aussi autre autres afin ainsi aupres car ce ceci cela celle
celles celui ces cet cette ceux chaque chez ci comme comment dans de des deja depuis dont du
elle elles en encore entre est et etc etait etre eu eux faire fait faut hors ici il ils je
la le les leur leurs lui ma mais me meme mes moi mon ne ni non nos notre nous on ont ou par
parce pas peu peut plus moins pour quand que quel quelle quelles quels qui quoi sa sans se
ses si son sont sous sur ta te tes toi ton tous tout toute toutes tres tu un une vers vos
votre vous y ca c d j l m n s t qu
formation formations module modules stage cherche cherchons cherchez chercher recherche
besoin voudrais voudrait voulons veux veut vouloir aimerais aimerait souhaite souhaiterais
souhaiter trouver propos concernant concerne concerner sujet theme type quelque quelques
chose porter porte traite traiter autour propose proposer decrire different differents
differentes agent agents
""".split())


 
# Normalisation du texte
 
def nettoyer(texte) -> str:
    """Minuscules, sans accents, sans balises <...>, ponctuation -> espaces."""
    texte = re.sub(r"<[^>]+>", " ", str(texte or ""))
    texte = unicodedata.normalize("NFD", texte.lower())
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", texte).split())


def sans_balises(texte) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", str(texte or "")).split())


# Niveau : lycée / collège
# « seconde », « première », « 3e »... ne comptent que précédés d'un contexte
# (« en seconde », « classe de 3e ») pour éviter les faux positifs.
_INTRO = r"(?:en|classe de|classes de|classe|eleves de|niveau)\s+"
MOTIFS_NIVEAU = {
    "lycée": re.compile(
        r"\blycee\w*|\blyceen\w*|\blgt\b|\blpo?\b|\bterminales?\b|\b2nde\b|\b2de\b|"
        r"\bbaccalaureat\b|\bbac\b|\bvoie (?:professionnelle|generale|technologique)\b|"
        r"\b" + _INTRO + r"(?:seconde|premiere|1ere|1re)\b"
    ),
    "collège": re.compile(
        r"\bcollege\w*|\bcollegien\w*|\bcycle 4\b|\bbrevet\b|\bdnb\b|\b[3-6]eme\b|"
        r"\b" + _INTRO + r"(?:sixieme|cinquieme|quatrieme|troisieme|[3-6]e)\b"
    ),
}
MOTIF_LES_DEUX = re.compile(r"\bsecond(?:e)? degre\b")   # second degré = collège + lycée


def detecter_niveaux(texte):
    """Renvoie (niveaux trouvés, texte nettoyé sans les mots de niveau)."""
    t = nettoyer(texte)
    niveaux = set()
    if MOTIF_LES_DEUX.search(t):
        niveaux |= {"collège", "lycée"}
        t = MOTIF_LES_DEUX.sub(" ", t)
    for nom, motif in MOTIFS_NIVEAU.items():
        if motif.search(t):
            niveaux.add(nom)
            t = motif.sub(" ", t)
    return niveaux, " ".join(t.split())


# Racinisation 
try:
    from nltk.stem.snowball import FrenchStemmer   # meilleur résultat si nltk est installé
    _stemmer = FrenchStemmer()
    RACINISEUR = "NLTK (Snowball)"

    def racine(mot: str) -> str:
        return _stemmer.stem(mot)
except Exception:  # nltk absent (Basthon, poste sans installation...)
    RACINISEUR = "intégré (simplifié)"
    _SUFFIXES = sorted("""
    issements issement ations ation atrices atrice ateurs ateur ements ement ments ment
    ances ance ences ence ites ite ives ive ifs if euses euse eux ables able ibles ible
    istes iste ismes isme iques ique ions ion eurs eur ages age ees ee es er ez e
    """.split(), key=len, reverse=True)

    def racine(mot: str) -> str:
        if len(mot) > 4 and mot[-1] in "sx":
            mot = mot[:-1]
        for suf in _SUFFIXES:
            if mot.endswith(suf) and len(mot) - len(suf) >= 4:
                return mot[: -len(suf)]
        return mot


def tokens(texte) -> list:
    mots = []
    for m in nettoyer(texte).split():
        mots.extend(SYNONYMES.get(m, m).split())
    return [
        racine(m) for m in mots
        if m not in STOPWORDS and (len(m) > 2 or m.isdigit() or m in {"ia", "ec"})
    ]


def expressions(cellule) -> list:
    """Découpe une cellule de mots-clés en expressions (séparées par , ; / | ou retour ligne)."""
    res = []
    for brut in re.split(r"[,;/|\n]", sans_balises_garder_lignes(cellule)):
        brut = brut.strip()
        toks = tokens(brut)
        if toks:
            res.append((brut, toks))
    return res


def sans_balises_garder_lignes(texte) -> str:
    return re.sub(r"<[^>]+>", " ", str(texte or ""))


 
# Lecture des fichiers (.tsv / .csv / .xlsx)
 
def lire_tableau(chemin: Path):
    """Renvoie (noms de colonnes, liste de lignes sous forme de dict de textes)."""
    if chemin.suffix.lower() in (".xlsx", ".xls", ".xlsm"):
        try:
            import pandas as pd
        except ImportError:
            raise SystemExit("Pour lire un fichier Excel, installez pandas et openpyxl "
                             "(pip install pandas openpyxl), ou exportez le fichier en .tsv.")
        df = pd.read_excel(chemin, dtype=str).fillna("")
        df.columns = ["" if str(c).startswith("Unnamed") else str(c).strip() for c in df.columns]
        return list(df.columns), df.to_dict("records")

    with open(chemin, encoding="utf-8-sig", newline="") as f:
        echantillon = f.read(5000)
        f.seek(0)
        if chemin.suffix.lower() == ".tsv":
            sep = "\t"
        else:
            try:
                sep = csv.Sniffer().sniff(echantillon, delimiters="\t;,").delimiter
            except csv.Error:
                sep = "\t"
        lecteur = csv.DictReader(f, delimiter=sep)
        lecteur.fieldnames = [(c or "").strip() for c in (lecteur.fieldnames or [])]
        return list(lecteur.fieldnames), [dict(l) for l in lecteur]


def trouver_colonne(champs, cle, obligatoire=False):
    for nom in COLONNES[cle]:
        if nom in champs:
            return nom
    if obligatoire:
        raise SystemExit(f"Colonne introuvable pour « {cle} » (essayé : {COLONNES[cle]}).\n"
                         f"Colonnes présentes : {champs}\n"
                         f"Ajoutez le bon nom dans COLONNES en haut du script.")
    return None


def charger_ingenieurs(chemin):
    """Dictionnaire thème nettoyé -> nom(s) de l'ingénieur."""
    if not chemin:
        return {}
    champs, lignes = lire_tableau(chemin)
    for col in (COL_THEME_COLIBRIS, COL_INGENIEUR):
        if col not in champs:
            raise SystemExit(f"Colonne '{col}' introuvable dans {chemin.name}.\n"
                             f"Colonnes présentes : {champs}")
    par_theme = {}
    for l in lignes:
        theme, nom = nettoyer(l.get(COL_THEME_COLIBRIS)), str(l.get(COL_INGENIEUR) or "").strip()
        if theme and nom:
            par_theme.setdefault(theme, [])
            if nom not in par_theme[theme]:
                par_theme[theme].append(nom)
    return {t: ", ".join(noms) for t, noms in par_theme.items()}


def charger_catalogue(chemin: Path, ingenieurs: dict) -> list:
    champs, lignes = lire_tableau(chemin)
    col = {cle: trouver_colonne(champs, cle, obligatoire=cle in ("mc", "total"))
           for cle in COLONNES}
    cols_niv = [c for c in COLS_NIVEAU if c in champs]
    if not cols_niv:
        print("Attention : aucune colonne de niveau trouvée, le filtre lycée/collège sera inactif.")

    formations = []
    for l in lignes:
        if not any(str(v or "").strip() for v in l.values()):
            continue  # ligne vide
        expr_mc, expr_total = expressions(l.get(col["mc"])), expressions(l.get(col["total"]))
        theme = sans_balises(l.get(col["theme"])) if col["theme"] else ""
        if ingenieurs:
            ingenieur = ingenieurs.get(nettoyer(theme), "aucun ingénieur trouvé pour ce thème")
        else:
            ingenieur = None
        formations.append({
            "id": str(l.get(col["code"]) or "").strip() if col["code"] is not None else "",
            "module": sans_balises(l.get(col["module"])) if col["module"] else "",
            "theme": theme,
            "action": sans_balises(l.get(col["action"])) if col["action"] else "",
            "ingenieur": ingenieur,
            "mc": expr_mc,
            "total": expr_total,
            "tok_mc": {t for _, ts in expr_mc for t in ts},
            "tok_total": {t for _, ts in expr_total for t in ts},
            "niveaux": detecter_niveaux(" . ".join(str(l.get(c) or "") for c in cols_niv))[0],
        })
    return formations


 
# Index : IDF + vocabulaire (pour la tolérance aux fautes)
 
def construire_index(formations: list) -> dict:
    n = len(formations)
    df = {}
    for fo in formations:
        for t in fo["tok_mc"] | fo["tok_total"]:
            df[t] = df.get(t, 0) + 1
    idf = {t: math.log((n + 1) / (c + 1)) + 1 for t, c in df.items()}
    return {"idf": idf, "vocab": set(idf)}


def similitude(a: str, b: str) -> float:
    """1 = identique ; POIDS_FLOU = très proche (faute de frappe, variante) ; 0 = différent."""
    if a == b:
        return 1.0
    court, long_ = sorted((a, b), key=len)
    if len(court) < LONGUEUR_MIN_FLOU:
        return 0.0
    if long_.startswith(court) and len(long_) - len(court) <= 3:   # « numer » / « numeriq »
        return POIDS_FLOU
    sm = SequenceMatcher(None, a, b)
    if sm.quick_ratio() >= SEUIL_FLOU and sm.ratio() >= SEUIL_FLOU:
        return POIDS_FLOU
    return 0.0


def correspondances(q_tokens: set, vocab: set) -> tuple:
    """Pour chaque mot de la demande : {mot du catalogue: poids}.
    Si le mot existe tel quel dans le catalogue, on ne cherche pas d'approximation
    (cela évite qu'un mot correct soit « corrigé » en un autre)."""
    corr, inconnus = {}, []
    for q in q_tokens:
        if q in vocab:
            corr[q] = {q: 1.0}
            continue
        proches = {}
        for v in vocab:
            if abs(len(v) - len(q)) <= 4:
                s = similitude(q, v)
                if s:
                    proches[v] = s
        if proches:
            corr[q] = proches
        else:
            inconnus.append(q)
    return corr, inconnus


 
# Score
 
def score_colonne(corr: dict, tok_col: set, exprs: list, idf: dict, poids: float):
    if not tok_col:
        return 0.0, []

    # Pour chaque mot de la demande, on garde la meilleure correspondance dans la colonne
    base, poids_trouves = 0.0, {}
    for cands in corr.values():
        meilleur = 0.0
        for c, w in cands.items():
            if c in tok_col:
                meilleur = max(meilleur, w * idf.get(c, 1.0))
                poids_trouves[c] = max(poids_trouves.get(c, 0), w)
        base += meilleur

    # Bonus : expression multi-mots entièrement retrouvée (ex. « climat scolaire »)
    bonus, trouves = 0.0, []
    for brut, toks in exprs:
        if all(t in poids_trouves for t in toks):
            if len(toks) >= 2:
                bonus += BONUS_EXPRESSION * sum(poids_trouves[t] * idf.get(t, 1.0) for t in toks)
            approx = any(poids_trouves[t] < 1 for t in toks)
            trouves.append(brut + (" (≈)" if approx else ""))
        elif len(toks) >= 2 and sum(t in poids_trouves for t in toks) * 2 >= len(toks):
            trouves.append(brut + " (partiel)")   # affiché, sans bonus

    return poids * (base + bonus) / math.sqrt(len(tok_col)), trouves


def rechercher(description: str, formations: list, index: dict, top_n: int = NB_RESULTATS):
    niveaux, texte_sans_niveau = detecter_niveaux(description)

    # Les mots de niveau servent au filtre, pas au score
    q_tokens = set(tokens(texte_sans_niveau)) or set(tokens(description))
    infos = {"niveaux": niveaux, "inconnus": [], "nb_eligibles": 0}
    if not q_tokens:
        return [], infos

    corr, infos["inconnus"] = correspondances(q_tokens, index["vocab"])
    if not corr:
        return [], infos

    if niveaux:
        eligibles = [fo for fo in formations
                     if fo["niveaux"] & niveaux or (INCLURE_SANS_NIVEAU and not fo["niveaux"])]
    else:
        eligibles = formations
    infos["nb_eligibles"] = len(eligibles)

    resultats = []
    for fo in eligibles:
        s_mc, tr_mc = score_colonne(corr, fo["tok_mc"], fo["mc"], index["idf"], POIDS_MC)
        s_tot, tr_tot = score_colonne(corr, fo["tok_total"], fo["total"], index["idf"], POIDS_TOTAL)
        score = s_mc + s_tot
        if score <= 0:
            continue
        bon_niveau = bool(niveaux and fo["niveaux"] & niveaux)
        if bon_niveau:
            score *= BONUS_BON_NIVEAU
        resultats.append({
            "formation": fo,
            "score": score,
            "trouves_mc": tr_mc,
            "trouves_total": [t for t in tr_tot if t not in tr_mc],
        })

    resultats.sort(key=lambda r: r["score"], reverse=True)
    return resultats[:top_n], infos


 
# Affichage et interface
 
def preparer_demande(texte: str) -> str:
    """Pour un texte long (formulaire de demande) : on enlève les questions du
    formulaire (lignes qui finissent par « ? ») et les titres de rubrique,
    pour ne garder que les réponses écrites par la personne."""
    garder = []
    for ligne in str(texte).splitlines():
        l = ligne.strip().lstrip("-•*").strip()
        if not l or l.endswith("?"):
            continue
        if nettoyer(l) in TITRES_FORMULAIRE:
            continue
        garder.append(l)
    return "\n".join(garder)


def lire_texte_multiligne() -> str:
    """Collage d'un texte de plusieurs lignes, terminé par une ligne « FIN »."""
    print("Collez le texte, puis tapez FIN seul sur une ligne et appuyez sur Entrée :")
    lignes = []
    while True:
        try:
            l = input()
        except EOFError:
            break
        if l.strip().upper() == "FIN":
            break
        lignes.append(l)
    return "\n".join(lignes)


def analyser(texte: str, formations: list, index: dict, top_n: int = NB_RESULTATS) -> None:
    """Analyse un texte court ou long et affiche les formations les plus proches.
    Utilisable directement dans un notebook (voir la fin du fichier)."""
    afficher(*rechercher(preparer_demande(texte), formations, index, top_n))


def texte_niveau(niveaux) -> str:
    return " et ".join(sorted(niveaux, key=["collège", "lycée"].index)) or "non précisé"


def afficher(resultats: list, infos: dict) -> None:
    if infos["niveaux"]:
        print(f"\nNiveau reconnu : {texte_niveau(infos['niveaux'])} "
              f"({infos['nb_eligibles']} formations concernées ou sans niveau précisé)")
    if infos["inconnus"]:
        inconnus = sorted(infos["inconnus"])
        suite = f" … (+{len(inconnus) - 15})" if len(inconnus) > 15 else ""
        print(f"Mots absents du catalogue (ignorés) : {', '.join(inconnus[:15])}{suite}")
    if not resultats:
        print("\nAucune formation ne correspond. Essayez avec d'autres mots ou un synonyme.\n")
        return

    meilleur = resultats[0]["score"]
    print(f"\n{'=' * 70}\nTop {len(resultats)} des formations les plus probables\n{'=' * 70}")
    for i, r in enumerate(resultats, 1):
        fo = r["formation"]
        print(f"\n#{i}  [{fo['id']}]  {fo['module']}")
        print(f"    Thème      : {fo['theme']}")
        print(f"    Niveau     : {texte_niveau(fo['niveaux'])}")
        if fo["ingenieur"] is not None:
            print(f"    Ingénieur  : {fo['ingenieur']}")
        if fo["action"]:
            act = fo["action"]
            print(f"    Action     : {act[:150]}{'…' if len(act) > 150 else ''}")
        print(f"    Score      : {r['score']:.2f}  ({100 * r['score'] / meilleur:.0f} % du meilleur)")
        if r["trouves_mc"]:
            print(f"    Mots clés retrouvés         : {', '.join(r['trouves_mc'])}")
        if r["trouves_total"]:
            print(f"    Mots clés (total) retrouvés : {', '.join(r['trouves_total'][:8])}")
    print("\n(≈ = mot reconnu malgré une faute de frappe ou une variante)\n")


def premier_existant(noms):
    dossiers = []
    try:
        dossiers.append(Path(__file__).parent)
    except NameError:   # Basthon, Jupyter : __file__ n'existe pas
        pass
    dossiers.append(Path("."))
    for nom in noms:
        for d in dossiers:
            if (d / nom).exists():
                return d / nom
    return None


def main() -> None:
    args = sys.argv[1:]
    # Dans Jupyter, sys.argv contient des options du noyau : on les ignore
    if args and args[0] == "-f":
        args = []
    # Un fichier .txt = le texte de la demande à analyser
    textes = [Path(a) for a in args if a.lower().endswith(".txt")]
    args = [a for a in args if not a.lower().endswith(".txt")]
    extensions = (".tsv", ".csv", ".xlsx", ".xls", ".xlsm")
    fichiers = [Path(a) for a in args if a.lower().endswith(extensions)]
    requete = " ".join(a for a in args if not a.lower().endswith(extensions))
    for t in textes:
        requete += "\n" + t.read_text(encoding="utf-8")

    catalogue = fichiers[0] if fichiers else premier_existant(CATALOGUES_PAR_DEFAUT)
    while catalogue is None or not catalogue.exists():
        saisie = input("Catalogue introuvable. Nom du fichier (Entrée vide pour quitter) :\n> ").strip()
        if not saisie:
            raise SystemExit("Aucun fichier fourni.")
        catalogue = Path(saisie)

    themes = fichiers[1] if len(fichiers) > 1 else premier_existant([THEMES_PAR_DEFAUT])
    ingenieurs = charger_ingenieurs(themes) if themes and themes.exists() else {}

    formations = charger_catalogue(catalogue, ingenieurs)
    index = construire_index(formations)
    print(f"Catalogue chargé : {len(formations)} formations ({catalogue.name}).")
    print(f"Racinisation : {RACINISEUR}.")
    if ingenieurs:
        print(f"Ingénieurs : {len(ingenieurs)} thèmes chargés ({themes.name}).")
    else:
        print(f"Ingénieurs : fichier '{THEMES_PAR_DEFAUT}' absent, colonne non affichée.")

    if requete.strip():
        analyser(requete, formations, index)
        return

    while True:
        try:
            description = input(
                "\nDécrivez la formation recherchée (Entrée vide pour quitter).\n"
                "Pour un texte long : tapez le nom d'un fichier .txt, ou TEXTE pour le coller.\n> "
            ).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not description:
            break
        if description.upper() == "TEXTE":
            description = lire_texte_multiligne()
        elif description.lower().endswith(".txt") and Path(description).exists():
            description = Path(description).read_text(encoding="utf-8")
        analyser(description, formations, index)



# Dans un notebook (Jupyter, Basthon), sans passer par main() :
#
#   formations = charger_catalogue(Path("annotation_catalogue_-_FIE.tsv"), {})
#   index = construire_index(formations)
#   demande = """
#   ... collez ici tout le texte, sur autant de lignes que vous voulez ...
#   """
#   analyser(demande, formations, index)

if __name__ == "__main__":
    main()

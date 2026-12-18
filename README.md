# ProjetRectorat
Notre objectif est de simplifier la recherche de formation FIE/FIL.

Le projet se décompose en deux étapes: I) L'ajout de mots clés au catalogue de formation, II) La recherche.

## Mots clés manuels
Le catalogue actuel, comme rendu à la commanditaire comporte déjà les mots clés manuels. Mais pour l'ajout de nouvelles formations ou leur modification il est important, mais pas nécessaire, d'ajouter des mots clés manuels pour décrire rapidement la formation. Dans le cas où les mots clés manuels ne sont pas présents la recherche sera moins précise.

## Mots clés automatiques
Le catalogue actuel, comme rendu à la commanditaire comporte déjà les mots clés automatiques.
Mais pour l'ajout de nouvelles formations ou leur modification il est nécessaire de générer automatiquement des nouveaux mots clés. Pour utiliser **mot_cle.py** il faut premièrement s'assurer que les paramètres en haut du script correspondent, c'est-à-dire modifier le chemin vers le dossier de traitement, peut-être le nom du fichier, le nom des colonnes. Si des erreurs sont rencontrés le script renvoie le problème il est donc facile de l'adresser.

## La recherche
Le script **recherche_formation.py** simule une recherche comme nous n'avons pas accès au site du rectorat.
Pour rechercher une formation il suffit donc de lancer le script, puis de décrire la formation recherchée. Le script va renvoyer les 5 formations les plus probables.

### Gestion des abréviations
Il est possible d'ajouter des abréviations et leur définition pour plus de précision à la recherche.
Pour cela aller ligne 76 et ajouter sous le format `"abréviation":"correspondance",`.

### Recherche longue
Il est possible de faire une recherche longue en liant un fichier, pour cela il faut écrire le nom du fichier lors de la recherche, il est nécessaire que le fichier soit dans le même dossier que le script. 


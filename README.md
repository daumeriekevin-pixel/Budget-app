# Budget pour Home Assistant

Suivi des dépenses du ménage à partir des exports CSV de BNP Paribas Fortis et Revolut.
Une application (serveur) pour Home Assistant OS et une carte de tableau de bord.

Les données et les réglages personnels restent dans ton dossier réseau, jamais dans ce dépôt.

## Installation

1. **Dossier sur le NAS** : Paramètres > Système > Stockage > Ajouter un stockage réseau,
   nom `budget`, utilisation **Partage**.
2. **Application** : Paramètres > Applications > Installer une application > menu ⋮ > Dépôts,
   ajouter l'adresse de ce dépôt, installer **Budget**, démarrer, afficher dans la barre latérale.
3. **Carte** : HACS > ⋮ > Dépôts personnalisés, adresse de ce dépôt, type **Tableau de bord**,
   télécharger, puis ajouter la carte **Budget** au tableau de bord.
4. Ouvrir **Budget > Réglages** (ton nom, tes comptes, tes catégories), puis **Ajouter** les CSV.

## Options de l'application

| Option | Défaut | Rôle |
|---|---|---|
| `dossier` | `budget` | nom du stockage réseau (dans `/share`) |
| `exiger_nas` | `true` | refuse d'écrire si le dossier réseau n'est pas monté |

## Options de la carte

```yaml
type: custom:budget-card
annee: 2027      # facultatif, année en cours par défaut
mois: courant    # ou 1 à 12
titre: Notre budget
```

Les flèches permettent de parcourir les autres mois. Toucher le titre revient au mois réglé.

## Accès

L'application s'ouvre uniquement à travers Home Assistant : la connexion HA protège les données.
Le capteur `sensor.budget_reste` contient des totaux par mois, visibles de tous les utilisateurs HA.

# ⚡ Système Intelligent de Gestion de l'Électricité (SEM)

![Python](https://img.shields.io/badge/Python-3.10+-blue?style=for-the-badge&logo=python&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![Status](https://img.shields.io/badge/Statut-Terminé-success?style=for-the-badge)

---

## 📌 Description du projet

Le **Système Intelligent de Gestion de l'Électricité (SEM)** est une application logicielle conçue pour surveiller, analyser et optimiser la consommation d'énergie électrique en temps réel. Face aux défis liés au gaspillage énergétique et à la gestion des pics de consommation, cette solution offre une plateforme complète permettant de simuler des flux électriques, de détecter automatiquement les anomalies grâce à un système d'alertes intelligentes, et de proposer des recommandations d'optimisation adaptées aux profils des utilisateurs.

---

## 🎯 Objectifs

L'objectif principal de ce projet est de fournir un outil d'aide à la décision et de pilotage énergétique performant. Plus précisément, le système vise à :
* **Surveiller en temps réel** les données de consommation électrique via un simulateur intégré.
* **Analyser les habitudes de consommation** pour identifier les périodes de pointe et les appareils énergivores.
* **Prévenir les incidents et surconsommations** grâce à un module d'alertes automatisées.
* **Optimiser la facture énergétique** en générant des recommandations intelligentes et personnalisées.
* **Offrir une interface ergonomique** distinguant clairement les besoins des utilisateurs finaux (clients) et ceux des gestionnaires (administrateurs).

---

## 👥 Présentation de l’équipe

Ce projet a été réalisé avec rigueur et collaboration par notre groupe d'étudiants :

| Nom & Prénom | Rôle / Responsabilités principales |
| :--- | :--- |
| **Aswan Awale Ahmed** | Chef de projet, Business Analyst |
| **Arafat Mohamed Houssein** | Tech lead |
| **Bourhan Omar Alaoui** | Quality Manager |
| **Charmake Mohamed Ibrahim** | Risk Manager |

---

## ⚙️ Technologies utilisées

Le projet s'appuie sur un écosystème moderne, léger et fiable :

* **Langage de programmation :** Python 3.x
* **Interface & Application principale :** Streamlit / Framework Web Python (`app.py`)
* **Base de données :** SQLite3 (`database.db`, `profiles.db`) pour une gestion rapide, locale et relationnelle des données et profils utilisateurs.
* **Analyse & Traitement des données :** Bibliothèques standard et scientifiques Python (manipulation de données, calculs statistiques et algorithmes d'optimisation).
* **Contrôle de version & Hébergement :** Git & GitHub.

---

## 🚀 Fonctionnalités (côté client et administrateur)

L'application est structurée autour de deux espaces distincts afin de répondre aux besoins spécifiques de chaque profil :

### 👤 Espace Client (Utilisateur)
* **Authentification & Gestion de profil :** Connexion sécurisée et personnalisation du profil énergétique (`profiles.db`).
* **Tableau de bord interactif :** Visualisation claire de la consommation électrique en temps réel et de l'historique (journalier, hebdomadaire, mensuel).
* **Réception d'alertes intelligentes :** Notifications immédiates en cas de dépassement de seuil, de pic anormal ou de risque de surcharge.
* **Conseils d'optimisation :** Recommandations personnalisées pour réduire la consommation et ajuster l'utilisation des équipements aux heures creuses.

### 🛠️ Espace Administrateur (Gestionnaire)
* **Supervision globale du réseau :** Vue d'ensemble de la consommation de tous les clients et gestion des profils enregistrés.
* **Contrôle du simulateur électrique :** Paramétrage et lancement de scénarios de consommation (`simulator.py`) pour tester la résilience du système.
* **Gestion des seuils et alertes :** Configuration des règles de déclenchement des alertes et suivi de l'historique des incidents (`alertes.py`).
* **Administration des bases de données :** Sauvegarde, restauration et maintenance de l'intégrité des données (`database.py`).

---

## 🗂️ Structure du projet

L'architecture du code source a été pensée de manière modulaire pour faciliter la maintenance et l'évolutivité :

```text
SYSTEME-INTELLIGENT-DE-GESTION-DE-LELECTRICITE/
│
├── alertes/
│   └── alertes.py               # Gestion et déclenchement des alertes de surconsommation
│
├── analyse/
│   └── analyse.py               # Traitement statistique et analyse des courbes de charge
│
├── database/
│   ├── database.py              # Scripts de connexion, requêtes et gestion SQLite
│   ├── database.db              # Base de données principale du système
│   └── database_sauvegarde.db   # Copie de sauvegarde de la base de données
│
├── optimisation/
│   └── optimisation.py          # Algorithmes de recommandations et d'économie d'énergie
│
├── simulator/
│   └── simulator.py             # Simulateur de flux et de consommation électrique
│
├── app.py                       # Point d'entrée principal de l'interface utilisateur
├── lancer_projet.py             # Script d'automatisation pour initialiser et démarrer le projet
├── profiles.db                  # Base de données dédiée aux profils et rôles utilisateurs
├── .gitignore                   # Fichiers et dossiers exclus du suivi Git
└── README.md                    # Documentation complète du projet
```

### ▶️ Installation et lancement rapide
1. **Cloner le dépôt :**
   ```bash
   git clone https://github.com/[VOTRE-IDENTIFIANT]/SYSTEME-INTELLIGENT-DE-GESTION-DE-LELECTRICITE.git
   cd SYSTEME-INTELLIGENT-DE-GESTION-DE-LELECTRICITE
   ```
2. **Lancer l'application :**
   ```bash
   python lancer_projet.py
   ```

---

## 🧪 Tests réalisés

Afin de garantir la fiabilité et la robustesse du système avant sa mise en ligne, plusieurs phases de tests ont été exécutées :

* **Tests unitaires des modules :** Vérification individuelle du bon fonctionnement des calculs dans `analyse.py` et des règles d'optimisation dans `optimisation.py`.
* **Tests de simulation de charge (`simulator.py`) :** Génération de scénarios extrêmes (pics de consommation soudains, coupures, variations continues) pour valider la réactivité du système.
* **Tests du système d'alertes (`alertes.py`) :** Vérification du déclenchement exact des notifications lors du franchissement des seuils critiques définis.
* **Tests d'intégrité des bases de données (`database.py`) :** Validation des opérations CRUD (Création, Lecture, Mise à jour, Suppression), de la gestion des profils (`profiles.db`) et des procédures de sauvegarde (`database_sauvegarde.db`).
* **Tests d'interface et d'ergonomie (`app.py`) :** Navigation complète entre les vues Client et Administrateur pour s'assurer de l'absence de bogues d'affichage.

---

## 📄 Licence

Ce projet est développé dans un cadre académique. Il est distribué sous la **Licence MIT** — vous êtes libre de le consulter, de le modifier et de le partager à des fins éducatives, sous réserve de mentionner les auteurs originaux.

---

## 🙏 Remerciements

Nous tenons à adresser nos sincères remerciements à **Dr. Moubarek Barre** pour son encadrement, la qualité de ses enseignements, ainsi que pour ses conseils précieux tout au long de la conception et de la réalisation de ce projet. Ses directives nous ont permis de structurer notre démarche d'ingénierie logicielle et de mener ce travail à bien.
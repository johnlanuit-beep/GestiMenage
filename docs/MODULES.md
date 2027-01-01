# Modules internes de GestiMénage

Note d'architecture issue de la discussion du 26 décembre 2026 et de
l'issue GitHub n°2. Le premier module livré en prototype est **Voyages** (nom technique historique : `vacances`).

## Principe

GestiMénage reste un cœur stable : authentification, foyers, comptes,
opérations, catégories, budgets, paramètres et sauvegarde. Les domaines
spécifiques grandissent comme **modules internes enfichables**, activables
par foyer, plutôt que d'alourdir le cœur.

Ce ne sont pas des plugins tiers : seuls les modules présents dans la
liste blanche `ALLOWED_MODULES` de `plugins/__init__.py`, livrés avec
l'application, peuvent être chargés. Aucun code téléchargé n'est exécuté.

## Contrat d'un module

Un module est un paquet Python sous `plugins/<id>/` qui fournit :

- `MANIFEST` : identifiant, libellé, version, version du cœur requise
  (`core_requires`, par exemple `>=1.6.0,<2.0.0`), description,
  activation par défaut, entrée de menu et réglages ;
- `init_schema(db)` : création idempotente de ses tables, préfixées par
  l'identifiant du module (`vacances_voyages`, `vacances_depenses`) et
  portant toutes un `household_id` ;
- `create_blueprint(context)` : un Blueprint Flask avec son API, son
  fragment de vue et ses ressources statiques ;
- `integration` : le contrat d'affichage intégré au shell (voir ci-dessous).

Le `context` (`plugins.ModuleContext`) expose uniquement les services du
cœur nécessaires : connexion à la base du foyer actif, activation du
module, identifiant du foyer, mode démo, jeton CSRF et lecture des
opérations de dépense. **Un module n'écrit jamais directement dans les
tables du cœur.** Pour rattacher une dépense, Voyages relie une opération
existante ; le montant reste compté une seule fois.

Un module qui échoue à s'importer, dont le manifeste est incohérent ou
dont la version du cœur est incompatible est signalé dans les journaux et
dans Paramètres > Plugins, sans empêcher le cœur de démarrer.

## Intégration au shell (pas de pages supplémentaires)

Direction validée par John le 26 décembre 2026 au soir, après essai de la
première version : un module se charge **dans** GestiMénage, il n'ouvre
pas une nouvelle page. Il hérite des mêmes patterns graphiques que le
reste de l'application.

Le manifeste déclare :

```python
"integration": {
    "mode": "integrated",              # seul mode autorisé
    "route": "module/<id>",            # lien profond #module/<id>
    "group": "projets",                # famille du menu latéral
    "label": "Voyages",
    "icon": "globe",
    "fragment": "/api/modules/<id>/view",
    "script": "/modules/<id>/static/<id>.js",
}
```

Le cœur, de son côté :

1. construit l'entrée de menu depuis le manifeste, uniquement si le
   module est activé pour le foyer, dans la famille déclarée, avec
   l'état actif visuel et l'ouverture de la famille ;
   une famille du menu sans aucune entrée visible disparaît : la
   branche Projets & Loisirs ne s'affiche que si au moins un de ses
   trois plugins est activé, et la branche Protection & Santé que si
   Protection ou Santé l'est ; elle ne montre alors que les entrées
   des modules activés ;
2. insère le **fragment HTML** du module dans l'hôte générique
   `#moduleViewHost`, au centre du shell : barre latérale gauche,
   barre supérieure, fil d'Ariane, thème clair/sombre et palettes
   restent ceux de l'application, sans rechargement de page ;
3. charge le script du module à la demande, une seule fois, puis
   appelle `mount(root, context)` ; le module s'enregistre avec
   `window.GestiModules.register(id, { mount })` et peut retourner une
   fonction de démontage, appelée quand on quitte la vue ;
4. fournit au module les services d'interface du cœur : `api`,
   `money`, `escapeHtml`, `fmtDate`, `showToast`, `readOnly` et
   `navigate(sous-route)` pour ses liens profonds internes ;
5. gère l'historique : `#module/<id>`, `#module/<id>/trip/42`,
   `#module/<id>/new`, bouton retour du navigateur et liens profonds
   restent cohérents, comme pour les vues du cœur.

Le module, de son côté :

- ne fournit **jamais** de page autonome : ni `<html>`, ni en-tête, ni
  feuille de style propre, ni navigation parallèle ;
- rend son fragment avec les classes du design system (`page-heading`,
  `eyebrow`, `loan-summary`, `rental-card`, `panel`, `button`,
  `form-grid`, `field`, `modal`, badges et jauges `module-*` définis
  dans `static/css/app.css` avec les tokens sémantiques) ;
- monte ses événements dans le fragment, sans toucher au shell, et
  nettoie ses écouteurs au démontage ;
- redirige ses anciennes URL de page, si elles ont existé, vers le
  lien profond intégré (`/vacances/42` → `/#module/vacances/trip/42`).

## Activation par foyer

L'activation vit dans les réglages de la base du foyer
(`modules_enabled`). En multi-clients, chaque espace a donc ses propres
modules. Un module désactivé disparaît du menu et de la Vue d'ensemble,
ses routes répondent 403, et ses données sont conservées pour une
réactivation ultérieure.

En mode démo, un module marqué `demo_enabled` est consultable en lecture
seule : la garde du cœur refuse toute écriture et SQLite est ouvert en
lecture seule.

## Option Voyages refondue et intégrée (module 0.5.0)

Direction validée par John le 26 décembre 2026 : refondre le plugin
avec l'ancien développement Voyages en **une seule option cohérente**,
plutôt que deux écrans qui se complètent.

- Le plugin pilote toute l'option : activé dans Paramètres > Plugins,
  l'entrée **Voyages** s'affiche ; désactivé, plus aucune entrée Voyages,
  ancien écran compris, et les routes du module répondent 403. Les
  données restent en base et redeviennent visibles à la réactivation.
  L'ancienne option des sections latérales ne pilote plus Voyages.
- Les données déjà en base de l'ancien développement (`trips`, statuts,
  projet lié) sont reprises de façon idempotente dans
  `vacances_voyages` via `core_trip_id` : import des fiches inconnues,
  mise à jour des fiches associées depuis le cœur, rapprochement d'un
  voyage du module manifestement identique au lieu d'un doublon.
- Vue de gestion passé / en cours / à venir / sans date, avec filtres et
  totaux par période (nombre, budget, dépensé, reste).
- Création unifiée : un nouveau voyage crée aussi sa fiche historique et
  son projet, par le service du cœur `create_trip_history`, puis le
  voyage du module y est associé. Aucune écriture directe du module
  dans les tables du cœur.
- Fiche voyage : budget prévu, dépensé calculé depuis les opérations
  rattachées, reste, jauge, statut historique et projet lié.
  Rattachement et détachement d'opérations existantes ; une opération
  ne peut être rattachée qu'à un seul voyage, et le dépensé historique
  n'est jamais additionné au dépensé des opérations.
- Tuile « Prochain voyage » sur la Vue d'ensemble quand l'option est
  active, lien vers la vue intégrée `#module/vacances`. En démo, les
  fiches historiques sont affichées en virtuel, sans écriture, en
  lecture seule.
- Vue intégrée au shell : liste, fiche, création en modale et
  rattachement d'opérations se font dans l'application, barre latérale
  visible et entrée Voyages active, avec les cartes, badges, jauges,
  formulaires et boutons du design system. Les anciennes URL
  `/vacances` et `/vacances/<id>` redirigent vers les liens profonds
  intégrés ; les gabarits de page autonome ont été supprimés.
- Tables `vacances_voyages` et `vacances_depenses`, isolées par
  `household_id` en plus de la séparation des bases par foyer.
- Dossier voyage complet (0.4.0, demandes de John du 26 décembre au
  soir) : statut modifiable (Idée, Planifié, Réservé, En cours,
  Terminé, Annulé) depuis carte et fiche, modification et suppression ;
  sources de financement ouvertes (`vacances_financements`), lignes
  libres typées (compte courant, épargne ou fonds propres, compte
  commun, emprunt ou crédit, voyage gagné ou offert, remboursement ou
  participation, autre) avec montant apporté et rattachement facultatif
  à une opération ou un compte existant via les services lecture seule
  `list_transactions` et `list_accounts` du cœur, jamais obligatoire ;
  écart financement moins dépenses sur la fiche.
- Équilibre forcé par voyage : dépensé affiché égal au budget estimé,
  badge « Équilibré, indicatif », reste 0, dépenses rattachées toujours
  visibles sans piloter le total, désactivable sans perte. Pensé pour
  les voyages anciens non traçables dans la base.
- Étapes et escales facultatives (`vacances_etapes`) : nom, lieu,
  dates, budget propre, dépenses rattachées à l'étape ou au voyage
  (`etape_id` sur `vacances_depenses`), budget et dépensé par étape.
- Infos pratiques facultatives sur le voyage : agence, compagnie,
  aéroports départ et arrivée, numéro de réservation, commentaires.
  Souvenirs (`vacances_souvenirs`) en libellé plus lien ou référence
  d'album, sans héberger d'images en base.
- Gestion complète (0.5.0) : modifier, supprimer avec confirmation
  (sans toucher aux opérations du foyer) et archiver un voyage depuis
  la carte ou la fiche. L'archivage (`archived_at`) est distinct du
  statut : un voyage Terminé archivé sort de la liste principale, des
  totaux courants et de la tuile Prochain voyage, mais reste
  consultable avec tout son dossier dans le filtre Archives ;
  désarchiver restaure exactement l'état antérieur, statut compris.
- Migrations douces et idempotentes : colonnes et tables ajoutées aux
  bases déjà déployées sans perte ; une fiche déjà reprise appartient
  au module et la resynchronisation historique n'écrase plus ses champs
  édités.

## Option Loisirs & activités refondue et intégrée (module 0.1.0)

Même approche que Voyages, validée par John le 27 décembre 2026 :
refondre le plugin avec l'ancien développement « Loisirs & activités »
en une seule option cohérente, intégrée au shell.

- Le plugin pilote toute l'option : activé dans Paramètres > Plugins,
  l'entrée **Loisirs & activités** s'affiche dans Projets & Loisirs,
  après Voyages ; désactivé, plus aucune entrée, ancien écran compris,
  routes en 403, données conservées. L'ancienne option des sections
  latérales ne pilote plus Loisirs.
- Données reprises de façon idempotente depuis `leisure_activities` et
  `leisure_history` via le service lecture seule
  `list_leisure_history` du cœur, association `core_leisure_id` :
  import des fiches inconnues, rapprochement d'une activité
  manifestement identique, champs édités jamais écrasés par la
  resynchronisation. Catégories historiques mappées vers les types
  Sport, Culture, Musique, Cours, Club, Sortie, Autre ; statuts Actif,
  En pause, Terminé, Résilié mappés vers En cours, En pause, Terminé,
  Annulé. Le coût historique annualisé reste affiché comme dépensé
  indicatif tant qu'aucune opération n'est rattachée, jamais
  additionné. Historique des inscriptions et renouvellements visible
  sur la fiche.
- Création unifiée : une nouvelle activité crée aussi sa fiche
  historique par le service du cœur `create_leisure_history`. Membre
  concerné ou famille entière via le service lecture seule
  `list_members`.
- Dossier activité : type, membre, statut modifiable (Idée, Inscrit,
  En cours, En pause, Terminé, Annulé) depuis carte et fiche, rythme
  ponctuel ou récurrent, jour, horaire, lieu, saison ou période,
  club ou organisateur, contact, numéro de membre, commentaires ;
  budget par saison ou par an ; gestion complète modifier, supprimer
  avec confirmation, archiver et désarchiver, archivage distinct du
  statut, hors liste et totaux, consultable dans Archives.
- Financement ouvert (`loisirs_financements`) : compte courant,
  épargne ou fonds propres, compte commun, participation,
  remboursement mutuelle ou employeur, activité offerte, autre ;
  rattachement facultatif opération ou compte, écart financement
  moins dépenses. Équilibre forcé indicatif désactivable, badge
  « Équilibré, indicatif », reste 0.
- Dépenses rattachées facultatives (`loisirs_depenses`), une opération
  déjà rattachée à un voyage ou une activité n'est pas re-proposée :
  pas de double comptage entre modules. Souvenirs
  (`loisirs_souvenirs`) en liens ou références, sans images en base.
- Suivi : filtres par période (en cours, à venir, passées, archives),
  membre et type, totaux par période et coût récurrent mensuel ;
  tuile « Activités en cours » sur la Vue d'ensemble. Démo lecture
  seule, fiches historiques affichées en virtuel sans écriture.
- Hors périmètre de ce lot : calendrier des séances une par une,
  présences, rappels, répartition entre participants.

## Option Projets refondue et intégrée (module 0.1.0)

Même approche que Voyages et Loisirs, validée par John le 27 décembre
2026 : gestion de projet dans un cadre ménage, pas construction ni
chantiers complexes, des objectifs concrets, des jalons à respecter
et attribuer, un retour sur investissement mesurable si nécessaire,
et un baromètre graphique de santé. Refondre le plugin avec l'ancien
développement « Projets » en une seule option cohérente, intégrée au
shell.

- Le plugin pilote toute l'option : activé dans Paramètres > Plugins,
  l'entrée **Projets** s'affiche en tête de Projets & Loisirs, avant
  Voyages et Loisirs & activités ; désactivé, plus aucune entrée,
  ancien écran compris, routes en 403, données conservées. L'ancienne
  option des sections latérales ne pilote plus Projets.
- Données reprises de façon idempotente depuis `household_projects`,
  `project_steps`, `project_events` et `project_links` via le service
  lecture seule `list_project_history` du cœur, association
  `core_project_id` : import des fiches inconnues, rapprochement d'un
  projet manifestement identique, champs édités jamais écrasés par la
  resynchronisation. Statuts historiques À l'étude, En cours, En
  pause, Réalisé, Arrêté mappés vers Idée, En cours, En pause,
  Terminé, Annulé ; catégories historiques conservées et mappées vers
  les types Maison, Jardin, Équipement, Administratif, Famille, Autre.
  Le dépensé historique reste affiché comme indicatif tant qu'aucune
  opération n'est rattachée, jamais additionné. Étapes historiques
  reprises comme jalons (`core_step_id`), journal de suivi et liens
  visibles sur la fiche, **voyage lié compris** : un voyage reste un
  projet du cœur, le lien n'est pas cassé, et la suppression du
  dossier module ne supprime ni le projet historique, ni le voyage,
  ni les opérations.
- Création unifiée : un nouveau projet crée aussi sa fiche historique
  par le service du cœur `create_project_history`, avec les règles du
  cœur. Responsable ou foyer entier via `list_members`.
- Dossier projet : nom, objectif en une phrase, type, responsable et
  membres concernés, dates de début et cible, priorité, statut
  modifiable (Idée, Planifié, En cours, En pause, Terminé, Annulé)
  depuis carte et fiche, contact, référence, commentaires ; gestion
  complète créer, modifier, supprimer avec confirmation, archiver et
  désarchiver, archivage distinct du statut, hors liste et totaux
  courants, consultable dans Archives avec tout le dossier. Un ancien
  projet se crée sans tous les détails budgétaires : tout reste
  modulable.
- Jalons attribués (`projets_jalons`) : libellé, date cible, membre
  attribué, montant du devis facultatif, note, retard calculé,
  création, modification, suppression, déplacement ↑ ↓ et tri par
  date cible, ordre conservé. Deux statuts distincts : la tâche
  (À faire / En cours / Fait) et le montant (Devis proposé, Devis
  validé, Payé en acompte, Payé en totalité — ces deux derniers
  déduits des paiements, jamais saisis). Un
  jalon fait peut être validé (effet visuel ✓) : son devis entre
  alors dans la tuile « Budget sur base des devis ». Bouton Payer
  par jalon (acompte ou totalité, source au choix) : le paiement
  alimente les dépenses réelles ; à la totalité, la tâche passe à
  « Fait ». **Clôture définitive** : tâche « Fait » et devis payé
  en totalité (payé >= devis > 0) = jalon « 🔒 Clôturé
  définitivement », verrouillé côté interface et serveur
  (modification, suppression, déplacement, validation, nouveau
  paiement et retrait de paiement refusés avec message clair ;
  supprimer le projet ne contourne pas le verrou). Le verrou est
  dérivé des conditions autant que du drapeau persisté, et la
  migration douce clôture les jalons déjà fait et payés en
  totalité, sans perte, de façon idempotente. Un acompte ne
  verrouille rien. Seule une **réouverture explicite du
  gestionnaire** (confirmation, note facultative, trace qui/quand
  journalisée dans `projets_jalons_journal` et visible sur la
  fiche) rend le jalon modifiable ; il se reclôture alors
  explicitement, ou automatiquement si les conditions cessent
  puis redeviennent vraies. Avancement en
  pourcentage de jalons faits, prochain jalon sur la carte, tuile
  « Prochains jalons » sur la Vue d'ensemble avec retards et
  projets à risque.
- Budget, financement, ROI : budget estimé facultatif, jamais
  réécrit par les devis ; tuile « Budget sur base des devis » à
  côté, somme des devis validés ou payés, écart et déviance en
  euros et en pourcentage, budget couvert ou dépassé, reste à
  payer des devis validés. Dépenses réelles sans double comptage,
  trois entrées distinctes comptées chacune une seule fois :
  opérations existantes rattachées avec recherche et filtre
  (`projets_depenses`, une opération ne va qu'à un seul projet,
  voyage ou activité), opérations « extra » hors opération
  courante (`projets_operations_extra`, achat carte Visa ou
  Mastercard, espèces, virement…, source, libellé, date, montant,
  note, CRUD complet), et paiements de jalons
  (`projets_paiements`) ; une opération utilisée pour payer un
  jalon est bloquée pour tout rattachement.
  Financement ouvert (`projets_financements`) : épargne ou fonds
  propres, compte commun, emprunt ou crédit, prime ou aide, revente,
  participation, autre ; libellé, montant, rattachement optionnel à
  une opération ou un compte, écart financement moins dépenses.
  Équilibre forcé indicatif désactivable, badge « Équilibré,
  indicatif », reste 0, pour les anciens projets. ROI optionnel
  simple : coût total, gain ou économie estimée par an, délai de
  retour calculé en années et mois, pur indicatif.
- Baromètre de santé, sur carte et fiche : jauge graphique à trois
  zones avec aiguille, couleur globale vert / orange / rouge (neutre
  si annulé), et trois signaux textuels — avancement des jalons,
  délais tenus ou en retard, budget sous contrôle, proche de la
  limite (85 %) ou en dérive — lisible sans dépendre uniquement de la
  couleur, libellés et détails en toutes lettres.
- Suivi : filtres par période, statut, responsable et archives,
  totaux par période ; souvenirs (`projets_souvenirs`) en liens ou
  références, sans images en base. Démo lecture seule seedée : un
  dossier cuisine ouvrable avec devis validés, acompte non
  verrouillé, jalon « Clôturé définitivement » avec sa trace et
  opération extra Visa, autres fiches historiques en virtuel sans
  écriture ; la réouverture y est refusée (lecture seule).
- Hors périmètre de ce lot : diagramme de Gantt, dépendances entre
  jalons, rappels, pièces jointes hébergées, répartition des coûts
  entre membres.

## Options Protection et Santé refondues et intégrées (modules 0.1.0)

Même approche que Voyages, Loisirs et Projets, validée par John le
27 décembre 2026 : les anciennes options Assurances et Santé sont
refondues en deux plugins, **Protection** et **Santé**, dans la famille
Protection & Santé du menu.

- Activation par foyer dans Paramètres > Plugins. Au premier passage,
  l'activation reprend l'ancien réglage des sections Assurances et
  Santé (actives par défaut) pour ne pas faire disparaître l'option ;
  ensuite, le choix explicite dans Plugins fait foi. Désactivé, le
  plugin masque son entrée et ses routes répondent 403, données
  conservées. Aucun des deux activé : la branche Protection & Santé
  disparaît ; un seul activé : elle ne montre que celui-là.
- Reprise idempotente des données du cœur via les services lecture
  seule `list_protection_history` / `list_sante_history` : compagnies,
  polices et historique des contrats d'un côté, praticiens et entrées
  médicales de l'autre. Les champs édités dans le module ne sont
  jamais écrasés par la resynchronisation ; une fiche supprimée ne
  ressuscite pas (tombstones). La création passe par les services
  unifiés du cœur, sans écriture directe dans ses tables.
- Protection : dossier par police (type, numéro, membre, titulaire,
  compagnie, courtier, dates, renouvellement calculé ou explicite,
  prime et équivalents mensuel/annuel, couverture, commentaires),
  statut modifiable, historique du contrat, documents en liens ou
  références, dépenses rattachées facultatives. Primes théoriques et
  dépenses réelles restent deux lectures distinctes, jamais
  additionnées. Tuile « Prochains renouvellements » sur la Vue
  d'ensemble.
- Santé : annuaire des praticiens et ligne du temps médicale par
  membre (type, statut, dates, prochain suivi, diagnostic, traitement,
  commentaires), documents en liens, dépenses rattachées
  facultatives, accès filtré par membre depuis Mon ménage. Tuile
  « Prochains suivis » sur la Vue d'ensemble.
- Gestion complète des deux côtés : créer, modifier, supprimer,
  archiver et désarchiver (archivage distinct du statut, hors liste et
  totaux, dossier consultable dans Archives). Le rattachement d'une
  opération est contrôlé croisé dans les cinq modules : aucune
  dépense ne peut être comptée dans deux dossiers.
- Démo lecture seule : fiches historiques affichées en virtuel, détail
  consultable, écritures visiblement désactivées et refusées.

## Paramètres par thèmes

Les dix tuiles des Paramètres sont rangées en cinq thèmes, un thème
ouvert à la fois, cartes de vue d'ensemble et recherche d'un réglage :

- **Visuel** : Options des sections (menu latéral), Thème de
  l'application, Palette de couleurs.
- **Produit et budget** : Début du mois budgétaire (pivot), Natures
  d'opération, Gestion des lettres et documents location.
- **Plugins** : activation par foyer des modules (Projets,
  Voyages, Loisirs & activités, Protection, Santé, Fiscal, Pension,
  Milow, Entretien du foyer).
- **Connexion et mail** : Configuration Email (SMTP), Connexion à
  l'application (Google OAuth et mot de passe de secours).
- **Données et base** : Sauvegarde de la base de données
  (automatique, copie, restauration).

Liens directs : `#parametres/theme-visuel`, `#parametres/theme-produit`,
`#parametres/theme-plugins`, `#parametres/theme-connexion`,
`#parametres/theme-donnees`, ou l'identifiant d'une tuile
(`#parametres/settingsModulesPanel`). Aucune tuile ni fonction n'a
disparu ; la démo reste en lecture seule.

## Plugin Fiscal (module 0.1.0)

Direction validée par John le 27 décembre 2026 : fiscalité belge
**générale**, pour n'importe quel ménage, pas taillée pour une
situation particulière, avec les liens au ménage au centre pour une
gestion optimale.

- Activable par foyer dans Paramètres > Plugins, intégré au shell ;
  sa branche **Fiscalité** ne s'affiche que si le plugin est
  sélectionné. Désactivé, l'entrée disparaît sans perte ; démo
  lecture seule avec trois années fictives.
- Situations activables selon le foyer : salarié, indépendant,
  pensionné, revenus locatifs, autres revenus, enfants à charge,
  déclaration commune ou séparée. La checklist de préparation est
  générée selon ces situations (fiches 281.10/281.11, versements
  anticipés, revenu cadastral, frais de garde…).
- Dossier par année de revenus (exercice = année + 1) : statut
  modifiable (À préparer, Déposée, Avertissement reçu, Clôturée),
  revenus par membre et par type, précompte, versements anticipés,
  réductions utilisées, résultat à payer ou à rembourser, échéances
  de dépôt, paiement et remboursement, compte du foyer, gestion
  complète créer/modifier/supprimer/archiver, équilibre forcé
  indicatif pour les vieilles années sans détails.
- Import du document officiel (avertissement-extrait de rôle ou
  déclaration, PDF ou texte collé) : extraction au mieux avec la
  seule bibliothèque standard, montants proposés près de mots-clés
  connus, résumé, champs non lus nommés. **Rien n'est figé
  automatiquement** : l'utilisateur relit, corrige, puis valide ;
  le fichier n'est pas hébergé, seul son nom est gardé en
  référence. Un scan ou un PDF chiffré ne donne rien et c'est dit
  clairement ; la saisie manuelle reste toujours possible.
- Comparaison d'une année à l'autre : graphique revenu imposable /
  impôt, taux moyen, taux marginal indicatif, écarts expliqués en
  toutes lettres.
- Analyse et optimisation : avis indicatifs chiffrés en ordre de
  grandeur (épargne-pension, dons, titres-services, frais de garde,
  versements anticipés, frais réels contre forfait, répartition
  entre conjoints, remboursement ou solde important), mention
  visible que ce n'est pas un avis fiscal officiel, aucune promesse
  de gain. Estimateur indicatif simple, pas un simulateur officiel.
- Liens ménage : membres et qui déclare quoi, opérations du foyer
  rattachées aux réductions sans double comptage avec les autres
  modules (contrôle croisé dans les modules), compte de
  remboursement, tuile Échéances fiscales sur la Vue d'ensemble.
- Tables `fiscal_annees`, `fiscal_revenus`, `fiscal_reductions`,
  `fiscal_checklist`, `fiscal_depenses`, `fiscal_documents`,
  isolées par `household_id`, migrations douces idempotentes.

## Plugin Pension (module 0.2.0)

Direction validée par John le 28 décembre 2026 : préparer la pension
par membre actif, en préventif, sans reproduire le calcul officiel.

- Activable par foyer dans Paramètres > Plugins, intégré au shell,
  branche **Fiscalité & Pension** affichée seulement si Fiscal ou
  Pension est sélectionné. Désactivé, l'entrée disparaît sans perte ;
  démo lecture seule avec deux dossiers fictifs (un avec piliers, un
  sans, avis préventif visible).
- Fiche membre : onglet renommé **Carrière et situation
  professionnelle**, nouveau volet **Pension** léger (régime, âge
  légal, première date, date à l'âge légal, pension mensuelle
  estimée, compléments mensuels et détail, date de mise à jour).
- Dossier par membre actif (salarié, indépendant, fonctionnaire,
  chômeur, maladie…) : statut, carrière, dates et montants à la
  première date, à l'âge légal et à une date choisie, source
  (Manuel, MyPension recopié, Mixte), hypothèses modifiables,
  gestion complète créer/modifier/supprimer/archiver.
- **Guidance pas à pas** vers mypension.be : l'utilisateur se
  connecte lui-même avec itsme, recopie première date, montant
  estimé, mention malus/bonus (ex. « PAS DE MALUS »), conditions
  (ex. 63 ans et 42 ans travaillés), années compatibles et jours
  attendus, champ par champ. Aucune connexion automatique,
  aucun code itsme demandé ou stocké ; encodage manuel complet
  toujours possible.
- **Piliers complémentaires** : épargne pension, assurance groupe,
  assurance complémentaire, rente, épargne libre — capital,
  versement mensuel, rente mensuelle, gestion complète. Chaque
  pilier a un **mode de comptage explicite** : rente comptée
  (capital informatif), capital étalé compté (rente informative)
  ou informatif seulement ; jamais les deux additionnés. Défaut
  prudent des piliers existants : rente comptée si une rente est
  encodée, sinon capital étalé. Équivalent officiel encodable et
  rapproché du total compté.
- **Malus, bonus et conditions** : mentions et impacts signés
  (% et €/mois) à la première date, à la date choisie et à l'âge
  légal, appliqués au prédictif seulement sur choix explicite ;
  âge minimum et années requises, années comptabilisées et
  compatibles, jours comptés et attendus par année, périodes
  assimilées, temps partiel, maladie, chômage, progression
  visuelle et avis condition à risque / malus évitable / bonus.
- **Prédictif du foyer** : somme nette encore à percevoir jusqu'à
  chaque date (revalorisation annuelle), train de vie depuis les
  opérations réelles (moyenne, minima 25e centile, maxima 75e
  centile, entrées et dépenses annuelles moyennes), comparaison
  première date / date choisie / âge légal, taux de remplacement,
  impact sur le bilan du ménage, emprunts restant à solder et
  épargnes simulées prudemment (rendement affiché, capital étalé
  sur un nombre d'années modifiable).
- **Avis préventifs indicatifs** : trou de revenu sans pilier avec
  capital indicatif et épargne mensuelle pour le couvrir, piliers
  existants mis en évidence, gain d'attendre, rappel annuel de
  rafraîchissement des données officielles. Avis, jamais décision.
- Pas de financement ni d'équilibre forcé : un dossier pension n'est
  pas un dossier de dépenses, il n'y a ni budget à financer ni
  solde à forcer ; les montants viennent de mypension.be ou de la
  saisie manuelle.
- Tables `pension_dossiers`, `pension_piliers`, isolées par
  `household_id` ; contexte foyer en lecture seule via le cœur
  (`list_pension_context` : membres, train de vie, emprunts, comptes).

## Plugin Milow — Assistant (module 0.4.0, écriture confirmée)

Direction validée par John le 30 décembre 2026 : un petit assistant
« à l'image de Muse », nommé **Milow**, qui aide le gestionnaire à
répondre à ses questions sur le périmètre du ménage.

- Activable par foyer dans Paramètres > Plugins, intégré au shell :
  **avatar flottant** reprenant à l'identique l'image de Muse
  (personnage crème pelucheux, lunettes de soleil noires, maille
  verte), WebP transparent animé en CSS (flottement doux, plus vif
  pendant la réponse, statique si mouvement réduit), fondu dans
  l'écran sans fond ni bordure ni carré sur tous navigateurs —
  les vidéos du MVP avaient perdu leur alpha (carré violet sur
  iPad/Safari) et ont été retirées. Accessible
  clavier/lecteur d'écran, responsive, présent
  dans tout le shell quand le module est activé, panneau de chat
  intégré, plus vue module complète `#module/milow` (chat,
  paramètres, aide). Désactivé, avatar et entrée disparaissent sans
  perte ; démo lecture seule sur données fictives.
- **Écriture confirmée** (0.4.0, §7.7 audit) : une demande du
  périmètre sûr — **opération simple** (recette/dépense, jamais un
  transfert), **plan d'entretien marqué fait** (modules d'entretien
  activés), **note ou échéance** (checklist Pilotage) — devient une
  proposition structurée (`milow_write_proposals`, isolée par foyer
  ET utilisateur, expiration 30 minutes) affichée sur une **carte de
  validation** montrant exactement ce qui sera écrit, champs
  corrigeables au tactile. Rien n'est écrit sans confirmation
  explicite ; l'écriture passe par les services du cœur
  (`assistant_write_options` / `assistant_apply_write` /
  `assistant_undo_write`, mêmes validations que l'interface :
  catégories fermées par sens, compte des opérations, pivot et
  statut « à valider »), est journalisée au journal d'audit du
  Lot 1 (origine `milow`) et annulable, annulation tracée ;
  « ne rien écrire » annule la proposition, tracé aussi. Double
  confirmation refusée (409), proposition d'autrui invisible (404).
  **Jamais** de suppression, de modification de solde, de transfert,
  de récurrence ni d'envoi externe : refus explicite, ces actions
  restent dans leurs écrans dédiés. En démo, la carte est fictive
  et simulée côté client, rien n'est persisté ni écrit ; les
  endpoints `ask` et `export-pdf` restent exemptés étroitement de
  la garde démo, les endpoints d'écriture non.
- **Dialogue itératif consenti** (0.2.0) : Milow connaît le compte
  connecté, son rôle et le foyer (`current_user` du cœur, aucun
  secret) et répond à « qui suis-je ? » ; le lien compte ↔ membre
  n'est retenu qu'après confirmation dans le chat (« je suis … »
  puis Oui/Non). Souvenirs uniquement explicites (« souviens-toi
  que… ») ou confirmés (proposition Oui/Non), jamais en silence,
  aucune inférence sensible retenue ; « qu'est-ce que tu sais de
  moi ? » liste les souvenirs datés et sourcés, « oublie… » supprime
  après confirmation, vue module avec suppression unitaire/totale.
  Au plus une question de découverte par conversation, désactivable.
  Déductions présentées comme telles, jamais retenues sans accord.
- **Chat tactile** : zone messages scrollable au doigt (iPad),
  hauteur contrainte au viewport visuel (clavier virtuel), pas de
  scroll forcé si l'utilisateur lit l'historique, bouton
  « Derniers messages », position conservée à la réouverture.
- **Moteur local déterministe** (MVP) : aucun appel réseau, aucune
  clé API. Intentions simples en français (mots-clés/patterns),
  outils structurés en lecture seule — jamais de SQL libre généré —
  calculs Python déterministes, réponses avec sources, période
  (mois d'imputation, pivot) et formule, tableaux, graphique en
  barres CSS, liens vers l'écran concerné, questions suggérées.
  Quand l'information est absente, Milow le dit.
- Périmètre : composition du ménage, soldes des comptes,
  opérations (période, catégorie, membre, recherche, totaux,
  plus grosse dépense), emprunts/dettes, projets (estimé, devis,
  dépenses réelles sans double comptage), résumé d'ensemble, et
  résumé des modules **activés** (pension, fiscal, voyages,
  loisirs, protection, santé). Un module désactivé est invisible.
  Contexte cœur via `list_assistant_context` (membres, comptes
  avec soldes, opérations ventilées, emprunts, pivot, mois courant).
- **Export PDF** d'une réponse, recalculé côté serveur depuis la
  question (le client n'injecte aucun chiffre), avec le générateur
  PDF sans dépendance du repo (`courrier_pdf`).
- **Fournisseur configurable** : interface moteur prévue pour un
  futur moteur IA externe, désactivé par défaut. Le champ clé API
  existe dans les paramètres mais est désactivé : aucune clé n'est
  stockée en clair, le stockage sûr reste à mettre en place avant
  tout branchement, qui demandera une décision explicite
  (fournisseur, confidentialité, coût).
- Hors MVP, documenté : voix (bouton micro désactivé « Bientôt »),
  capture d'écran, écriture confirmée, vraie IA externe.

## Plugin Entretien du foyer (module 0.1.0, Lot 1 finalisation)

Maintenance applicative visible dans l'app (audit expert §8) :
journal d'audit des changements (§8.3), export complet du foyer et
restauration de test (§8.2), qualité des données v1 (§8.4, contrôles
§6.4). Dernier volet du Lot 1 « Confiance dans les chiffres », après
le pointage/jalons et l'import CSV bancaire.

- **Noyau ou plugin ?** La journalisation et l'export sont du noyau
  (`maintenance.py`, toujours actifs) : un foyer qui désactive le
  plugin continue d'être journalisé et peut exporter via l'API du
  cœur. Le plugin, activable par foyer et **actif par défaut**, porte
  l'écran intégré `#module/entretien` (famille Foyer & Patrimoine) :
  trois onglets Qualité des données, Journal des changements, Export
  et restauration. Désactivé, l'écran et les constats disparaissent,
  les données (journal, constats ignorés) restent en base.
- **Journal d'audit** (`audit_log`, isolé par `household_id`) : qui
  (compte connecté), quand (UTC), quoi, avant/après résumé, sur les
  écritures sensibles — opérations (création, modification,
  validation, pointage, suppression), comptes et jalons de solde
  (confirmation, réouverture), imports et annulations de lots,
  projets et jalons (dont réouvertures, via `context.audit_log`),
  membres, paramètres, règles de catégorisation, activations de
  plugins, export et restauration de test, constats ignorés.
  Journalisé dans la même transaction que l'écriture. **Ajout seul** :
  aucune route ne modifie ni ne supprime une entrée. Aucun secret,
  mot de passe, jeton ni numéro de compte complet (masqué, 4
  derniers chiffres). Consultation filtrée (période, domaine,
  acteur, recherche) et export CSV.
- **Export complet du foyer** : archive ZIP en formats ouverts —
  `manifest.json` (versions application/cœur/schéma/plugins, date,
  compteurs par domaine et par table, empreintes SHA-256),
  `donnees/<domaine>.json`, `csv/<table>.csv`, `LISEZ-MOI.txt`.
  Sans secrets : authentification, SMTP et sauvegardes exclus,
  numéros de compte masqués. L'export est journalisé et **jamais
  disponible en démo** (manifeste consultable sur données fictives).
- **Restauration de test** : import de l'archive (actuelle ou
  déposée) dans un foyer isolé en mémoire, schéma recopié, rapport
  de contrôle compteurs manifeste vs restauré, écarts, intégrité et
  clés étrangères. **Aucun écrasement de la production** : cet écran
  ne propose pas de restauration de production (la restauration de
  sauvegarde existante reste le parcours de reprise, avec copie de
  sécurité préalable). Autorisée en démo car sans écriture.
- **Qualité des données v1** : doublons probables d'opérations
  (même compte/montant/libellé normalisé, dates à 3 jours près),
  opérations orphelines ou sans compte/catégorie/membre, comptes
  sans jalon depuis 60 jours, écarts de rapprochement non nuls
  (formule du cœur réutilisée), épargne négative, fiches incomplètes
  (membres, biens, comptes). Chaque constat : sévérité, explication,
  lien vers l'écran de correction, **ignorer avec mémoire**
  (`quality_ignored`, clé + empreinte des données : le constat ne
  réapparaît que si les données changent). Aucune correction
  automatique sans validation humaine.
- **Démo** : journal fictif consultable, manifeste et restauration
  de test sur données fictives, écritures refusées (lecture seule).
- **Docker** : `maintenance.py` est un nouveau fichier racine
  importé par `app.py`, ajouté aux lignes `COPY` du Dockerfile
  (incident du 31/12 avec `bank_import.py`).

## Plugin Pilotage du foyer (module 0.1.0, Lot 2 transversal)

Couche transversale (audit expert §3.7/§7/§9 Lot 2) : centre
d'alertes unifié, checklist vivante, calendrier d'échéances,
trésorerie 30/60/90, recherche globale v1, engagements récurrents.

- **Noyau ou plugin ?** La logique vit dans `transversal.py`
  (noyau, toujours actif) : la cloche d'alertes respecte mémoire,
  seuils et adoption même plugin désactivé. Le plugin, activable par
  foyer et **actif par défaut**, porte l'écran intégré
  `#module/pilotage` (famille Budget, sept onglets). Désactivé,
  l'écran disparaît, les données (mémoire, seuils, checklist)
  restent en base, isolées par `household_id`.
- **Centre d'alertes avec mémoire** : vu (reste visible, sort du
  badge), reporter (durée réglable), écarter (revient si l'empreinte
  de la situation change), ne plus signaler (jusqu'à réaffichage
  depuis le centre). **Seuils réglables** bornés (fenêtre d'échéance
  J−, liquidités en mois de dépenses, ratios d'endettement, grâce
  emprunt, niveau minimal info/attention/urgent) et **adoption par
  familles de règles** séparée alertes/checklist : par défaut seules
  les familles historiques du cœur alertent et trois familles
  alimentent la checklist — anti-fatigue d'alerte.
- **Fournisseurs d'échéances déclarés** : chaque plugin déclare dans
  son manifeste `echeances.fournisseur` et expose
  `deadlines(db, household_id, start, end)` en lecture seule
  (Projets, Voyages, Loisirs, Protection, Santé, Fiscal, Pension ;
  Milow, Entretien et Pilotage déclarent n'en produire aucune).
  Seuls les plugins **actifs** du foyer sont interrogés ; un
  fournisseur en échec est signalé, jamais bloquant. Le noyau
  fournit récurrences non générées, opérations à valider, emprunts,
  loyers, fins de bail et polices du cœur.
- **Checklist vivante adoptable** : éléments automatiques par
  familles adoptées, synchronisés idempotemment pour le mois
  budgétaire (condition disparue = élément « à faire » retiré, fait/
  écarté conservés), éléments manuels (ajout, échéance, suppression),
  **revue mensuelle au jour pivot** (prochaine revue affichée).
- **Calendrier des 60 prochains jours** : échéances unifiées +
  checklist datée, groupées par date, montants connus seulement,
  totaux indicatifs avec avertissement de doublon possible.
- **Prévision de trésorerie 30/60/90 jours par compte**, explicable
  au clic (formule, flux comptés, entrées, limites, point bas).
  Comptage unique : solde encodé supposé actuel + opérations à
  valider datées (en retard à J0) + récurrences pas encore générées.
  Emprunts, loyers, primes et échéances de plugins ne sont **pas**
  additionnés (ils n'entrent que via récurrence ou à-valider) et le
  prévisionnel mensuel existant reste une autre lecture : les deux
  se recoupent sur les à-valider, ne s'additionnent jamais.
- **Recherche globale v1** en lecture seule, insensible aux
  accents : opérations, membres, biens, projets (cœur + plugin
  actif), documents référencés des plugins actifs, résultats groupés
  avec lien profond. Aucun contenu de fichier lu.
- **Engagements récurrents unifiés en lecture seule** : récurrences,
  emprunts, polices (cœur + Protection), loisirs, cotisations
  Pension, loyers attendus, annualisés et en équivalent mensuel ;
  doublon probable avec une récurrence du cœur signalé et **exclu
  des totaux**. Modification uniquement à la source.
- **Démo** : familles adoptées, élément manuel et mémoire fictifs,
  écritures refusées et visiblement désactivées (lecture seule).
- **Docker** : `transversal.py` est un nouveau fichier racine
  importé par `app.py`, ajouté aux lignes `COPY` du Dockerfile.



## Plugin Foyer réel (module 0.1.0, Lot 4 foyer réel)

Le foyer tel qu'il vit (audit expert §3.5/§4.6/§4.7/§9 Lot 4) :
membres et droits par rôle, dépenses partagées et remboursements,
enfants et garde, animaux, inventaire. Général pour tous les
foyers, jamais taillé pour un ménage particulier.

- **Noyau ou plugin ?** La logique vit dans `foyer.py` (fichier
  racine, ajouté aux lignes `COPY` du Dockerfile, comme
  `transversal.py`) ; le plugin, activable par foyer et **désactivé
  par défaut**, porte l'écran intégré `#module/foyer` (famille
  Foyer & patrimoine, six onglets). Désactivé, l'écran disparaît,
  les données restent, isolées par `household_id` (tables
  préfixées `foyer_`). Exception `.gitignore` pour
  `plugins/foyer/__init__.py` dès la création (leçon hotfix
  Pilotage).
- **Membres et droits par rôle** : rôle déclaré par membre
  (gestionnaire, contributeur, lecture seule, enfant, invité
  temporaire), matrice de droits affichée, statut de présence
  (résident, hébergé temporaire, rattaché vivant ailleurs, garde
  alternée, parti) avec période, convention de participation
  (montant fixe, pourcentage, au réel, parts égales, aucune). Sans
  déclaration, un rôle proposé est affiché comme tel, rien n'est
  écrit. Application honnête : dans ce module, un membre déclaré
  lecture seule / enfant / invité identifié par son e-mail de
  connexion ne peut pas écrire ; le gestionnaire du compte garde
  la main sur les rôles. L'application à tous les écrans viendra
  avec les droits par membre complets (audit §8.9).
- **Dépenses partagées et remboursements** : qui a avancé (membre
  ou tiers), répartition parts égales / pondérées / pourcentages /
  montants libres, **au centime près** (reste aux plus forts
  restes, somme exacte), remboursements entre membres et tiers,
  soldes « qui doit quoi » explicables au clic (formule, lignes,
  somme de tous les soldes = 0 €) et règlement proposé en un
  minimum de virements — proposition seulement, rien d'encodé
  automatiquement. Comptage unique : ces montants ne sont jamais
  additionnés au budget ; le lien facultatif vers une opération
  est informatif. Archivage distinct de la suppression, hors
  soldes.
- **Enfants et garde** : mode et rythme informatifs (semaines
  paires/impaires, 2-2-3…), autre parent comme tiers, pension
  alimentaire typée (reçue/versée, montant, jour 1-28), frais
  partagés convenus, prochaine révision. Constat sobre, aucune
  conclusion juridique ni arbitrage.
- **Animaux** : les fiches restent dans le cœur (`household_pets`,
  Mon ménage) ; le module ajoute le suivi de soins (vétérinaire,
  puce, stérilisation, vaccins, rendez-vous, assurance) sans
  dupliquer la fiche.
- **Inventaire du foyer** : objets par catégorie et pièce,
  propriétaire, achat, valeur actuelle estimée, numéro de série,
  garantie jusqu'à, assuré ou non, état ; totaux explicables au
  clic par catégorie. Estimation du foyer pour l'assurance et la
  transmission, pas une expertise, pas du budget.
- **Échéances Pilotage** : fournisseur déclaré, famille « foyer »
  (adoption opt-in, alertes et checklist) — pension alimentaire
  mensuelle, révision de garde, vaccins et rendez-vous
  vétérinaires, fins de garantie, fins de présence temporaire.
- **Milow** : répond en lecture seule avec sources quand le plugin
  est actif (qui doit quoi, garde et pension, soins animaux,
  inventaire, rôles) ; plugin inactif, il le dit et n'invente
  rien.
- **Démo** : rôles déclarés, partages avec tiers et règlement
  proposé, garde alternée et pension reçue, soins animaux,
  inventaire — fictif, lecture seule, écritures visiblement
  désactivées (seed version 14).
- **Limites assumées** : registre documents et procurations
  transversal non inclus dans ce lot (audit §8.7 temps 1, à
  décider) ; droits par membre non appliqués hors de ce module ;
  pas de modèles de situations de vie dans ce lot.

## Limites du prototype

- Répartition entre participants livrée par Foyer réel (Lot 4) ; registre documents transversal encore à décider (audit §8.7). Checklist et alertes livrées par le Pilotage (Lot 2).
- Loisirs : pas de calendrier des séances, présences ni rappels dans ce lot.
- Projets : pas de Gantt, dépendances entre jalons ni rappels dans ce lot ;
  le baromètre et le ROI sont indicatifs.
- Pas de photos hébergées : souvenirs en liens ou références seulement.
- Pas de création d'opération depuis le module : on rattache l'existant.
- Pas de plugins tiers, pas de marketplace, pas de signature de code.
- Les anciens écrans Projets, Voyages, Loisirs, Assurances et Santé
  restent dans le code mais ne sont plus affichés : leur suppression
  complète viendra après validation des refontes.
- Protection et Santé : pas de rappels automatiques ni de pièces
  jointes hébergées dans ce lot ; documents en liens ou références.
- Pension : pas de connexion itsme automatique ni de calcul
  officiel reproduit ; guidance de recopie et saisie manuelle,
  prédictif indicatif sur hypothèses affichées.
- Milow : moteur local, pas de vraie IA externe, pas de voix,
  pas d'écriture dans le ménage ; mémoire de dialogue consentie,
  lecture seule et sources citées.
- Fiscal : pas de simulateur officiel ni de calcul d'impôt complet,
  avis et estimateur indicatifs seulement ; import PDF au mieux
  (scan ou PDF chiffré illisible, dit clairement), fichier officiel
  non hébergé, chiffres toujours à valider par l'utilisateur.

## Ajouter un module

1. Créer `plugins/<id>/` avec manifeste (dont `integration`), schéma
   préfixé, Blueprint, fragment de vue et script qui s'enregistre via
   `window.GestiModules.register`.
2. Ajouter l'identifiant à la liste blanche `ALLOWED_MODULES`.
3. Ajouter le paquet à l'image Docker si nécessaire (déjà couvert par
   `COPY plugins ./plugins`).
4. Écrire les tests de contrat : activation/désactivation, isolation
   entre foyers, mode démo, parcours principal, fragment intégré sans
   page autonome et redirections des anciennes URL.
5. Documenter le module ici et dans le journal des versions.


## Santé / monitoring (Administration, Lot 1 maintenance)

Page « Santé / monitoring » dans **Administration de l'installation**,
réservée au super-admin (`GET /api/admin/sante`, rapport daté
`GET /api/admin/sante/rapport.md`) : lignes de code par type et plus gros
fichiers, routes/API par domaine, temps de réponse application mesurés côté
serveur (médiane, p95, routes les plus lentes, fenêtre récente, agrégats en
mémoire sans donnée personnelle, remis à zéro au redémarrage), taille des
bases par espace et compteurs par table, versions app/cœur/plugins,
démarrage du processus (dernier déploiement connu), erreurs 5xx récentes
sans données sensibles, sauvegardes et dernier export journalisé, inventaire
de code mort candidat (aucune suppression automatique : suppression seulement
après preuve d'inutilisation et tests verts, par petits commits réversibles).
Le temps réseau/NAS de bout en bout se mesure depuis le navigateur et n'est
pas confondu avec le temps application. `monitoring.py` est copié dans
l'image Docker.

## Plugins Véhicule, Maison, Énergie (modules 0.1.0, Lot 5)

Les trois domaines du quotidien qui manquaient (audit expert
§3.6/§9 Lot 5), chacun en plugin intégré alimentant alertes et
checklist dès le premier jour. Général pour tous les foyers,
jamais taillé pour un ménage particulier.

- **Noyau ou plugins ?** La logique commune vit dans
  `quotidien.py` (fichier racine, ajouté aux lignes `COPY` du
  Dockerfile) ; les trois plugins, activables par foyer et
  **désactivés par défaut**, portent chacun leur écran intégré
  (`#module/vehicule`, `#module/maison`, `#module/energie`,
  famille Foyer & patrimoine, aperçu + onglets par entité,
  formulaires construits depuis le schéma renvoyé par l'API).
  Désactivé, l'écran disparaît, les données restent, isolées par
  `household_id` (tables préfixées `vehicule_`, `maison_`,
  `energie_`). Exceptions `.gitignore` pour les trois
  `__init__.py` dès la création (leçon hotfix Pilotage).
  Archivage distinct de la suppression, hors synthèse.
- **Véhicule** : fiches véhicules (type, immatriculation,
  carburant ou électrique, kilométrage relevé, assureur et
  renouvellement, contrôle technique valable jusqu'au, prochain
  entretien en date et km, pneus montés et permutation) ;
  entretiens et contrôles techniques datés au kilométrage
  (résultat du contrôle, prochaine échéance) ; pleins de
  carburant ou recharges. **Consommation de plein à plein
  explicable au clic** : quantité entre deux pleins complets
  (pleins partiels intermédiaires additionnés) / distance × 100,
  dernier segment et moyenne ; coût au kilomètre et coût annuel
  de roulement (carburant 12 mois + entretiens 12 mois + prime
  annuelle encodée), hors crédit/renting déjà suivi dans les
  emprunts — pas de double comptage.
- **Maison** : équipements et installations par catégorie
  (chauffage, eau chaude, toiture, menuiseries, électroménager,
  sanitaire, électricité, ventilation, extérieur, sécurité),
  pièce, marque/modèle/série, installation, prix, installateur,
  **garantie jusqu'au, manuel référencé** (lien ou lieu de
  rangement, jamais hébergé), état, prochain entretien et
  intervalle ; entretiens datés (chaudière, ramonage, VMC et
  filtres, gouttières, fosse, adoucisseur, cuve, contrôles) avec
  coût, prestataire, résultat et prochaine échéance. Synthèse
  explicable : équipements suivis, garanties expirées ou sous
  90 jours, coût des entretiens des 12 derniers mois.
- **Énergie** : compteurs et contrats (électricité, gaz, eau,
  mazout, pellets ; numéro de compteur/EAN, fournisseur,
  référence, fin de contrat, unité, prix unitaire actuel,
  redevance fixe annuelle, capacité de cuve, prochain relevé) ;
  relevés d'index ou livraisons datés, relevé estimé marqué.
  **Consommation et coût estimé explicables au clic** :
  différence d'index, jours, par jour et annualisée, coût =
  consommation × prix unitaire encodé + redevance fixe
  proratisée — estimation dite comme telle, la facture du
  fournisseur fait foi (taxes, tarifs jour/nuit et
  régularisation non modélisés). Mazout/pellets : livraisons et
  prix moyen, jamais présentés comme la consommation. Un index
  décroissant est refusé avec explication (compteur remplacé =
  nouveau compteur).
- **Échéances Pilotage** : fournisseurs déclarés, familles
  « vehicule », « maison », « energie » (adoption opt-in,
  alertes et checklist, calendrier 60 jours) — contrôle
  technique, renouvellement d'assurance (montant, sortie),
  entretiens et permutation pneus ; fins de garantie et
  entretiens maison ; fins de contrat et relevés à faire.
- **Milow** : répond en lecture seule avec sources quand le
  plugin concerné est actif (consommation et coût du véhicule,
  garanties et entretiens maison, relevés et consommation
  d'énergie) ; plugin inactif, il le dit et n'invente rien.
- **Démo** : voiture fictive avec pleins (5,50 L/100 km),
  chaudière et garanties, compteurs électricité/gaz/eau et
  cuve mazout fictifs, familles adoptées au Pilotage — lecture
  seule, écritures visiblement désactivées (seed version 15).
- **Limites assumées** : registres de suivi seulement, aucun
  montant n'entre dans le budget (les opérations restent la
  source des flux) ; pas de tarifs jour/nuit ni de comparaison
  d'offres fournisseurs ; manuels référencés, pas hébergés
  (hébergement de documents = chantier sécurité séparé) ;
  assurance véhicule détaillée (franchises, sinistres) reste
  dans Protection.

## Plugins Entretien maison, Entretien véhicule, Jardin, Appareils (modules 0.1.0, plans d'entretien)

Quatre plugins minces de plans d'entretien du foyer (audit expert
§3.6, domaine maison/entretiens et véhicule, étendu au jardin et
aux appareils), chacun en plugin intégré alimentant alertes et
checklist dès le premier jour. Général pour tous les foyers,
jamais taillé pour un ménage particulier.

- **Noyau ou plugins ?** La logique commune vit dans
  `plans_entretien.py` (fichier racine, ajouté aux lignes `COPY`
  du Dockerfile) ; les quatre plugins, activables par foyer et
  **désactivés par défaut**, portent chacun leur écran intégré
  (`#module/entretien_maison`, `#module/entretien_vehicule`,
  `#module/jardin`, `#module/appareils`, famille Foyer &
  patrimoine, aperçu + onglets Plans / Historique, formulaires
  construits depuis le schéma renvoyé par l'API). Désactivé,
  l'écran disparaît, les données restent, isolées par
  `household_id` (tables préfixées `entretien_maison_`,
  `entretien_vehicule_`, `jardin_`, `appareils_`). Exceptions
  `.gitignore` pour les quatre `__init__.py` dès la création
  (leçon hotfix Pilotage). Archivage distinct de la suppression,
  hors synthèse ; plan inactif = aucune échéance signalée.
- **Plans** : intitulé, élément concerné en texte libre
  (équipement, véhicule, zone de jardin, appareil — aucun
  rattachement forcé aux registres du Lot 5), catégorie fermée
  par domaine, marque/modèle/référence, rythme **intervalle**
  (jours/semaines/mois/années, et/ou kilomètres pour le
  véhicule), **saisonnier** (mois et jour encodés, même date
  chaque année) ou **manuel** (date de départ seule), première
  échéance, coût estimé par fois, prestataire habituel,
  priorité, consignes. Validation sobre : intervalle sans
  nombre, saison sans mois/jour, manuel sans date = refusés
  avec explication.
- **Prochaine échéance calculée, explicable au clic** (bouton
  « Détail » sur chaque plan) : dernière réalisation « faite »
  + intervalle (mois calendaires, jour ramené en fin de mois),
  ou prochaine occurrence de la saison non couverte par la
  dernière réalisation (réaliser dans les 90 jours précédant
  l'occurrence la couvre), ou date de départ si rien n'est
  encore réalisé.
  Sans réalisation ni date de départ, aucune échéance n'est
  inventée : le plan le dit. Une réalisation « partiel/reporté »
  est consignée sans décaler l'échéance. Le seuil kilométrique
  (dernier kilométrage + intervalle km) est affiché sans date
  déduite. Bouton « Fait » : réalisation du jour en un geste,
  échéance recalculée.
- **Historique et coûts** : réalisations datées (résultat
  fait/partiel/reporté, coût, prestataire, kilométrage, durée,
  notes). Synthèse explicable : plans actifs, en retard, sous
  30 jours ; coût réalisé des 12 derniers mois et estimation
  annuelle (coût estimé × occurrences/an selon le rythme, les
  plans sans coût comptent pour 0 — un plancher, dit comme tel).
  Aucun montant n'entre dans le budget (pas de double comptage).
- **Échéances Pilotage** : fournisseurs déclarés, familles
  « entretien_maison », « entretien_vehicule », « jardin »,
  « appareils » (adoption opt-in, alertes et checklist,
  calendrier 60 jours), montant estimé en sortie quand il est
  encodé. **Dédupliquées contre le Lot 5** : une échéance déjà
  portée par Véhicule (fiche, interventions) ou Maison
  (équipements, garanties, entretiens) à la même date pour le
  même objet (jeton commun du libellé) n'est pas répétée.
- **Milow** : répond en lecture seule avec sources quand le
  plugin concerné est actif (plans, retards, prochaines
  échéances, coûts 12 mois ; « plans d'entretien » sans domaine
  résume les plugins actifs) ; plugin inactif, il le dit et
  n'invente rien. Les questions génériques restent au Lot 5.
- **Démo** : plans fictifs des quatre domaines (chaudière
  dédupliquée contre Maison, filtres VMC et hotte en retard,
  révision temps + kilomètres, tonte récurrente, tailles et
  hivernage saisonniers, détartrage), familles adoptées au
  Pilotage — lecture seule, écritures visiblement désactivées
  (seed version 16).
- **Limites assumées** : registres de suivi seulement ; élément
  concerné en texte libre, pas de lien dur vers les fiches du
  Lot 5 (la déduplication Pilotage se fait par date + libellé,
  un libellé très différent peut donc laisser deux échéances) ;
  pas de météo, de conseils de jardinage ni de seuils
  réglementaires inventés ; le kilométrage actuel n'est pas
  suivi ici (fiche Véhicule du Lot 5) ; garanties et manuels
  restent dans Maison / l'inventaire du Foyer réel.

## Plugin Documents (module 0.1.0, registre + fichiers chiffrés)

Registre transversal du foyer et hébergement optionnel de fichiers
**chiffrés au repos** (audit expert §3.8/§5.7/§8.7, temps 1 et 2).
Général pour tous les foyers. La décision de clé, ses options et la
recommandation vivent dans `docs/DOCUMENTS-CHIFFRES.md`.

- **Plugin ou noyau ?** La logique et le chiffrement vivent dans
  `documents_chiffres.py` (fichier racine, ajouté aux lignes `COPY`
  du Dockerfile) ; le plugin, activable par foyer et **désactivé par
  défaut**, porte l'écran intégré (`#module/documents`, famille
  Foyer & patrimoine). Désactivé, l'écran disparaît, registre et
  fichiers chiffrés restent, isolés par `household_id` (tables
  `documents_registre`, `documents_fichiers`, `documents_liens`).
  Exception `.gitignore` pour `plugins/documents/__init__.py` et
  motifs `documents_key` (la clé ne doit jamais entrer au dépôt).
- **Registre** : type fermé (acte, bail, contrat/police, garantie,
  facture, certificat, identité, testament/procuration, manuel,
  photo/plan, courrier, autre), intitulé, référence, lieu de
  conservation papier, résumé, personne informée, dates et
  expiration, visibilité foyer/gestionnaire, archivage distinct de
  l'effacement. **Sans fichier possible** : le papier chez le
  notaire se consigne. Rattachements multiples **validés** vers
  bien, véhicule, équipement, inventaire/garantie, contrat
  Protection, compteur/contrat Énergie, facture/opération, membre,
  registre documents d'un bien (`property_documents`, conservé tel
  quel) et projet ; fiche ensuite supprimée = rattachement signalé,
  document conservé.
- **Fichier chiffré** : AES-256-GCM (`cryptography`, nouvelle
  dépendance `requirements.txt`, roues x86_64/aarch64), clé de
  données par document enveloppée par la clé du foyer, texte
  chiffré en base (la sauvegarde SQLite l'emporte), clé **hors
  base** (environnement `GESTIMENAGE_DOCUMENTS_KEY` ou fichier
  0600 à côté de la base du foyer), jamais au journal ni à
  l'export. Fail-closed : bibliothèque ou clé absente/invalide =
  dépôt et téléchargement refusés, registre consultable, aucune
  régénération silencieuse. Rotation de clé par ré-enveloppement
  (`rotate_kek`, testée) : migration phrase de passe possible sans
  rechiffrer les fichiers.
- **Limites** : 10 Mo/fichier, quota foyer 500 Mo réglable, types
  fermés vérifiés par signature binaire (PDF, JPEG, PNG, WebP,
  texte, DOCX, XLSX, ODT ; SVG/HTML/exécutables refusés), pas
  d'antivirus (dit à l'écran), téléchargement en pièce jointe
  `nosniff`/`no-store`, aucun aperçu en ligne, un fichier par
  document (remplacement versionné).
- **Audit, export, effacement** : création, modification,
  archivage, dépôt, téléchargement, export et effacement au journal
  d'audit du noyau, sans contenu ni clé. Export complet du foyer =
  métadonnées seules (texte chiffré, DEK enveloppée et nonces
  exclus dans `maintenance.py`) ; fichiers en ZIP déchiffré séparé,
  confirmation tapée, journalisé. Effacement définitif tracé ;
  sauvegardes antérieures jusqu'à rotation, dit à l'écran.
- **Échéances Pilotage** : expirations de documents, famille
  « documents » (adoption opt-in).
- **Démo** : métadonnées fictives rattachées aux fiches fictives
  (seed version 17), aucun fichier, aucun téléchargement, aucune
  clé touchée, écritures désactivées et refusées.
- **Limites assumées** : clé et base sur le même volume ne
  protègent pas d'un vol du NAS entier (option phrase de passe
  documentée, non implémentée) ; droits fins par membre (§8.9)
  pas encore là, visibilité foyer/gestionnaire seulement ; pas
  d'OCR, pas de recherche dans le contenu, pas d'historique de
  versions conservé.

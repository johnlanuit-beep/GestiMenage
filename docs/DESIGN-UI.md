# Charte et patterns d’interface — GestiMénage

Document de référence du **design system** de l’application : couleurs, typographie, espacements, thèmes, composants et règles de mise en page. Il décrit la feuille de style telle qu’elle est réellement écrite dans `static/css/app.css`, afin qu’un nouvel écran, une nouvelle modale ou un nouveau badge reste cohérent avec l’existant.

> Document **descriptif et statique** (contrairement à `ANALYSE-FONCTIONNELLE.md`, il n’est pas généré par `tools/generer_analyse.py`). À mettre à jour à la main lorsqu’un composant ou un token change.

---

## Sommaire

1. [Principes directeurs](#1-principes-directeurs)
2. [Fichiers sources](#2-fichiers-sources)
3. [Jetons de design (tokens)](#3-jetons-de-design-tokens)
4. [Typographie](#4-typographie)
5. [Formes, ombres et espacements](#5-formes-ombres-et-espacements)
6. [Mise en page (layout)](#6-mise-en-page-layout)
7. [Composants](#7-composants)
8. [Thème sombre et palettes](#8-thème-sombre-et-palettes)
9. [Adaptation mobile et points de rupture](#9-adaptation-mobile-et-points-de-rupture)
10. [Accessibilité et conventions de rédaction](#10-accessibilité-et-conventions-de-rédaction)
11. [Recettes : ajouter un écran ou un composant](#11-recettes--ajouter-un-écran-ou-un-composant)
12. [Ce qu’il ne faut pas faire](#12-ce-quil-ne-faut-pas-faire)

---

## 1. Principes directeurs

- **Application de bureau dense, lisible, sans distracteur.** Les tailles de police sont volontairement petites (8 à 13 px) et les libellés courts ; l’information est portée par la hiérarchie (kicker en capitales, titre, valeur tabulaire), pas par la couleur seule.
- **Tout est en français**, y compris les libellés techniques affichés (badges, statuts, messages d’erreur, textes d’aide).
- **Aucune bibliothèque d’interface.** Pas de framework CSS, pas de Tailwind, pas de composants JS : du CSS maison, du HTML généré par chaînes de caractères dans `static/js/app.js`, et des éléments natifs (`<dialog>`, `<select>`, `<input type="date">`).
- **Couleurs sémantiques stables** : vert = recette / accent / positif, corail = dépense / erreur / alerte, bleu = transfert / épargne / information, or (ambre) = avertissement.
- **Montants toujours tabulaires** (`font-variant-numeric: tabular-nums`) et alignés à droite (`.align-right`), pour que les colonnes de chiffres restent alignées.
- **Deux thèmes (clair / sombre) et six palettes** (Émeraude, Rose poudré, Lavande, Ambre, Océan, personnalisée), choisis dans *Paramètres* et mémorisés dans le navigateur.
- **Sobre en mouvement** : deux animations seulement (`enter` à l’affichage d’une vue, `monthLineDraw` pour la sparkline), désactivées par `prefers-reduced-motion`.
- **Aucune image bitmap** : l’iconographie repose sur des SVG au trait (`stroke: currentColor`, 1,75 px) et quelques glyphes Unicode (⇄, ↗, ↘, 🔑, 🚗, 🏦, 🏠, ↻, ×…), plus `Leaflet` pour la carte du bien immobilier.

---

## 2. Fichiers sources

| Fichier | Rôle |
| --- | --- |
| `static/css/app.css` | **Feuille de style unique** (≈ 190 ko, ~1 750 règles) : variables, thème sombre, palettes, composants écran par écran, puis surcharges `html[data-theme="dark"] …`. |
| `static/js/palette.js` | Calcule et injecte la **palette personnalisée** (décalage de teinte HSL appliqué aux tokens lus dans la feuille chargée). Expose `window.GestiPalette`. |
| `static/js/app.js` | Rendu dynamique : gabarits HTML dans des chaînes (`renderTransactions`, `loanCardHtml`, etc.), gestion des thèmes/palettes, toasts, ouverture des `<dialog>`. |
| `templates/index.html` | Coquille de l’application (barre latérale, barre supérieure, 8 vues `.view`) et les **14 `<dialog class="modal">`**. |
| `templates/login.html` | Écran de connexion **autonome** : CSS inline, mêmes couleurs et mêmes polices que le reste (tokens locaux `--green`, `--ink`, `--paper`…). |

Ordre de chargement dans `index.html` :

1. script inline qui applique `data-theme="dark"` **avant** la feuille de style (évite le flash blanc) ;
2. `app.css` (qui commence par `@import` les polices Google) ;
3. `palette.js` (synchrone, applique `data-palette` et la palette personnalisée avant le premier rendu) ;
4. `app.js` en fin de page.

---

## 3. Jetons de design (tokens)

### 3.1 Deux familles de tokens de couleur

Les couleurs ne sont jamais écrites « en dur » dans un composant : elles passent par des variables nommées d’après leur valeur hexadécimale.

| Famille | Exemple | Signification |
| --- | --- | --- |
| `--l-<hex>` | `--l-14856b: #14856b` | Couleur du **thème clair** ; le suffixe est le code hexadécimal sans `#`. |
| `--d-<hex>` | `--d-14856b: #14856b` | Couleur équivalente du **thème sombre**. |
| `--lrgb-r-g-b` | `--lrgb-20-133-107: 20 133 107` | Même couleur en canaux, pour `rgba(var(--lrgb-…), .14)`. |
| `--drgb-r-g-b` | `--drgb-79-199-156: 79 199 156` | Équivalent sombre. |

- 236 tokens `--l-…`, 30 tokens `--d-…`, 14 `--lrgb-…`.
- Un composant écrit `color: var(--l-34513d)` ; **le thème sombre ne redéfinit pas ce token**, il fournit une règle dédiée (`html[data-theme="dark"] .mon-composant { … }`, 563 règles de ce type). C’est le point à connaître avant d’ajouter un composant (voir §8.3).

### 3.2 Tokens sémantiques

Déclarés sur `:root` (thème clair) et redéfinis sur `html[data-theme="dark"]`.

| Token | Clair | Sombre | Usage |
| --- | --- | --- | --- |
| `--ink` | `#243330` | `#e7f0eb` | Texte principal |
| `--muted` | `#75817d` | `#9aada4` | Texte secondaire, aides |
| `--line` | `#e7ece9` | `#2a3b34` | Bordures, séparateurs |
| `--paper` | `#ffffff` | `#15201c` | Surfaces (panneaux, cartes, modales) |
| `--canvas` | `#f3f6f4` | `#0d1412` | Fond de page |
| `--forest` | `#18332e` | `#0b1a16` | Barre latérale |
| `--forest-soft` | `#24463e` | `#152c25` | Nuance de la barre latérale |
| `--green` | `#14856b` | `#14856b` | Accent (bouton principal, liens, actif) |
| `--green-soft` | `#e9f5ef` | `#15352a` | Fond d’accent |
| `--blue` / `--blue-soft` | `#4b78cf` / `#edf2fc` | `#82a9ec` / `#16273f` | Transfert, épargne, information |
| `--coral` / `--coral-soft` | `#df725f` / `#fcf0ed` | `#f2937f` / `#3a1f1a` | Dépense, erreur, alerte |
| `--gold` | `#bd8b39` | `#e0b25c` | Avertissement (or) |
| `--gold-soft` | — | `#3a2e16` | Avertissement (sombre) |
| `--purple-soft` | — | `#241d33` | Nuance violette (sombre) |
| `--surface` / `--surface-2` | — | `#15201c` / `#1b2823` | Dégradés de cartes (sombre) |
| `--input` | — | `#101a16` | Fond des champs (sombre) |
| `--shadow` | `0 7px 26px rgba(27,52,45,.045)` | `0 7px 26px rgba(0,0,0,.38)` | Ombre des panneaux |
| `--round` | `10px` | `10px` | Rayon des panneaux et cartes |

### 3.3 Couleurs fonctionnelles des montants et des types

| Classe | Couleur | Sens |
| --- | --- | --- |
| `.amount.income` | `#25825f` | Recette (affichée `+…`) |
| `.amount.expense` | `#c96d58` | Dépense (affichée `−…`) |
| `.amount.transfer` | `#3b6ea5` | Transfert interne (sans signe) |
| `.transaction-type-icon.transfer` | fond `#e8f1fb`, texte `#3b6ea5` | Pictogramme ⇄ |
| `.property-stat strong.positive` | `#23805f` | Solde positif |
| `.property-stat strong.negative` | `#c96b56` | Solde négatif |
| `.property-stat strong.neutral` | `#56729f` | Solde neutre |

---

## 4. Typographie

### 4.1 Polices

| Police | Graisses chargées | Usage |
| --- | --- | --- |
| **DM Sans** | 400, 500, 600, 700 | Texte courant, contrôles, formulaires, navigation |
| **Manrope** | 400, 500, 600, 700, 800 | Titres (`h1`, titres de panneau, titres de carte), **chiffres clés** (KPI, totaux, soldes) |

Chargées via Google Fonts (`<link>` dans `index.html`, `@import` en tête de `app.css`), avec repli `'Segoe UI', sans-serif`.
Le `body` ne fixe pas de taille de police : **tout texte doit recevoir sa taille par une classe** ; un texte sans classe hérite du 16 px du navigateur et détonne immédiatement.

### 4.2 Échelle réellement utilisée

| Rôle | Taille | Poids | Interlettrage |
| --- | --- | --- | --- |
| Badge de panneau (`.panel-badge`) | 7 px | 700 | 0,6 px (capitales) |
| Badges compacts (transfert, mois suivant, à valider, statut) | 7,5 px | 700–800 | 0,03–0,04 em (capitales) |
| En-tête de tableau (`thead th`) | 8 px | 700 | 0,7 px (capitales) |
| Libellé de KPI (`.kpi-label`), étiquettes de carte | 8 px | 700 | 0,7–0,9 px (capitales) |
| Tags, pastilles, chips (`.category-tag`, `.property-tag`, `.rental-tag`…) | 8 px | 600–700 | — |
| Aides de champ (`.field-help`), textes de panneau | 8 px | 500 | — |
| Libellés de champ (`.field`), eyebrow / kicker | 9 px | 700 | 1,15 px (kicker) |
| Cellules `tbody td`, champs, sélecteurs | 10 px | 400–500 | — |
| Boutons | 11 px (9 px sur mobile) | 700 | — |
| Titres de panneau (`.panel-heading h2`) | 13–15 px | 750 | — |
| Titre de carte (`.rental-card-title strong`) | 15 px | 800 | — |
| Titre de modale (`.modal-head h2`) | 17 px | 800 | — |
| Titre de page (`.page-heading h1`) | 26 px (22 px ≤ 760 px) | 800 | — |
| Montants clés (`.kpi-value`, `.rental-stat strong`, `.loan-stat strong`) | 20–25 px | 800 | — |

**Règle des capitales** : les kickers, en-têtes de tableaux et badges « techniques » sont écrits en majuscules dans le HTML (ou `text-transform: uppercase`) avec un interlettrage explicite. Ne jamais mettre un libellé de longueur courante en capitales.

**Chiffres** : ajouter `font-variant-numeric: tabular-nums` (déjà présent sur `.amount`, `.kpi-value`, `.property-stat strong`, `.rental-stat strong`, `.loan-stat strong`, `.month-metric strong`, `.finance-totals strong`…). Format monétaire produit par `money()` dans `app.js` (espace insécable + `€`), format vide `—`.

---

## 5. Formes, ombres et espacements

### 5.1 Rayons

| Rayon | Usage |
| --- | --- |
| `5px` | Tags, pastilles de panneau, lignes de formulaire compactes |
| `6px` | Champs (`input`, `select`, `textarea`), `.search-field`, filtres |
| `7px` | Boutons, `.icon-button`, `.segmented`, `.small-add`, `.rental-tab`, pastilles d’action |
| `8px` | Entrées de navigation, bannière d’insight, toast, encart `.privacy-note` |
| `10px` | Panneaux et cartes (`var(--round)`), options (`.theme-option`, `.palette-option`, `.category-group`, `.rental-stat`) |
| `12px` | Modales, cartes de bien/emprunt, `.form-section`, `.empty-glyph` |
| `16px` | `.empty-illustration` |
| `999px` | Chips et pastilles (`.property-member-chip`, `.category-chip`, `.pay-badge`, `.loan-badge`, `.recurring-auto-badge`, `.next-month-badge`, `.finance-status`, `.switch`) |

### 5.2 Ombres

- **Panneaux et cartes** : `var(--shadow)` = `0 7px 26px rgba(27,52,45,.045)` (clair), `0 7px 26px rgba(0,0,0,.38)` (sombre).
- **Modale** : `0 24px 80px rgba(22,45,36,.24)` ; voile `rgba(17,35,29,.46)` + `backdrop-filter: blur(3px)`.
- **Toast** : `0 9px 30px rgba(30,57,43,.16)`.
- **Bouton principal** : `0 3px 8px rgba(20,133,107,.14)`.
- **Élément actif de navigation** : `0 3px 8px rgba(0,0,0,.08)` ; option sélectionnée : anneau `0 0 0 2px` en vert translucide.

### 5.3 Espacements directeurs

| Contexte | Valeur |
| --- | --- |
| Contenu de page (`.page-content`) | `34px 38px 28px` (25 px ≤ 1100, 24/15 px ≤ 760, 11 px ≤ 410) |
| Panneau | Padding porté par la variante (`.settings-panel`, `.trend-panel`, `.property-finance` : ~`16–19px / 18–21px`) |
| Modale | En-tête `19px 22px 15px`, corps `17px 22px 7px`, pied `12px 22px 17px` (15 px latéraux ≤ 410) |
| Grille de formulaire (`.form-grid`) | 2 colonnes, `gap: 12px` (8 px ≤ 410) |
| Champ (`.field`) | `gap: 6px`, `margin-bottom: 12px`, hauteur d’entrée 36 px |
| Grille de KPI (`.kpi-grid`) | 3 colonnes, `gap: 15px` (10 px ≤ 1100, 1 colonne ≤ 760) |
| Écart entre panneaux | 15–16 px |
| Marge sous l’en-tête de page (`.page-heading`) | 23 px |

---

## 6. Mise en page (layout)

### 6.1 Coquille

```text
.app-shell
├── aside.sidebar#sidebar           (fixe, 250 px, fond --forest)
│   ├── a.brand  →  .brand-mark + .brand-name (gesti|ménage + « LE BUDGET DU FOYER »)
│   ├── .nav-caption                « ESPACE FOYER »
│   ├── nav.main-nav
│   │   ├── button.nav-item[data-view]  ×10  (.nav-icon + libellé + éventuel .nav-badge)
│   │   ├── .nav-separator           trait de séparation (entre Emprunts et Projets)
│   │   └── [data-option]            sections facultatives (emprunts, projets, voyages) : masquables via Paramètres
│   └── .sidebar-bottom
│       ├── .sidebar-account (.sidebar-account-avatar, -text, .sidebar-logout)
│       ├── .privacy-note
│       └── .sidebar-version
└── main.main-area                  (margin-left: 250px)
    ├── header.topbar               (sticky, 70 px, voile blanc + blur 12 px)
    │   ├── button.mobile-menu      (visible ≤ 760 px)
    │   ├── .breadcrumb             « Mon foyer / Titre de la vue »
    │   └── .top-actions            .year-picker · .button-quiet (Importer) · .button-primary (Ajouter)
    └── .page-content               (max-width 1450 px, centré)
        ├── section.view#view-overview      (.active pour la vue affichée)
        ├── section.view#view-transactions
        ├── … 10 vues : overview, transactions, recurring, household, patrimoine, locations, emprunts, projets, voyages, parametres
        └── .page-footer
```

- `.view` est `display: none` ; `.view.active` est `display: block` avec `animation: enter .28s ease both`.
- Les modales sont des `<dialog class="modal">` placées **hors** de `.page-shell`, en fin de `<body>`.
- La barre latérale porte le bloc `.nav-badge` (compteur d’alertes de locations, masqué par `[hidden]`).
- Un trait `.nav-separator` (`height: 1px`, marge `5px 12px`, filet blanc translucide) sépare le groupe **Emprunts** du groupe **Projets** / **Voyages**.
- Une section facultative désactivée porte `hidden` sur son `.nav-item[data-option]` : la règle `.nav-item[hidden],.nav-separator[hidden]{display:none}` est indispensable, car `.nav-item` impose `display:flex` (qui l’emporterait sur le style navigateur).

### 6.2 En-tête d’une vue

```html
<div class="page-heading">
  <div>
    <p class="eyebrow">PATRIMOINE</p>            <!-- ou .section-kicker dans un panneau -->
    <h1>Vue d’ensemble</h1>
    <p class="page-subtitle">…</p>
  </div>
  <div class="heading-aside"><span class="live-dot"></span><span id="operationCount">…</span></div>
</div>
```

- `.eyebrow` / `.section-kicker` : capitales, 9 px, gris `#81908a`, `letter-spacing: 1.15px`.
- `h1` : Manrope 800, 26 px (22 px sur mobile).
- `.page-subtitle` : 12 px, gris `#84908b`.
- `.heading-aside` : petit texte 10 px + `.live-dot` (pastille verte à halo `0 0 0 3px`).

### 6.3 Disposition interne des écrans

| Écran | Structure |
| --- | --- |
| Vue d’ensemble | `.month-summary` (dégradé `#fff → #f1f8f3`, bandeau de mois) → `.kpi-grid` (3 KPI) → `.insight-banner` → `.trend-panel` → `.lower-grid` (2 colonnes : répartitions + activité récente) |
| Opérations | `.panel.operations-panel` : `.tx-toolbar` (mode simple/groupé) → `.filters` (recherche, mois, type, catégorie, origine) → `.table-wrap > table` → `.table-foot` |
| Mon ménage | `.household-panel` (membres) + `.savings-panel` (comptes, onglets `.savings-tabs`, filtres `.savings-type-chip`, liste `.savings-item`) |
| Patrimoine | `.property-residence` (bien de vie) → `.property-summary` → `.property-grid` (2 colonnes) |
| Locations | `.rental-summary` (`.rental-stat`), `.rental-toolbar`, `.rental-cards` (`.rental-card`), onglets `.rental-tabs` |
| Emprunts | `.loan-summary` (`.loan-stat`), `.rental-cards` (`.rental-card`), onglet « Échéancier » |
| Paramètres | `.settings-grid` sur 2 colonnes avec zones nommées : `theme`, `palette`, `pivot`, `categories`, `email`, `auth` (1 colonne avec `grid-template-areas` réordonnées ≤ 900 px) |

---

## 7. Composants

### 7.1 Panneau

```html
<section class="panel settings-panel">
  <div class="panel-heading">
    <div>
      <div class="section-kicker">MODÈLES ENREGISTRÉS</div>
      <h2>Mes opérations récurrentes</h2>
    </div>
    <span class="panel-badge" id="recurringCount">0 MODÈLE</span>
  </div>
  …
</section>
```

- `.panel` : bordure `var(--l-e8edea)`, rayon `var(--round)`, fond `--paper`, ombre `--shadow`, **sans padding** (chaque panneau nommé ajoute le sien : `.settings-panel{padding:18px 20px}`, `.trend-panel{padding:19px 21px 13px}`, `.recent-panel .table-wrap{margin-top:14px}`…).
- `.panel-heading` : flex, `justify-content: space-between`, `gap: 14px` ; titre `h2` Manrope 15 px / 750 ; sur petit écran 13 px.
- `.panel-badge` : pastille grise `7 px`, capitales, `letter-spacing: .6px` (ex. « ANNUEL », « 0 COMPTE », « RÉSIDENCE PRINCIPALE »).
- Variantes contextuelles : `.property-residence` (bordure et dégradé verts), `.month-summary` (dégradé), `.operations-panel{overflow:hidden}`.

### 7.2 Cartes de statistique (KPI)

```html
<div class="kpi-grid">
  <article class="kpi-card income-card">
    <div class="kpi-top">
      <span class="kpi-label">RECETTES</span>
      <span class="kpi-icon income-icon"><svg …></svg></span>
    </div>
    <strong class="kpi-value" id="incomeTotal">0 €</strong>
    <div class="kpi-foot"><span class="kpi-dot"></span><span id="incomeKpiFoot">…</span></div>
  </article>
  …
</div>
```

- `.kpi-grid` : 3 colonnes ; 1 colonne ≤ 760 px.
- `.kpi-card` : `min-height: 134px`, padding `17px 19px 15px`, rayon `--round`, ombre.
- `.kpi-icon` : carré 31 px, rayon 9 px ; variantes `.income-icon` (vert), `.expense-icon` (corail), `.balance-icon` (bleu).
- `.kpi-value` : Manrope 800, 25 px (21 px sur mobile), tabulaire.

Autres cartes de chiffres, même principe (label 8 px en capitales → valeur Manrope 800 → sous-texte 9 px) : `.property-stat`, `.rental-stat`, `.loan-stat` (variante `.alert` : valeur corail), `.month-metric`.

### 7.3 Boutons et actions

```html
<button class="button button-primary"><span class="plus">+</span><span>Ajouter</span></button>
<button class="button button-quiet"><svg …></svg><span>Importer Excel</span></button>
<button class="icon-button" data-close aria-label="Fermer">×</button>
<button class="text-action">Tout afficher <span>→</span></button>
```

| Classe | Aspect | Usage |
| --- | --- | --- |
| `.button` | `min-height: 36px`, padding `0 13px`, rayon 7 px, 11 px / 700, `gap: 8px`, `translateY(1px)` au clic | Base commune |
| `.button-primary` | fond `--green`, texte blanc, ombre verte | Action principale d’une vue ou d’une modale |
| `.button-quiet` | bordure `--line`, fond blanc, texte `#5d6b65` | Action secondaire (Importer, Annuler) |
| `.button-outline` | bordure `var(--l-dbe5df)`, texte vert foncé | Action tertiaire |
| `.icon-button` | 29 × 29 px, fond `--l-f3f6f4`, glyphe 20 px | Fermer, supprimer, éditer dans une liste |
| `.text-action` | sans bordure ni fond, 10 px / 600, couleur `#528373` | Lien d’action discret (ex. « Tout afficher ») |
| `.small-add` | 9 px, bordure verte, rayon 5 px | « + Ajouter » dans un bloc compact |
| `.row-sync` | 27 × 27 px, glyphe 15 px, fond transparent → `--green-soft` au survol, `opacity .28` désactivé | Synchroniser le solde d’un compte |
| `.plus` | 19 px, poids 400 | Signe `+` du bouton Ajouter |

Mobile ≤ 760 px : `.button` passe à `min-height: 33px`, padding `0 9px`, 9 px ; le texte des `.button-quiet` (dans la barre supérieure) est masqué (`span{display:none}`).

> À noter : `button-primary-soft` est employé une fois dans la vue Patrimoine (« Estimer le marché ») mais n’a **aucune règle CSS** : il rend comme un `.button` de base. Ne pas s’appuyer dessus en attendant de lui donner un style (fond `--green-soft`, texte vert foncé, par exemple).

### 7.4 Formulaires

```html
<div class="form-grid">
  <label class="field field-wide"><span>Libellé</span>
    <input name="label" maxlength="160" placeholder="Ex. Facture d’électricité" required>
  </label>
  <label class="field"><span>Montant</span>
    <div class="amount-input"><input name="amount" type="number" step="0.01" required><b>€</b></div>
  </label>
  <label class="field"><span>Date</span>
    <input name="date" type="date" required>
    <small class="field-help">Une date future est acceptée…</small>
  </label>
</div>
```

| Élément | Style |
| --- | --- |
| `.form-grid` | Grille 2 colonnes, `gap: 12px` ; `.field-wide` occupe les 2 colonnes (`grid-column: 1/-1`) |
| `.field` | Grille `label` + contrôle, `gap: 6px`, libellé 9 px / 700 gris `#6f7d75` |
| `.field input, .field select, .field textarea` | 100 %, `min-height: 36px`, padding `8px 10px`, bordure `var(--l-e2e9e4)`, rayon 6 px, 10 px ; `:focus` → bordure `var(--l-81b39a)` + anneau `0 0 0 3px rgba(63,143,98,.1)` |
| `.field-help` | 8 px, gris `#98a39d`, sous le contrôle |
| `.amount-input` | Enveloppe relative ; `<b>€</b>` positionné à droite (10 px, gris), l’entrée réserve 30 px à droite |
| `.form-hint` | Texte d’aide de section, 11 px, `#6d7d74`, interligne 1,4 |
| `.form-error` | 9 px, `#c45f51`, `min-height: 16px` (réserve la place pour éviter les sauts) |
| `.form-section` | Bloc encadré (bordure `#e6eeea`, rayon 12 px, fond `#f9fcfb`, padding 14 px) ; `.form-section-head` = titre + sous-titre empilés |
| `.segmented` | Barre segmentée : fond `#f0f4f1`, rayon 7 px, padding 3 px ; bouton 31 px, rayon 5 px ; `.selected` = fond blanc + ombre |
| `.checkbox-field` / `.switch` | Interrupteur 32 × 18 px, piste `#dfe7e2`, pastille blanche 14 px, piste `#3d9b74` coché, `transform: translateX(14px)` ; l’`input` réel est invisible et couvre la ligne (`opacity: 0`) ; `:focus-visible` → halo |
| `.search-field` | Barre de recherche 34 px, loupe SVG à gauche, `max-width: 380px` |
| `.month-picker` / `.year-picker` | Libellé capitales 8 px + `<select>` ; le sélecteur d’année de la barre supérieure est un `<label class="year-picker">` avec chevron SVG en absolu |

Options sélectionnables (pseudo-radio) : `.owner-option`, `.equip-option`, `.operations-account` — carte cliquable avec état `.selected` (bordure `#3d9470`, fond vert pâle, anneau intérieur).
Filtres de tableau : `.filters > select` (34 px, `min-width: 126px`, rayon 6 px).

### 7.5 Modales

```html
<dialog class="modal modal-narrow" id="memberModal">
  <form id="memberForm" method="dialog">
    <div class="modal-head">
      <div><span class="section-kicker">COMPOSITION DU FOYER</span><h2>Nouveau membre</h2></div>
      <button type="button" class="icon-button" data-close aria-label="Fermer">×</button>
    </div>
    <div class="modal-body"> … champs … </div>
    <div class="modal-foot">
      <button type="button" class="button button-quiet" data-close>Annuler</button>
      <button type="submit" class="button button-primary">Enregistrer</button>
    </div>
  </form>
</dialog>
```

- Élément natif `<dialog>` : ouverture/fermeture par `showModal()` / `close()`, voile `.modal::backdrop` (`rgba(17,35,29,.46)` + flou 3 px).
- Largeurs : `.modal` **550 px**, `.modal-narrow` **460 px** (confirmations, formulaires courts), `.import-modal` **600 px**, `.modal-wide` **760 px** (bien, location, emprunt, échéancier, courrier). Toutes bornées par `calc(100vw - 28px)` ; ≤ 640 px, `.modal-wide` prend `calc(100vw - 20px)`.
- Structure imposée : `.modal-head` (kicker + `h2` 17 px + croix) / `.modal-body` (défilement, `padding-bottom: 7px`) / `.modal-foot` (boutons alignés à droite, Annuler en `.button-quiet` puis action en `.button-primary`).
- Le pied est **fixe en bas** : le `form` est un flex column limité à `calc(100dvh - 28px)`, seul le corps défile.
- À l’intérieur, utiliser `.segmented` pour un choix de type (Dépense / Recette / ⇄ Transfert), `.form-section` pour regrouper, `.form-grid` pour les champs.

### 7.6 Tableaux et listes d’opérations

```html
<div class="table-wrap">
  <table>
    <thead><tr><th>Libellé</th><th>Catégorie</th><th>Date</th><th class="align-right">Montant</th></tr></thead>
    <tbody id="transactionRows">
      <tr class="tx-pending-row">
        <td><span class="transaction-label"><i class="transaction-type-icon expense">↘</i>Loyer<span class="recurring-pending-badge">À valider</span></span></td>
        <td><span class="category-tag">Logement</span></td>
        <td>23/12/2026</td>
        <td class="align-right"><span class="amount expense">−850,00 €</span></td>
      </tr>
    </tbody>
  </table>
</div>
```

| Élément | Style |
| --- | --- |
| `table` | `width: 100%`, `border-collapse: collapse`, `white-space: nowrap` |
| `thead th` | 32 px de haut, bordure basse `#edf0ee`, 8 px / 700, capitales, `letter-spacing: .7px`, `#97a19c` |
| `tbody td` | 47 px de haut, bordure basse `#f0f3f1`, 10 px, `#62706a` |
| `.table-wrap` | Défilement horizontal (`overflow-x: auto`) ; les tableaux denses ont un `min-width` (ex. `.operations-panel table{min-width:680px}`) |
| `.align-right` | Alignement à droite (montants) |
| `.transaction-label` | Flex `gap: 10px`, 600, `#33453e` |
| `.transaction-type-icon` | 27 × 27 px, rayon 8 px, glyphe 11 px ; `.income` vert, `.expense` corail, `.transfer` bleu |
| `.category-tag` | Pastille grise 8 px, `max-width: 160px`, ellipse |
| `.table-foot` | Pied de tableau 9 px, `#98a29d` (« 12 opérations ») |
| `.tx-toolbar` | Barre d’outils du tableau (fond `#fbfdfc`, bordures) : `.tx-mode` (bascule simple / groupé) |
| `.tx-group-section` | Bandeau de section (RECETTES / DÉPENSES / TRANSFERTS INTERNES / À VALIDER) : fond `#f4f8f5`, libellé 9 px / 800 en capitales, total poussé à droite |
| `.tx-group-row` | Ligne de groupe repliable (cliquable, `tabindex="0"`, `role="button"`), fond `#f3f9f5` quand `.open` |
| `.tx-group-detail` | Ligne de détail d’un groupe, fond `#fafcfb`, retrait de 34 px |
| `.tx-transfer-row` | Ligne de transfert : fond bleuté `#f8fbfe` (survol `#f1f7fd`) |
| `.tx-pending-row` | Ligne en attente : fond ambré translucide `rgba(245,191,89,.09)` |
| `.empty-table` | État vide **dans** un tableau : 195 px de haut, icône centrée, `strong` 12 px, texte 10 px, bouton d’action |

### 7.7 Badges et étiquettes

Tous les badges partagent : `display: inline-flex`, petites tailles (7–8,5 px), poids 700–800, rayon 5 px à 999 px, **sans bordure** (sauf exception), fonds pastel + texte foncé de la même teinte.

| Classe | Texte type | Couleur de fond / texte |
| --- | --- | --- |
| `.panel-badge` | ANNUEL, 3 COMPTES | `#f1f5f2` / `#8a9991` |
| `.nav-badge` | 2 | `#df725f` / blanc, pastille dans la barre latérale |
| `.category-tag` | Logement | `#f1f5f2` / `#6e7c75` |
| `.tx-transfer-badge` | Transfert interne | `#e8f1fb` / `#3b6ea5` |
| `.next-month-badge` | → mois suivant | `#e3edfb` / `#285b9a` |
| `.recurring-pending-badge` | À valider | ambre : `#fff3dc` / `#9a6415` (sombre : `rgba(245,191,89,.18)` / `#f0c677`) |
| `.recurring-auto-badge` | AUTO / MANUEL / UNIQUE | `#e6f4ec` / `#26795a`, `.manual` gris |
| `.relationship-tag` | Conjoint, Enfant | `#eef4fb` / `#5679ad` |
| `.dependent-badge` | À charge | `#fbf1e2` / `#9a7135` |
| `.savings-type-badge` (+ `.savings`, `.courant`, `.titres`, `.gestion`, `.crypto`, `.special`) | Épargne, Courant… | Une teinte par type (vert, bleu, violet, ambre…) |
| `.property-tag.type` / `.origin.purchase|inheritance` / `.state.excellent|good|refresh|renovate|works|other` | Appartement, Achat… | Une teinte par valeur |
| `.finance-status.active` / `.ended` | En cours / Terminé | `#e3f4ec` / `#1f7a56` ; gris `#eef1ef` / `#7c8b83` |
| `.index-status.ok` / `.due` | Indexation à jour / à appliquer | vert / ambre `#fdf3dd` / `#8a6a1c` |
| `.pay-badge.paid|partial|unpaid|upcoming` | Payé, Partiel, Impayé, À venir | vert / ambre / corail / gris |
| `.loan-badge.active|pending|settled` | En cours, À valider, Remboursé | vert / anneau intérieur / gris |
| `.rental-tag` | Maison, Bail, AIS… | `#f1f5f2` / `--muted` |
| `.category-chip` (+ `.custom`) | Nature d’opération | `--canvas` / bordure `--line` ; `.custom` = bordure et fond verts |
| `.category-chip-tag` | AJOUTÉE | vert, 7,5 px, capitales |
| `.category-chip-remove` | × | cercle 16 px transparent → fond corail pâle au survol |

Chaque badge est **un composant autonome** : ne pas en fabriquer un avec des styles en ligne, réutiliser la classe existante ou en créer une sur le même modèle (fond pastel, texte foncé, taille 7,5–8 px).

### 7.8 Cartes, listes et groupes

- **Carte d’objet** (location, emprunt) :

```html
<article class="rental-card">
  <div class="rental-card-title">
    <span class="rental-card-icon">🚗</span>
    <div>
      <strong>Renting voiture</strong>
      <small>48 mois · 4,5 % · 12 000 €</small>
      <div class="rental-card-tags">
        <span class="rental-tag loan-tag-renting">Renting financier</span>
        <span class="rental-tag">Voiture</span>
      </div>
    </div>
  </div>
  <span class="loan-badge active">En cours</span>
  …
</article>
```

  `.rental-card` : rayon 12 px, padding `18px 20px` (14 px ≤ 600), ombre, `.rental-card-icon` = carré 36 px rayon 10 px fond vert pâle, `.rental-card-tags` = flex `gap: 5px` enroulé.
- **Liste d’épargne** : `.savings-item` en grille `16px 34px 1fr auto auto` (poignée de tri, icône, texte, montant, actions), `min-height: 70px`, séparateurs `#eff3f0` ; état de glisser-déposer `.dragging`, `.drag-over-top`, `.drag-over-bottom`.
- **Liste de membres** : `.member-list` (padding `4px 18px`), `.member-avatar` rond 31–34 px Manrope 800 fond `#eaf4ed`, `.member-title` (`strong` + tags), `.member-actions`.
- **Gestion des natures** : `.category-manager` (grille `gap: 12px`) > `.category-group` (carte encadrée) > `.category-group-head` + `.category-chip-list`.

### 7.9 États vides

```html
<div class="empty-state">
  <div class="empty-illustration">↻</div>
  <strong>Pas encore de récurrence</strong>
  <span>Ajoutez votre salaire, un loyer ou une facture habituelle.</span>
  <button class="button button-primary">Créer une récurrence</button>
</div>
```

- `.empty-state` : 260 px minimum, colonne centrée, `gap: 9px`, titre 13 px, texte 10 px, bouton d’action.
- `.empty-illustration` : 53 × 53 px, rayon 16 px, glyphe 28 px vert.
- `.empty-glyph` : variante compacte 38 × 38 px, rayon 12 px, glyphe 22 px (utilisée aussi pour les icônes de tuiles).
- `.empty-table` : variante intégrée dans un `.table-wrap`.

### 7.10 Notifications, retours et états

| Composant | Comportement |
| --- | --- |
| `.toast` (`#toast` dans `app.js`) | Fixé en bas à droite (`right: 25px; bottom: 22px`, `z-index: 50`), fond blanc, bordure verte pâle, texte `#3e614d`, 10 px, 11–15 px de padding ; `.show` = visible (opacité 1, `translateY(0)`) ; `.error` = bordure `#efdad5`, texte `#b65e50`. Affiché ~3,3 s (`setTimeout` 3300 ms). |
| `.insight-banner` | Bandeau ambre `#fffaf0` / bordure `#e9dfc8` / texte `#725c35`, icône + titre + détail + bouton de fermeture (`×`). Encart non bloquant au-dessus des KPI. |
| `.form-error` | Message d’erreur sous un formulaire (corail), place réservée. |
| `.settings-status` / `.rental-toolbar-note` | Texte d’état secondaire 9,5 px, `--muted`. |
| `[hidden]` | Les éléments masqués logiquement utilisent l’attribut `hidden` (ex. `.nav-badge[hidden]{display:none!important}`). |

### 7.11 Sélecteurs et filtres

- `.segmented` / `.tx-mode` / `.rental-tabs` : barre segmentée à boutons (le choix actif porte `.selected` — `.rental-tab` a son style propre).
- `.savings-type-chip`, `.property-member-chip` : pastilles-filtres (rayon 999 px ou 7 px) avec compteur `<i>` ; état `.active` = bordure `#3d9470`, fond `#e9f5ee`, texte `#236b4f`.
- `.palette-option`, `.theme-option` : cartes-options avec aperçu (`.palette-swatches`, `.theme-swatch`), `aria-pressed` ; état `.active` = bordure `--green` + fond `--green-soft`.
- `.filters` : barre de filtres d’un tableau (recherche + `<select>`), qui s’enroule ≤ 760 px.

### 7.12 Graphiques

- **Barres annuelles** `.trend-chart` : `display: grid` sur 12 colonnes, hauteur 180 px (150 px ≤ 760), lignes de fond par `repeating-linear-gradient` (1 px toutes les 45 px), légende `.chart-legend` (`.legend-income` / `.legend-expense`).
- **Anneau de répartition** `.donut-layout` : `grid-template-columns: 116px 1fr`, SVG + légende cliquable (`.breakdown-panel`).
- **Sparkline du mois** `.month-sparkline` : SVG dont le tracé est animé par `@keyframes monthLineDraw`.
- **Carte du bien** : `Leaflet` (feuille et script chargés depuis unpkg), conteneur `.property-map` (190 px ≤ 640 px).

### 7.13 Ligne sociale, chronologie et assistant de calcul

Composants de la **situation sociale** d’un membre (fiche « Mon ménage »).

- **Badge de statut social** `.social-badge` + variante de teinte : `.work` (vert), `.indep` / `.public` (bleus), `.retired` / `.jobless` (ambre), `.study` (violet), `.health` (corail), `.other` (gris). Rayon 999 px, 8 px / 700, comme les autres badges de statut.
- **Ligne sociale** `.member-social` : conteneur `flex-wrap` sous `.member-meta`, avec `.member-social-context` (employeur · fonction · régime · secteur), `.member-social-since` (ancienneté), `.member-social-goal` (objectif d’études, en violet italique) et une seconde ligne `.member-social-payline` contenant les montants (`.member-social-pay` avec `strong` en Manrope tabulaire), les primes (`.member-social-extras`), l’évolution de carrière (`.member-social-career`) et la **pastille de comparaison** `.social-compare` : `.below` (ambre, < 85 % de la médiane), `.near` (vert, 85–115 %), `.above` (bleu, > 115 %).
- **Synthèse du ménage** `.household-social-summary` : encart dégradé au-dessus de la liste des membres (titre en capitales 8 px, chiffres Manrope 12 px, note 8,5 px). Même dégradé que `.month-summary`, surcharge sombre par token (`--surface`, `--surface-2`).
- **Chronologie du parcours** `.social-events` > `.social-event` : grille `76px minmax(0,1fr) auto auto` (date, corps, salaire, actions). Le corps `.social-event-body` empile l’intitulé (`strong` 10 px), une pastille de type `.social-event-kind` (7,5 px capitales) et un sous-texte 8,5 px. La ligne de la situation actuelle porte `.social-event-current` (bordure verte pâle). Le formulaire d’ajout est un `.social-event-form` encadré, inséré dans le flux (pas de `<form>` imbriqué). En dessous de 600 px, la grille passe sur deux colonnes avec `grid-template-areas`.
- **Assistant brut ↔ net** : `.segmented` pour le sens de la conversion, `.member-payroll-result` (bloc pointillé, `strong` en Manrope 11 px, deux `small` : cotisations et modèle) et deux boutons (`.button-quiet` Calculer, `.button-primary-soft` Reporter). Les `.button-primary-soft` (aussi utilisés pour l’estimation immobilière) ont désormais un style : fond `--green-soft`, bordure verte pâle, texte vert foncé, `opacity .45` désactivé.
- **Onglets de la fiche membre** : réutiliser `.rental-tabs` / `.rental-tab` (déjà utilisés par la fiche de location) — quatre onglets : « Identité », « Situation sociale », « Parcours & langues », « CV ». La barre passe à la ligne si nécessaire (conteneur `flex`, `white-space: normal` à 760 px).
- **Piste de parcours** : `.segmented` (`#memberEventTrack`) pour choisir **Scolarité / Professionnel / Projet** ; les champs du formulaire d’étape portent `data-event-group` (`level`, `job`, `salary`) et sont masqués/affiches selon la piste. Le badge CEFR d’une langue est un `.social-event-kind.cefr`.
- **Feuille de CV** `.cv-output` > `.cv-sheet` : document blanc (même en thème sombre, surcharge `--surface`), padding `26px 30px`, rayon 12 px, ombre. En-tête `.cv-head` (nom Manrope 800, 24 px ; `.cv-headline` accent ; `.cv-contact` 10 px, `.muted` pour les données personnelles) souligné d’un trait accent de 2 px. Sections `.cv-section > h3` : capitales 11 px / 800, lettrage `.08em`, soulignement court de 34 px. Entrées `.cv-list > .cv-entry` en liste `list-style: none`, filet accent à gauche de 2 px ; `.cv-entry-head`, `.cv-org`, `.cv-level`, `.cv-period` (9 px, gris), `.cv-desc` (10 px). Listes `.cv-language-list` et `.cv-skills` (puces accent, colonnes sur 2 colonnes). `.cv-missing` (9 px, ambre) signale les sections à compléter.
- **Impression du CV** : classe `body.cv-printing` ajoutée avant `window.print()` (retirée sur `afterprint`). `@media print` masque tout sauf `#memberModal`, neutralise le `<dialog>` (position statique, bordure et ombre ôtées), masque en-tête, pied, onglets et panneaux de saisie, et imprime `.cv-sheet` avec `@page { margin: 14mm }` et `break-inside: avoid` sur les sections et les entrées.

### 7.14 Projets : jauge de budget, étapes et séparateur de navigation

Composants de l’écran **Projets** (projets du foyer et des membres).

- **Séparateur de navigation** `.nav-separator` : `height: 1px`, marge `5px 12px`, filet `rgba(255,255,255,.12)`, inséré dans `nav.main-nav` entre le bouton **Emprunts** et le bouton **Projets**.
- **En-tête de carte** `.rental-card-head` (réutilisé) : à droite, `.project-card-badges` (colonne `flex` en bureau, ligne à ≤ 900 px) avec deux `.project-badge` : **statut** (`.status-active` vert, `.status-pending` neutre bordé, `.status-settled` gris, `.status-abandoned` corail) et **priorité** (`.priority-high` corail, `.priority-medium` ambre `rgba(189,139,57,.14)`, `.priority-low` gris). Rayon 999 px, 8 px / 700, comme les autres badges.
- **Objectif** `.project-objective` : paragraphe 10 px, `--muted`, intitulé `strong` en `--ink`.
- **Jauge de budget** `.project-budget` : piste `.project-budget-track` (10 px, rayon 999 px, fond `--d-f1f5f2`), remplissage `i` en dégradé vert (`.warn` ambre, `.over` corail) et **repère de seuil** `.project-budget-threshold` (trait vertical de 2 px, `opacity .45`, positionné en pourcentage de la limite acceptée). La piste est graduée jusqu’à `budget + seuil` : le repère tombe pile sur le budget prévu, le remplissage le dépasse en cas de dépassement. Sous la jauge, `.project-budget-meta` (8,5 px, `--muted`, valeurs `strong` en `--ink`) et, en alerte, `.project-overshoot-alert` (corail, 9 px / 700). La carte porte `.is-over` (bordure corail translucide) en dépassement de seuil.
- **Bandeau d’adéquation** `.project-adequacy` : encart 9,5 px avec pastille `.project-adequacy-badge` (fond `--paper`, filet intérieur) et texte `.project-adequacy-text`. Déclinaisons de teinte : `.level-tight` (ambre), `.level-risky` (corail), `.level-unknown` (neutre), vert par défaut **et** pour `.level-ok`, `.level-comfortable`, `.level-covered`.
- **Aperçu dans la modale** `.project-adequacy-preview` : même logique de teinte (`level-*`), avec `.project-adequacy-head` (titre + revenu de référence), un paragraphe de conseil et une grille `.project-adequacy-facts` (`repeat(auto-fit, minmax(110px, 1fr))`) de mini-cartes (libellé capitales 8 px, valeur Manrope 12 px) : reste à financer, épargne mobilisable, reste après épargne, effort mensuel, part du revenu net, échéance, seuil accepté. Le niveau **`.level-savings`** (« Réalisable sur l’épargne ») utilise la teinte bleue `--blue-soft` / `--blue`.
- **Épargne du périmètre** `.project-savings` (encart `--paper`, rayon 9 px) > `.project-savings-head` (titre 9,5 px + nombre de comptes et total 8,5 px) > `.project-savings-facts` (`repeat(auto-fit, minmax(104px, 1fr))`, 2 colonnes à ≤ 600 px) de `.project-savings-fact` : libellé capitales 8 px + montant Manrope 12 px. Teintes par liquidité : `.level-conditional` (ambre), `.level-managed` (corail), `.level-blocked` (gris).
- **Avis de liquidité** `.project-alerts` > `li` : encart 9 px bordé à gauche de 3 px avec icône `::before` (`ℹ` pour l’information, `⚠` pour l’avertissement). Variantes `.level-warn` (ambre) et `.level-risk` (corail). Les avis sont **informatifs** : aucun style ne bloque l’enregistrement du projet.
- **Type d’activité** : liste déroulante native (`<select id="projectCategorySelect">`) et non un `input list` (datalist), pour conserver le rendu des autres combobox ; l’option « Autre type (préciser)… » affiche le champ `#projectCategoryOtherField` (`hidden` levé), placé juste après dans la grille `.form-grid`.
- **Étapes** `.project-steps` (encart `--paper`, rayon 10 px) > `.project-steps-head` (titre 10 px + compteur 8,5 px) > `.project-step-list` > `.project-step` : ligne `flex` avec bouton de coche `.project-step-mark` (20 × 20 px, rayon 6 px ; `.done` → fond `--green`, coche blanche, libellé barré et grisé), corps `.project-step-body` (`strong` 10 px + `small` 8,5 px pour date, montant, note) et actions `.pay-actions` (`.mini-icon` ✎ / ×). Sans étape, un `.rental-empty-note` rappelle qu’on peut en ajouter.
- **Thème sombre** : les fonds `--paper` / `--d-f1f5f2` des encarts, des étapes et des mini-cartes basculent sur `--surface`, les teintes ambre et corail passent en `rgba(…, .16)` avec bordure translucide.

### 7.15 Projets : suivi, automatisation et voyages

Compléments des écrans **Projets** et **Voyages**, et des options de navigation.

- **Filtre de périmètre** `.scope-filter` : conteneur `inline-flex` (hauteur 38 px, bordure `--line`, fond `--paper`, rayon 9 px) avec un libellé capitales 9 px et un `<select>` nu (sans bordure, 10,5 px / 600) ; pleine largeur à ≤ 760 px. Remplace les anciennes chips de périmètre dans Projets et Voyages.
- **Chronologie du suivi** `.project-lifecycle` : rangée de faits `.project-lifecycle-facts` (`.project-lifecycle-fact` : encart `--d-f1f5f2`, rayon 8 px, libellé capitales 8 px + date Manrope 10,5 px) et journal `.project-timeline` (`.project-timeline-item` : pastille `.project-timeline-dot` de 8 px `--green` cerclée de `--green-soft`, corps `.project-timeline-body` 9 px avec intitulé en gras, date 8,5 px et motif en corail italique).
- **Motif d’arrêt** `.project-stop-reason` : encart corail pâle bordé (9,5 px) sous l’en-tête d’un projet arrêté ; la carte prend `.is-stopped` (opacité .86). Le badge `En pause` utilise `.project-badge.status-frozen` (bleu `rgba(75,120,207,.14)`).
- **Liens créés** `.project-links` : encart `--paper` avec titre capitales 8 px et `.project-link` (pastille arrondie `--green-soft`, nom en gras vert, flèche `→`) — un clic ouvre l’écran cible.
- **Automatisation** : `.automate-list` > `.automate-option` (encart `--paper`, case à cocher `accent-color: var(--green)`, titre 10 px + description 8,5 px). Le bouton déclencheur est un `.button-quiet` (`⚙ Automatiser`) sur la carte, masqué quand toutes les automatisations sont faites. Le bouton d’arrêt utilise `.button-danger-soft` (fond corail pâle, bordure corail, texte corail ; plein corail au survol).
- **Voyages** `.trip-summary` (même grille `.loan-summary` à 4 KPI), `.trip-card` (carte `.rental-card` standard, en-tête aligné au centre), `.trip-budget` (réutilise `.project-budget-track` / `.project-budget-meta`), `.trip-rating` (étoiles en `--gold`, lettrage espacé), `.trip-spent-only` quand aucun budget n’est saisi. L’analyse de financement réutilise **exactement les composants du projet** : `.project-adequacy` (badge + texte), `.project-savings` (encart épargne du périmètre) et `.project-alerts` (avis de liquidité), dans la carte comme dans l’aperçu `.project-adequacy-preview` de la modale. La carte du voyage porte `.project-links` avec `.project-link` pour ouvrir Projets filtré sur le projet.
- **Souvenir** : un voyage `is_memory` (Terminé ou Annulé) prend `.trip-card.is-memory` (bordure pointillée, icône atténuée), le badge `.project-badge.souvenir` (ambre) et la note `.trip-memory-note` (encart pointillé `--d-f1f5f2`, 9 px) ; l’analyse de financement est omise.
- **Options des sections** `.options-list` > `.option-toggle` : ligne `--paper` (rayon 10 px) avec case native masquée (`opacity: 0`), corps `.option-toggle-body` (titre 10,5 px + description 8,5 px) et **interrupteur `.switch` réutilisé** : `input:checked + .option-toggle-body + .switch` passe en `--l-3d9b74` et translate le knob de 14 px. Empreinte du focus : `box-shadow` de 3 px sur le `.switch`.
- **Thème sombre** : `.scope-filter`, `.automate-option`, `.option-toggle`, `.project-links`, `.project-lifecycle-fact` basculent sur `--surface` ; le badge gelé et les alertes corail prennent une variante translucide.

### 7.16 Mode démo : bandeau et lecture seule

- **Bandeau** `.demo-banner` (`#demoBanner`, premier enfant de `.main-area`, hors du `.topbar` pour ne pas recouvrir l’en-tête collant) : bande pleine largeur `--forest`, texte centré 10,5 px `#eaf4ef`, étiquette `.demo-banner-tag` en pastille (`rgba(255,255,255,.14)`, capitales 8,5 px, lettrage .12em) et texte `.demo-banner-text` (mots clés en gras blanc). En thème sombre : fond `#0b1a16`, texte `#c8dcd3`, bordure basse `--line`, étiquette verte translucide. Réduit à 9,5 px à ≤ 700 px.
- **Verrou** : `body.demo-readonly` est posé par `applyReadOnlyMode()`. Les boutons de création de la coquille (`#openTransaction`, `#openImport`, `[data-add]`, `[data-new-*]`, `[data-prepare-next-month]`…) sont `disabled` (opacité .42, curseur `not-allowed`, légère désaturation) et portent le message du mode démo en infobulle. Les boutons des lignes (modifier, supprimer, valider) restent cliquables : `api()` court-circuite l’appel et affiche le message par le toast existant.
- **Compte de démonstration** : `.sidebar-account` passe en fond vert translucide (`rgba(20,133,107,.3)`) avec « Ghest (démo) » et « Consultation seule ».
- **Écran de connexion démo** (`templates/login.html`, bloc `{% if demo_mode %}`) : étiquette `.demo-badge` (« Consultation seule »), liste `.demo-list` de ce que contient le jeu fictif, bouton principal unique et encart `.demo-lock` (icône cadenas + phrase de garantie). Aucun champ mot de passe ni code de configuration n’est rendu.

### 7.17 Portraits, arbre de la famille, animaux et santé

- **Portrait dans la fiche** `.portrait-field` : encart `--d-f8faf9` bordé `--line` (rayon 12 px), aperçu rond `.portrait-preview` de 78 px (`--green-soft`, initiales en Manrope 22 px, photo en `object-fit: cover`), zone `.portrait-controls` (titre 12 px, aide 10,5 px) et rangée `.portrait-buttons` (bouton « Choisir une photo » en `.button-quiet`, « Retirer », sélecteur de style `.portrait-style`). Le même bloc sert aux animaux (aperçu initialisé sur 🐾). Sous 620 px, l’encart passe en colonne (`align-items: flex-start`).
- **Portraits dans les listes** : `.member-avatar`, `.tree-avatar`, `.pet-avatar`, `.health-avatar`, `.health-sheet-avatar` portent `.has-photo` dès qu’une image est présente (fond retiré, `img` en `object-fit: cover`). Le style dessin animé ajoute `.cartoon`, qui applique `filter: url(#toonFilter) saturate(1.2)` — le filtre SVG `#toonFilter` est déclaré en tête de `templates/index.html` (`feGaussianBlur`, `feComponentTransfer` discret par canal, `feConvolveMatrix` pour les contours, `feComposite`).
- **Arbre de la famille** `.family-tree` : colonne centrée ; `.tree-level` (rangée `flex-wrap` centrée, `gap: 12px`), `.tree-node` (bouton 112 px, carte `--paper` bordée `--line`, rayon 14 px, portrait 46 px, nom 11 px, sous-titre 9 px `--muted`, élévation au survol), `.tree-union` (crochet de 34 × 14 px sous le couple parental), `.tree-branch` (trait vertical de 2 px en `--line`), `.tree-children` et `.tree-pets` (nœuds plus étroits 92 px, bordure pointillée, portrait 38 px, fond corail pâle `.tree-avatar-pet`).
- **Animaux** `.pet-grid` (`auto-fill`, `minmax(250px, 1fr)`), `.pet-card` (carte standard rayon 13 px), `.pet-avatar` (50 px, rayon 14 px, fond `--coral-soft`), `.pet-species` en vert 700, `.pet-notes` 9,5 px `--muted`, colonne d’actions `.pet-actions`. `.panel-actions` aligne les boutons d’ajout à droite sous un panneau.
- **Santé** : `.health-summary` (4 colonnes, 2 sous 900 px) et `.health-stat` (même famille que `.rental-stat`), `.practitioner-grid` (`auto-fill minmax(260px, 1fr)`), `.practitioner-card` (icône `.practitioner-icon` 34 px `--blue-soft`, spécialité en bleu, liens `tel:` / `mailto:` en vert foncé, pastille `.practitioner-count`). La ligne du temps `.health-timeline` empile des `.health-record` à bordure gauche colorée selon le type (`kind-treatment` bleu, `kind-vaccine` vert, `kind-allergy` ambre, `kind-surgery`/`kind-hospital` violet) — corail et bordure accentuée quand le suivi est **en cours** (`.is-active`), grise et légèrement atténuée quand il est clôturé (`.is-closed`). Badges `.health-kind` et `.health-status` (`.active` corail / `.closed` gris). La **fiche médicale** `.health-sheet-card` (fond `--d-f8faf9`, en-tête `.health-sheet-head` avec portrait) déploie `.health-sheet-grid` (`auto-fit minmax(190px, 1fr)`) : titres `h4` Manrope 10 px, listes 10 px.
- **Thème sombre** : `.portrait-field` et `.health-sheet-card` basculent sur `--surface`, les cartes (`practitioner-card`, `pet-card`, `health-record`, `health-stat`, `tree-node`) sur `--surface` avec `--line`, les fonds d’icônes deviennent translucides et la pastille de comptage passe en vert clair.
- **Lien vers la démo depuis la production** `.login-demo-link` : encart empilé sur deux lignes (`strong` 12 px / 800 en `--green-dark`, `small` 10 px `--muted`), bordure `--green`, fond `--green-soft`, rayon 11 px, marge haute 16 px ; rendu uniquement si `GESTIMENAGE_DEMO_URL` est réglée. Le texte du lien « instance de production » (`.login-hint a`) est souligné, couleur `--green-dark`, et n’apparaît que si `GESTIMENAGE_PROD_URL` est réglée.

---

## 8. Thème sombre et palettes

### 8.1 Thème clair / sombre

- Attribut `data-theme="dark"` sur `<html>`, mémorisé dans `localStorage` sous `gestimenage-theme`.
- Appliqué **avant** le rendu par un script inline dans `<head>` de `index.html` et `login.html`.
- `html[data-theme="dark"]` règle `color-scheme: dark` (les contrôles natifs passent en sombre) et redéfinit les tokens sémantiques (§3.2).
- `meta name="theme-color"` = `#18332e` (couleur de la barre latérale).

### 8.2 Palettes

- Attribut `data-palette` sur `<html>`, clés `gestimenage-palette` et `gestimenage-palette-colors`.
- Palettes proposées dans *Paramètres* :

| Valeur | Nom affiché | Accent | Doux | Encre |
| --- | --- | --- | --- | --- |
| `emeraude` (défaut) | Émeraude | `#14856b` | `#e9f5ef` | `#18332e` |
| `rose` | Rose poudré | `#851430` | `#f2d9df` | `#33181f` |
| `lavande` | Lavande | `#3d1485` | `#e3d9f2` | `#231833` |
| `ambre` | Ambre | `#855614` | `#f2e9d9` | `#332618` |
| `ocean` | Océan | `#146185` | `#d9eaf2` | `#182933` |
| `custom` | Personnalisée | 3 couleurs choisies | | |

- `emeraude` correspond aux valeurs par défaut de `:root`. Les quatre autres palettes sont des blocs `html[data-palette="…"]{ --l-… }` (thème clair) et `html[data-theme="dark"][data-palette="…"]{ --d-… }` (thème sombre).
- **Palette personnalisée** (`palette.js`) : lit les tokens `--l-*`, `--d-*`, `--lrgb-*`, `--drgb-*` dans la feuille chargée, puis applique un **décalage de teinte HSL** en trois familles selon la luminosité :
  - `l < 0.22` (surfaces foncées, encre) → teinte de l’**encre** ;
  - `l > 0.80` (fonds pâles, bordures douces) → teinte du **doux** ;
  - sinon (accent et nuances) → teinte de l’**accent**.
  Le résultat est injecté dans un `<style id="customPaletteStyle">` (`:root{…}` et `html[data-theme="dark"]{…}`). Aucune couleur n’est recopiée dans `palette.js` : **modifier `app.css` suffit**.

### 8.3 Règle d’or pour un nouveau composant

1. Écrire le style **clair** avec des tokens `var(--l-…)` / tokens sémantiques.
2. Ajouter la **surcharge sombre** : `html[data-theme="dark"] .mon-composant { … }` avec `var(--d-…)` ou les tokens sémantiques (`--line`, `--paper`, `--ink`, `--input`, `--surface`…).
3. Ne jamais coder une couleur dans `app.js` ou dans un attribut `style` (sauf aperçus de palette dans *Paramètres*, qui montrent volontairement des couleurs fixes).
4. Vérifier la lisibilité dans les 6 palettes × 2 thèmes : au moindre doute, passer par un token sémantique.

---

## 9. Adaptation mobile et points de rupture

| Seuil | Effets principaux |
| --- | --- |
| `≤ 1100 px` | Barre latérale 220 px, marges de page 25 px, KPI padding 15 px, `gap` 10 px |
| `≤ 1000 px` | `.property-grid` sur 1 colonne |
| `≤ 900 px` | `.settings-grid` et `.finance-grid` sur 1 colonne (zones réordonnées : thème, palette, pivot, natures, e-mail, connexion) |
| `≤ 760 px` | **Bascule mobile** : barre latérale en tiroir (`translateX(-100%)`, `.sidebar.open`), `main-area` sans marge, barre supérieure 60 px, `.mobile-menu` visible, `h1` 22 px, KPI 1 colonne / valeur 21 px, boutons 33 px et 9 px, `.button-quiet span` masqué, `thead`/`td` plus compacts, filtres enroulés, `.form-grid` conservé mais plus serré, `.modal-body` en 100 % |
| `≤ 640 px` | `.modal-wide` = `calc(100vw - 20px)`, `.property-map` 190 px, `.estimate-grid` 1 colonne |
| `≤ 600 px` | `.rental-card` padding 14 px |
| `≤ 520 / 480 / 430 px` | Ajustements des tuiles et des actions de ligne |
| `≤ 410 px` | Barre supérieure 9 px de marge, corps de modale et de page 11–15 px latéraux, `.form-grid` `gap: 8px` |
| `prefers-reduced-motion: reduce` | Toutes les animations et transitions ramenées à `0.01ms`, `scroll-behavior: auto` |

---

## 10. Accessibilité et conventions de rédaction

- **Boutons icônes** : toujours `aria-label` (ex. `aria-label="Fermer"`, `aria-label="Retirer la nature Salaire"`), `title` facultatif pour l’infobulle.
- **Options exclusives** : `role="group"` + `aria-label` sur le conteneur, `aria-pressed` sur chaque bouton (thème, palette, filtres).
- **Erreurs de connexion** : `role="alert"` sur `.login-error`.
- **Lignes dépliables** : `role="button"` + `tabindex="0"` (`.tx-group-row`).
- **Focus** : champs et sélecteurs ont un anneau visible (`box-shadow` 3 px) ; le commutateur `.switch` a un `:focus-visible` ; les boutons `.button` n’ont pas de `outline` personnalisé (ne pas le supprimer globalement).
- **Couleur jamais seule** : un transfert porte à la fois le glyphe ⇄, la classe bleue et le badge « Transfert interne » ; une opération en attente porte « À valider » et un fond ambré ; les montants portent leur signe `+` / `−`.
- **Textes** : phrases complètes en français, sans abréviation (sauf unités), accords corrects (préférer « 2 sur 12 » ou « Aucune opération … » géré par le gabarit via `data-aucun`). Les montants sont toujours au format `money()` (espace insécable avant `€`), les dates au format `JJ/MM/AAAA` (`fmtDate`).
- **Placeholders** : commencer par « Ex. » (« Ex. Facture d’électricité ») ; ne jamais remplacer un libellé par un placeholder.
- **Aide** : `small.field-help` sous le champ, 8 px, une phrase d’exemple concrète.
- **Hiérarchie des titres** : un seul `h1` par vue (dans `.page-heading`), les panneaux utilisent `h2`, les cartes `strong` (pas de `h3` décoratif).

---

## 11. Recettes : ajouter un écran ou un composant

### 11.1 Ajouter une vue

1. `templates/index.html` : `<button class="nav-item" data-view="mavue"><span class="nav-icon"><svg …></svg></span>Libellé</button>` dans `.main-nav`.
2. Ajouter `<section class="view" id="view-mavue">` dans `.page-content`, avec `.page-heading` (eyebrow + `h1` + éventuel `.page-subtitle`).
3. `app.js` : ajouter le titre au dictionnaire de fil d’Ariane, gérer l’activation (`.view.active` + `.nav-item.active`), charger les données.
4. Réutiliser `.kpi-grid`, `.panel`, `.rental-cards`, `.table-wrap`, `.empty-state` avant d’inventer un style.

### 11.2 Ajouter une modale

1. Placer `<dialog class="modal [modal-narrow|modal-wide]" id="…Modal">` **en fin de `templates/index.html`**, hors des vues.
2. Structure : `.modal-head` (`.section-kicker` + `h2` + `.icon-button[data-close]`), `.modal-body`, `.modal-foot` (`.button-quiet[data-close]` + `.button-primary[type=submit]`).
3. `app.js` : ouvrir par `dialog.showModal()`, fermer via `[data-close]`, gérer l’erreur dans `.form-error` (jamais un `alert()`).
4. Valider côté serveur (l’API renvoie `400/409`), afficher le message renvoyé dans `.form-error` ou un `.toast.error`.

### 11.3 Ajouter un panneau

```html
<section class="panel mon-panel">
  <div class="panel-heading">
    <div><div class="section-kicker">CATÉGORIE</div><h2>Titre du panneau</h2></div>
    <span class="panel-badge">0 ÉLÉMENT</span>
  </div>
  …contenu…
</section>
```

Ajouter le padding dans une règle dédiée `.mon-panel{ padding: 18px 20px; }` et sa surcharge sombre si un fond spécifique est nécessaire.

### 11.4 Ajouter un badge

1. Créer la règle sur le modèle des badges existants :

```css
.mon-badge {
  display: inline-flex;
  align-items: center;
  padding: 3px 7px;
  border-radius: 999px;      /* ou 5px pour un tag carré */
  background: var(--green-soft);
  color: var(--l-1b8c70);
  font-size: 8px;
  font-weight: 700;
  white-space: nowrap;
}
html[data-theme="dark"] .mon-badge {
  background: var(--green-soft);
  color: var(--d-63d3a8);
}
```

2. Variantes par classe fille (`.mon-badge.warning`, `.mon-badge.danger`…) plutôt que par `style` en ligne.
3. Ajouter le texte dans le gabarit JS (`app.js`), jamais dans une chaîne HTML codée en dur côté serveur.

### 11.5 Ajouter une icône

Reprendre un SVG filaire `viewBox="0 0 24 24"`, sans `fill`, `stroke: currentColor`, `stroke-width: 1.75` (ou 1,8), et le placer dans un conteneur dimensionné (`.kpi-icon`, `.rental-card-icon`, `.transaction-type-icon`, `.nav-icon` 20 × 20 px) : le CSS global `svg{width:20px;height:20px;fill:none;stroke:currentColor;…}` fait le reste.

---

## 12. Ce qu’il ne faut pas faire

- ❌ **Créer une seconde feuille de style** ou un `<style>` dans un gabarit (hors `login.html`, qui est autonome par conception).
- ❌ **Écrire une couleur en dur** dans un composant : passer par `var(--l-…)` / `var(--d-…)` / un token sémantique.
- ❌ **Oublier la surcharge sombre** : un composant sans `html[data-theme="dark"] …` reste éclatant ou illisible en thème noir.
- ❌ **Utiliser une taille de police hors échelle** (9, 10, 11, 13 px sont les tailles de lecture ; le 12 px est réservé aux sous-titres et au texte courant de la connexion).
- ❌ **Introduire une bibliothèque UI** (Bootstrap, Tailwind, icônes externes) : le projet est volontairement sans dépendance front.
- ❌ **Empiler deux couleurs d’accent** dans le même encart (vert et bleu, ou vert et corail) : une teinte domine, l’autre reste un signal ponctuel.
- ❌ **Remplacer `.panel` par une `div` stylée** : la bordure, le rayon et l’ombre sont portés par la classe.
- ❌ **Mettre un montant sans `tabular-nums` ni `.align-right`** dans une colonne.
- ❌ **Supprimer le `:focus`** d’un champ : c’est le seul repère de saisie au clavier.
- ❌ **Utiliser `.btn` / `.card` / `.badge`** (noms génériques d’autres bibliothèques) : les classes du projet sont `.button`, `.panel`, `.rental-card`, `<préfixe>-badge`.

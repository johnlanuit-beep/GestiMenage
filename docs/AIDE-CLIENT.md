# Aide GestiMénage

Bienvenue dans l’aide de GestiMénage. Chaque fiche répond à une question concrète : où trouver l’écran, ce qu’il montre, ce qu’il faut faire. Utilisez la recherche pour aller directement au sujet.

## Premiers pas

### Se connecter à votre espace

Ouvrez l’adresse de GestiMénage dans votre navigateur. Saisissez votre **adresse e-mail** et votre **mot de passe**, puis cliquez sur **Se connecter**.

- Vous arrivez directement dans l’espace de votre ménage ; vous n’avez pas d’espace à choisir.
- Si vous avez oublié votre mot de passe, utilisez le lien **Un souci de connexion ?** : l’éditeur peut réinitialiser votre accès.
- La session reste ouverte 30 jours sur votre appareil. Le bouton **Se déconnecter** (en bas du menu) la referme.

### Demander un espace

Votre ménage n’a pas encore d’accès ? Sur l’écran de connexion, cliquez sur **Demander un espace** et remplissez le formulaire : votre nom, votre adresse e-mail, le nom de votre foyer et ce que vous souhaitez suivre. Vous recevrez une réponse par e-mail avec vos identifiants.

### Comprendre l’écran

- **Le menu de gauche** range les écrans par familles : BUDGET DU FOYER, FOYER & PATRIMOINE, PROTECTION & SANTÉ et PROJETS & LOISIRS. **Paramètres** est au bas de la colonne, séparé par un trait.
- **La barre du haut** contient l’année, la cloche des alertes, la boîte à outils, les icônes **Aide**, **Nouveautés** et **Support** juste à côté, et le bouton **+ Ajouter**.
- **La ligne de fil d’Ariane** (« Mon foyer / Vue d’ensemble ») rappelle toujours où vous êtes.

### Le mois budgétaire et le jour pivot

Le **jour pivot** est le jour où commence votre mois budgétaire — souvent le jour du salaire. Réglé dans **Paramètres › Début du mois budgétaire**, il décide :
- du **mois affiché par défaut** dans la Vue d’ensemble et dans Opérations ;
- du rattachement de chaque opération : une date **avant** le jour pivot appartient au mois précédent, une date **à partir** du jour pivot appartient au mois en cours ;
- du moment où l’application considère qu’un mois est passé (« mois en cours »).

Modifier le jour pivot ne change **aucune opération existante** : il s’applique aux opérations créées ou modifiées ensuite.

## Le budget au quotidien

### Vue d’ensemble

La Vue d’ensemble résume les mouvements des **comptes courants désignés pour les opérations du ménage**.

- Choisissez la **période** au-dessus du graphique : Année, Semestre, Trimestre ou Mois. L’écran s’ouvre sur le **mois en cours**.
- Trois repères : **Recettes**, **Dépenses**, **Solde du compte**.
- La tuile **Avis & conseil** lit vos chiffres : part des dépenses dans les entrées, tendances par rapport au mois précédent et à l’année, observations classées en trois tons (favorable, à surveiller, information).
- Sur la période **Année**, la tuile ajoute les statistiques : mois difficiles, moyennes, mois le plus confortable, principaux postes de dépense.
- **Répartition des recettes** et **Répartition des dépenses** montrent où va votre argent, par nature.
- **Activité récente** liste les 8 dernières opérations de la période.

### Opérations

L’écran **Opérations** liste les recettes, dépenses et transferts d’un mois.

- **Ajouter** : cliquez sur **+ Ajouter**, choisissez le type (Dépense, Recette ou ⇄ Transfert), saisissez le libellé, le montant et la date.
- **Ventilation** : répartissez une opération en plusieurs natures (« Courses » 60 €, « Famille » 40 €). La somme doit égaler le montant total.
- **À valider** : une opération imputée au mois suivant ou à un mois futur porte le badge « À valider » ; cliquez sur **✓** pour la confirmer. Tant qu’elle n’est pas confirmée, elle n’entre pas dans les totaux.
- **Modifier** une opération avec le bouton ✎ ; la **supprimer** avec ×.
- **Pointage** : quand vous voyez une opération sur votre extrait bancaire, cliquez sur **◎** dans la colonne **POINTAGE** pour la marquer « Pointée » (↩ pour dépointer). Vous pouvez aussi cocher plusieurs opérations et les pointer en lot. Le pointage ne change ni les totaux ni le prévisionnel : c'est un contrôle, distinct du « À valider ».
- **Import CSV bancaire** : dans **Comptes**, choisissez le compte et le fichier CSV exporté par votre banque, puis **Afficher l'aperçu**. Vérifiez le mapping des colonnes (mémorisé pour ce compte), cochez les lignes à valider, corrigez nature ou libellé si besoin, puis validez. Les doublons, transferts internes et récurrences en attente sont proposés avec leur explication ; les opérations importées arrivent pointées. Le journal des imports permet d'annuler un lot en bloc. « Toujours classer ainsi » crée une règle visible dans **Paramètres → Règles de catégorisation**.
- **Filtres** : type, nature, origine.

### Récurrences

Une **récurrence** est un modèle (salaire, loyer, assurance…) qui évite de tout ressaisir.

- **Chaque mois** : le modèle est proposé chaque mois au jour choisi. **Ponctuelle (date unique)** : une seule occurrence, à une date précise.
- Cochez **Auto** sur un modèle pour que ses opérations du mois soient créées automatiquement ; elles arrivent **À valider** et vous les confirmez d’un clic sur ✓.
- **Générer** crée les occurrences d’un mois, d’un trimestre ou d’une année.
- **Préparer le mois suivant** crée les occurrences du mois à venir sans attendre.

### Comptes

L’écran **Comptes** liste les comptes du foyer et de chaque membre : comptes courants, épargne, placements, crypto.

- **Opérations du ménage** : cochez le ou les comptes courants qui servent au quotidien. Ce sont eux que la Vue d’ensemble suit.
- **Synchroniser le solde** (bouton ⟳ sur un compte courant) remplace son solde par le solde calculé par l’application.
- Les **transferts internes** déplacent l’argent d’un compte à l’autre sans compter en recette ni en dépense.
- **Rapprochement** : le bouton **Rapprochement** d’un compte compare le solde de votre extrait bancaire (un **jalon de solde** daté, à confirmer) avec vos opérations pointées, et affiche l’**écart restant** — cliquez dessus pour voir le calcul entrée par entrée. Confirmer un jalon marque les opérations pointées jusqu’à sa date comme « Rapprochées » (verrouillées ; rouvrez le jalon pour les libérer). Des contrôles discrets signalent un compte sans jalon depuis 60 jours, un écart non nul, une opération sans compte ou une épargne négative.

## Le foyer et le patrimoine

### Mon ménage

**Mon ménage** présente les membres du foyer : portrait (photo ou dessin animé), place dans la famille, âge, situation sociale, revenus, parcours et CV.

- **Arbre de la famille** : replié par défaut, affichez-le avec le bouton prévu. Un clic sur une personne ouvre sa fiche.
- **Animaux du foyer** : même écran, avec photo et notes.
- **Vie du foyer** : consignez les évènements **heureux ou tristes** (naissance, arrivée, mariage, déménagement, départ, décès, séparation) et le **départ d’un membre** — qui archive ses comptes et laisse une trace.

### Patrimoine

L’écran **Patrimoine** suit vos biens immobiliers : achat, valeur estimée, superficie, confort (PEB, panneaux, jardin…).

- **Estimation de marché** : le bouton d’estimation donne une fourchette à partir de vos caractéristiques et de l’indice santé.
- **Détail** : chaque bien a sa fiche complète (adresse, commune, caractéristiques).
- **Fiche approfondie** : volets repliables cadastre, urbanisme et terrain (plan de secteur en % et m², zone inondable, raccordements), actes et servitudes, technique (PEB daté, chauffage, toiture), copropriété (quotes-parts, syndic, fonds). Ces informations sont consignées avec leur source et leur date ; elles ne valent pas conclusion juridique.
- **Quotes-parts** : chaque propriétaire a sa part (%) et la nature de son droit ; un total différent de 100 % est simplement signalé.
- **Registre de documents** : notez où se trouve chaque document du bien (acte, PEB, bail…) ; aucun fichier n'est hébergé dans l'application.
- **Actif net** : en tête de l'écran, biens + comptes − emprunts restants, avec historique daté. Chaque fiche affiche aussi son score de complétude.
- **Adresses** : partout où une adresse se saisit (bien, membre, projet, voyage, contact…), des suggestions OpenStreetMap peuvent compléter la saisie, avec carte d'aperçu et itinéraire. La saisie manuelle reste toujours possible ; rien n'est envoyé tant que vous ne tapez pas dans le champ.

### Locations & rentes

- **Locataire et bail** : pour chaque bien loué, enregistrez le locataire, le loyer, la date d’échéance et la date de début.
- **Paiements** : le tableau mensuel montre les loyers attendus et reçus. Cliquez sur le mois pour enregistrer un encaissement (ou un paiement partiel).
- **Relance** : un courrier est prévu pour les loyers en retard ; préparez-le, imprimez-le ou envoyez-le par e-mail.
- Les mois impayés déclenchent une **alerte** dans la cloche.

### Emprunts

- Chaque emprunt porte son capital, son taux, sa durée, son assurance et son échéancier.
- **Enregistrer un versement** : le capital restant dû est recalculé.
- **Renting** : l’écran gère le premier loyer, la valeur de rachat et la TVA ; le taux annuel est déduit du loyer.
- Le dépassement d’échéance est signalé dans la cloche des alertes.

## Protection & santé

### Assurances

- **Annuaire** des compagnies, courtiers et agences (téléphone, e-mail, adresse).
- **Polices** : type (vie, incendie, habitation, perte de salaire, voiture, assistance juridique…), numéro, prime et fréquence, dates, garanties.
- **Équivalent mensuel et annuel** calculé selon la fréquence de paiement.
- **Historique** par police : souscription, avenant, renouvellement, résiliation, sinistre.
- **Vue d’ensemble** : primes par type et par membre, comparées aux dépenses d’assurance de l’année.

### Santé

- **Praticiens de la famille** : médecin traitant, spécialistes, dentiste, kinésithérapeute… avec coordonnées.
- **Ligne du temps médicale** par membre : pathologie, traitement, hospitalisation, vaccin, allergie, suivi — avec début, fin et statut.
- Les suivis en cours apparaissent en premier.

## Projets & loisirs

### Projets

- Un **projet** est un objectif du ménage ou d’un membre : rénovation, achat, anniversaire, cours, voyage…
- Chaque projet a un **budget prévu**, un **montant dépensé**, une **date cible**, un **seuil de dépassement** et des **étapes** cochables.
- **Assistant d’adéquation** : il compare l’effort mensuel nécessaire à vos revenus (confortable, tendu, risqué).
- **Suivi** : lancer, geler, reprendre, réaliser, arrêter avec un motif, rouvrir — chaque étape est journalisée.
- **Automatiser** crée l’élément lié (bien, emprunt, voyage, compte d’épargne dédié).

### Voyages

- Chaque voyage est aussi un projet : budget, dépensé, dates et couverture se lisent dans Projets.
- **Analyse de financement** : l’épargne mobilisable suffit-elle ? Un voyage terminé ou annulé devient un **souvenir**.

### Loisirs & activités

- **Abonnements et cours** du ménage ou d’un membre (sport, arts, cinéma, danse, activité extra-scolaire), avec coût, fréquence, lieu et budget consacré.
- **Coût mensuel et annuel équivalent** calculé selon la fréquence.
- **Lien avec les dépenses** : les coûts théoriques sont comparés aux dépenses réelles des natures Loisirs et Activités.

## Suivi intelligent

### Modifier une erreur de saisie

Modifiez l’opération concernée : la Vue d’ensemble, le bilan du mois, les répartitions et l’assistant budget se recalculent immédiatement. Si l’opération est « À valider », la confirmer avec ✓.

### Les alertes système

La **cloche** de la barre du haut compte les points à regarder. Chaque alerte est un **état**, pas un évènement : elle **disparaît d’elle-même** dès que la situation est réglée.

- **Urgent** : loyers non enregistrés, liquidité négative, endettement élevé, sauvegarde en échec.
- **Attention** : échéance d’emprunt non enregistrée, déficit du mois, opérations à valider, dépenses « À classer », sauvegarde en retard.
- **Information** : polices arrivées à échéance, montant sur compte du mois non saisi, aucune sauvegarde créée.

Cliquez sur une alerte pour ouvrir l’écran concerné.

### La boîte à outils

Le menu **Boîte à outils** (barre du haut) ouvre des fenêtres flottantes, calculées sur votre appareil, sans envoi de données : **Calculatrice**, **Calcul de dates**, **Simulateur d’épargne**, **Part & pourcentage**, **Notes rapides**.

### Milow, l’assistant du ménage

Si le module **Milow — Assistant** est activé dans **Paramètres > Plugins**, Milow, petit personnage crème pelucheux en maille verte et lunettes de soleil, flotte en bas de l’écran, fondu dans l’écran, animé en douceur et plus vif pendant qu’il prépare sa réponse : touchez-le pour discuter, le chat se fait défiler au doigt. Milow répond sur la composition du ménage, les soldes, les recettes et dépenses (mois d’imputation, pivot respecté), les dépenses par catégorie avec graphique, les emprunts, les projets et les modules activés. Chaque réponse cite sa source et sa période, propose un lien vers l’écran concerné et peut être **exportée en PDF**. Milow peut aussi **préparer une écriture simple** — « ajoute une dépense de 42,50 € courses », « marque l’entretien chaudière fait », « ajoute une échéance contrôle technique le 15 mars » — sur une **carte de validation** montrant exactement ce qui sera enregistré, champs corrigeables : rien n’est écrit sans votre confirmation explicite, tout est journalisé et annulable. Il ne supprime jamais rien, ne modifie aucun solde, ne fait aucun transfert et n’envoie rien à l’extérieur (moteur local), et dit clairement quand il ne sait pas. En démonstration, la carte est fictive et rien n’est enregistré. Un module désactivé reste invisible pour lui. Milow sait aussi qui vous êtes : demandez-lui « qui suis-je ? », dites-lui « je suis … » pour lier votre compte à votre fiche membre après confirmation, ou « souviens-toi que… » pour lui confier une préférence. Il ne retient rien sans votre accord, vous montre ce qu’il sait de vous (« qu’est-ce que tu sais de moi ? ») et oublie sur demande (« oublie… » ou dans la vue Milow). La voix arrive dans une prochaine phase.

### Documents du foyer

Dans **Foyer & patrimoine › Documents** (plugin à activer dans Paramètres › Plugins), consignez actes, baux, polices, garanties, factures et certificats : type, référence, lieu de conservation, date d'expiration, personne qui sait où il est, et rattachement au bien, au véhicule, à l'équipement, au contrat ou à l'opération concernés. Un document peut rester au registre seul (le papier chez le notaire), ou recevoir un fichier : il est alors **chiffré** avant d'être rangé, et la clé du foyer est conservée hors de la base — une copie de la seule base ne livre aucun contenu. Limites : 10 Mo par fichier, PDF/images/texte/bureautique acceptés. Pensez à conserver une copie de la clé hors du serveur, séparée des sauvegardes : sans elle, les fichiers sont illisibles, c'est le but du chiffrement. L'export des documents produit une archive déchiffrée, à garder comme les originaux ; l'effacement est définitif et tracé au journal.

## Sauvegarde & sécurité

### Sauvegarder votre base

Toutes vos données tiennent dans une seule base. Dans **Paramètres › Sauvegarde de la base de données** :

- **Télécharger la base sur ce poste** : une copie complète est enregistrée dans le dossier de téléchargement de votre navigateur. Conservez-la hors du serveur.
- **Créer une copie sur le serveur** : une copie est déposée dans le dossier de sauvegarde de votre espace.
- **Sauvegarde automatique** : activez-la, choisissez la fréquence (Chaque jour, Chaque semaine, Chaque mois) et le nombre de copies conservées (1 à 30).
- Le panneau affiche la dernière sauvegarde, la taille de la base et la liste des copies (télécharger, restaurer, supprimer).

### Restaurer votre base

- Depuis un **fichier** de votre poste (**Restaurer depuis ce fichier**) ou une **copie du serveur** (bouton **Restaurer**).
- L’application vérifie d’abord le fichier, crée une **copie de sécurité « avant restauration »**, puis remplace la base. Un fichier vide ou étranger est refusé sans rien changer.
- Une confirmation est demandée : **les données enregistrées après la copie sont perdues**.

### Installer l’application sur téléphone ou tablette (PWA)

GestiMénage s’installe comme une application, en **plein écran** sans barre de navigateur. Le panneau **Paramètres › Connexion et mail › Installer GestiMénage (PWA)** affiche l’état (installée ou navigateur, en ligne ou hors-ligne) et le bouton d’installation quand le navigateur le propose.

- **Android (Chrome)** : bouton **Installer**, ou menu **⋮** puis **« Installer l’application »** / **« Ajouter à l’écran d’accueil »**.
- **iPhone / iPad (Safari)** : bouton **Partager**, puis **« Sur l’écran d’accueil »**, puis **Ajouter**.
- La **démo** s’installe séparément, avec une icône et un nom **« DÉMO »** distincts de la production.
- **Hors-ligne = lecture seule** : aucune donnée du foyer n’est conservée dans le cache du navigateur. Sans réseau, une page d’attente s’affiche et toute modification est refusée explicitement, jamais mise en file pour un envoi silencieux. Reconnectez-vous pour continuer ; une nouvelle version vous est proposée par un bandeau **Recharger**, jamais imposée au milieu d’une saisie.

### Mot de passe et connexion Google

- **Changer le mot de passe** : Paramètres › Connexion à l’application (12 caractères minimum).
- **Connexion Google** : renseignez votre **Client ID**, votre **Client secret** et les **adresses autorisées** ; le bouton « Se connecter avec Google » apparaît alors sur l’écran de connexion.

## Support & nouveautés

### Ouvrir un ticket

1. Icône **Support** dans la barre du haut, à côté de la boîte à outils.
2. Cliquez sur **Nouveau ticket**.
3. Choisissez la **nature** : Bug / erreur, Nouvelle fonctionnalité, Question / aide, Facturation, Accès.
4. Décrivez le **sujet** en une phrase et le **problème** en quelques lignes.
5. Répondez aux deux questions : **qui est touché ?** et **pouvez-vous faire autrement ?** — la priorité en découle automatiquement.

Vous suivez ensuite la conversation avec l’éditeur. Vous pouvez **confirmer** une résolution (le ticket passe en Clos), la **contester** (il repasse En cours) ou **rouvrir** un ticket clos.

### Suivre un ticket

- Un ticket **Nouveau** attend d’être pris en compte ; **En cours**, l’éditeur y travaille ; **En attente de vous**, il attend votre réponse ; **Résolu**, vous confirmez ou contestez.
- Le badge sur l’icône Support indique les tickets avec une réponse non lue.
- Vous recevez aussi un message à chaque réponse par e-mail.

### Les nouveautés

L’icône **Nouveautés** de la barre du haut présente la ligne du temps des versions livrées : nouveautés, améliorations et correctifs, de la plus récente à la première. Chaque livraison y figure.

### L’aide intégrée

L’icône **Aide** de la barre du haut ouvre ce guide : utilisez la recherche pour aller à une fiche, ou parcourez le sommaire par famille. Chaque écran y est décrit avec les gestes à faire.

## Questions fréquentes

### Pourquoi mes totaux ne bougent pas après une saisie ?

L’opération est probablement **À valider** : elle n’entre dans les totaux qu’après confirmation (✓). C’est le cas pour une opération du mois suivant ou d’un mois futur.

### Pourquoi le mois affiché n’est-il pas le mois calendaire ?

Votre **jour pivot** est réglé sur un autre jour que le 1er (souvent le jour du salaire). Le mois budgétaire commence à cette date. Voir Paramètres › Début du mois budgétaire.

### Pourquoi un transfert entre deux comptes n’apparaît-il pas en dépense ?

Un transfert entre deux **comptes des opérations** est neutre : c’est un mouvement interne. Il n’est compté que s’il fait entrer ou sortir l’argent des comptes suivis.

### Où sont mes données ?

Dans une base unique sur le serveur, et dans les copies que vous créez vous-même (Paramètres › Sauvegarde). Personne d’autre n’accède à votre espace.

### Comment changer mon mot de passe ?

Paramètres › Connexion à l’application. Si vous êtes bloqué, ouvrez un ticket « Accès / connexion » : l’éditeur vous enverra un lien de réinitialisation.

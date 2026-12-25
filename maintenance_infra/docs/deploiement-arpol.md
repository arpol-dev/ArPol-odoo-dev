# maintenance_infra — plan de test et procédure de bascule sur le VPS arpol

> Statut : **plan uniquement**. Rien n'est installé sur arpol.fr ni sur le VPS sans le feu vert
> explicite d'Armand. Aucune branche n'est poussée.

## 1. Ce qui est testé

Le serveur `arpol` (VPS 0k, alias SSH `arpol`) héberge deux bases Odoo 18 :

| Base | Domaine | Client Odoo |
|---|---|---|
| `arpol.fr` | arpol.fr | ArPol (partenaire 1) |
| `lemoineauchanteur.fr` | lemoineauchanteur.fr | **absent** de l'Odoo arpol.fr, à renseigner plus tard |

Le test a lieu **sur le VPS lui-même** : `arpol-infra-push.sh` lance `discover.sh` localement et
envoie à `https://arpol.fr/maintenance_infra/push`, réception portée par la même machine.

Attendu, pour le serveur lui-même : état des services (systemd, conteneurs), versions Odoo,
images Docker, bases avec leur client (vide si inconnu) et leur nombre de modules. La réponse de
la réception et la fiche serveur dans Odoo doivent le montrer.

Les deux bases sont rattachées au même serveur mais **peuvent avoir des clients différents** : le
client se règle par base (`maintenance.odoo.database.customer_id`, hérité du serveur tant qu'il
n'est pas saisi). Une base sans client est acceptée : son lien affiche un client vide.

## 2. Points à vérifier avant toute installation

1. **Relecture et push** : revue de la branche `feature/maintenance-infra-push` par Armand, puis
   push. Aucun déploiement de code non poussé sur le serveur (règle Aspivix/ArPol).
2. **Proxy** : arpol.fr passe par le proxy (NPM). Vérifier `proxy_mode` dans la configuration
   Odoo : sans lui, `remote_addr` de la journalisation est l'IP du proxy (127.0.0.1 pour un envoi
   local). La réception ne s'appuie pas sur l'adresse source, seulement sur le jeton.
3. **Boucle locale** : si l'envoi vers `arpol.fr` ne passe pas depuis le VPS (NAT retour), utiliser
   `curl --resolve arpol.fr:443:127.0.0.1` dans le script, ou le réglage `ARPOL_INFRA_URL` vers
   `https://127.0.0.1` avec l'en-tête `Host: arpol.fr` (à ajouter au fichier de configuration).
4. **Serveur déjà importé** : la fiche du VPS `arpol` (clé `machine:<id>`) existe dans Odoo
   arpol.fr. Un push ne crée jamais de serveur ; sinon la réception répond 422.
5. **Redémarrage** : le conteneur Odoo de production (`myc_odoo-v18_1`) ne redémarre qu'après
   annonce et accord d'Armand, en stop + start (jamais `compose up <service>`).

## 2 bis. Constat du 25/12 (inventaire lecture seule du VPS)

- `nginx` et `postgresql` **ne sont pas des unités systemd** actives sur ce VPS : les services tournent
  en conteneurs (`myc_*`). Une liste de surveillance `nginx postgresql docker` provoquerait une
  fausse alerte « inactive » en permanence.
- Configuration retenue pour arpol : `ARPOL_INFRA_SERVICES="docker"` (unité systemd) et
  `ARPOL_INFRA_CONTAINERS="^myc_(odoo-v18_1|odoo-v16_1|demeter_1|postgres_1|frontend_1)$"`, tous
  `running` au relevé.
- **Répartition des bases** (relevé inventaire) : `arpol.fr` est servie par `myc_odoo-v18_1` (Odoo 18) ;
  `lemoineauchanteur.fr` est servie par `myc_odoo-v16_1` (Odoo 16) ; `demeter.arpol.fr` par
  `myc_demeter_1`. Le conteneur `myc_odoo-v16_1` doit donc rester surveillé pour que la base
  `lemoineauchanteur.fr` apparaisse dans le retour du serveur.

## 3. Étape A — copie de test sur le VPS (avant toute prod)

But : valider l'installation et le test complet sans toucher à arpol.fr.

1. Sauvegarde : `pg_dump` de `arpol.fr` et copie du filestore, dans un dossier daté du serveur.
2. Restauration dans une base `arpol-infra-test` (neutraliser : crons, courrier sortant, fetchmail,
   passerelles de paiement désactivés, comme pour les copies précédentes).
3. Second conteneur Odoo sur le VPS, port local (ex. `127.0.0.1:8092`), image identique à prod,
   addons montés depuis le checkout de `ArPol-odoo-dev` au commit de la branche.
4. Installation : `odoo -d arpol-infra-test -i maintenance_infra --stop-after-init` (dépendances
   helpdesk et project incluses ; vérifier que `helpdesk` est installable, Enterprise).
5. Dans la copie : créer le jeton du serveur `arpol` (bouton « Create or Replace Push Token »),
   régler `maintenance_infra.silence_hours` (5) et la rétention (90).
6. Sur le VPS : installer le script, `/etc/arpol-infra-push.conf` (mode 600) avec l'URL de la copie
   (`http://127.0.0.1:8092/maintenance_infra/push`) et le jeton ; `discover.sh` dans
   `/usr/local/share/arpol/discover.sh`.
7. Essais : `arpol-infra-push.sh --dry-run` (payload), puis envoi réel. Vérifier : réponse 200 avec
   services, versions, images, bases et clients ; fiche serveur mise à jour (dernier passage) ;
   journal d'envois (une entrée « accepted », JSON brut lisible, aucun jeton) ; alerte si un service
   est volontairement arrêté (test, puis retour à la normale).
8. Refus : jeton erroné (401), mauvaise machine (422), JSON invalide (400) : chaque cas apparaît dans
   le journal avec son message.

## 4. Étape B — bascule sur arpol.fr (après feu vert écrit d'Armand)

1. Annoncer la fenêtre (redémarrage Odoo de prod), obtenir l'accord.
2. Sauvegarde de la base `arpol.fr` et des fichiers de configuration du conteneur.
3. Déployer le commit validé dans le checkout des addons du conteneur de prod (pas d'image
   construite à la main : passer par la recette `odoo_base` si l'image doit changer).
4. Mise à jour du module dans la base prod :
   `docker stop myc_odoo-v18_1`, puis `odoo -d arpol.fr -i helpdesk,maintenance_infra --stop-after-init`
   (sans `--test-enable`), puis `docker start myc_odoo-v18_1`.
5. Contrôles : conteneur Up, HTTP 200, module `installed`, route `POST /maintenance_infra/push`
   répond 401 sans jeton.
6. Créer le jeton du serveur `arpol` dans la base de prod (Armand, dans l'interface).
7. Installer sur le VPS : script, `discover.sh`, fichier de configuration (600), timer systemd.
8. Premier envoi manuel, vérification (mêmes contrôles que l'étape A, point 7), puis activation du
   timer.
9. Consigner le résultat dans le chatter de la tâche 166 (note interne).

## 5. Planification (minuit)

- Timer systemd (recommandé) : `arpol-infra-push.service` et `arpol-infra-push.timer` dans
  `/etc/systemd/system/`, puis `systemctl daemon-reload && systemctl enable --now arpol-infra-push.timer`.
  Contrôle : `systemctl list-timers arpol-infra-push.timer`.
- Ou cron root : `0 0 * * * /usr/local/bin/arpol-infra-push.sh --sudo >>/var/log/arpol-infra-push.log 2>&1`.
- Le contrôle d'alerte tourne toutes les 15 minutes : un serveur sans envoi depuis plus de 5 h est
  signalé vers 5 h 15 au plus tard.

## 6. Retour arrière

- Désactiver le timer (`systemctl disable --now arpol-infra-push.timer`) : aucune alerte nouvelle
  (le contrôle de silence signalerait le serveur ; désactiver aussi la tâche cron
  « Infrastructure … silent servers » ou fixer `maintenance_infra.silence_hours` à une valeur haute).
- Désinstaller `maintenance_infra` sur la base de copie ; en prod, restaurer la sauvegarde de
  l'étape B.2 si la mise à jour a échoué. Les données de `maintenance_sw_*` ne sont pas modifiées par
  le module hormis le client par base (champ ajouté).

## 7. Points ouverts pour Armand

- Client de `lemoineauchanteur.fr` : absent de l'Odoo arpol.fr. La base reste sans client, son lien
  affiche un client vide. À renseigner plus tard.
- Feu vert pour : push de la branche, copie de test (étape A), bascule (étape B).
- Durée de rétention des envois bruts (90 jours par défaut) et seuil de silence (5 h) à confirmer.

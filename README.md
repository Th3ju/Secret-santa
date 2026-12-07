# Secret Santa local

## Démarrer
1. Dans `docker-compose.yml`, changez `ADMIN_PASSWORD` et renseignez `BASE_URL`.
2. `docker compose up -d --build`
3. Ouvrez `http://localhost:8000/admin` (identifiant : au choix, mot de passe : le vôtre).

## Utiliser
1. Ajoutez les prénoms (un par ligne). Pour des homonymes : « Marie D. », « Marie L. ».
2. Ajoutez les exclusions.
3. Lancez le tirage.
4. Copiez le lien de chacun et envoyez-le (SMS, WhatsApp, mail).

## Quelle adresse mettre dans BASE_URL ?
- **Tout le monde est sur votre Wi-Fi** : l'IP locale de la machine, ex. `http://192.168.1.20:8000`.
- **Les participants sont ailleurs** : une adresse locale ne marchera pas. Il faut exposer l'application,
  par exemple avec Tailscale Funnel ou Cloudflare Tunnel, ou un reverse proxy HTTPS.
  Utilisez alors un mot de passe long, et mettez l'adresse `https://...` dans `BASE_URL`.

Après une modification : `docker compose up -d`.

## Bon à savoir
- La page d'administration n'affiche pas qui offre à qui. Mais en ouvrant le lien d'une personne
  (ou le fichier de données), vous pouvez le savoir.
- « Vu » signifie que la personne a cliqué sur « Découvrir ».
- Sauvegarde : `docker compose cp secret-santa:/data/santa.json .`
- Tout effacer : `docker compose down -v`

## Sans Docker (Python 3.9+)
    ADMIN_PASSWORD=monmotdepasse python3 app.py
PowerShell :

    $env:ADMIN_PASSWORD="monmotdepasse"; python app.py


"""Collecte quotidienne Hub'Eau — Grangent. Version 1.3.
Mesure non certifiée NGF.
"""
import datetime as dt
import json
import os
import time
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path
from zoneinfo import ZoneInfo

STATION = 'K060001001'
API = 'https://hubeau.eaufrance.fr/api/v2/hydrometrie/observations_tr'
PATH = Path('data/releves.json')

TIMEOUT = 90
MAX_ATTEMPTS = 3


def fetch_data(req):
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            print(f'Connexion Hub’Eau : tentative {attempt}/{MAX_ATTEMPTS}', flush=True)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
                payload = json.load(response)
            print('Réponse Hub’Eau reçue', flush=True)
            return payload

        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(f'Échec de connexion : {exc}', flush=True)

            if attempt == MAX_ATTEMPTS:
                raise RuntimeError(
                    'Hub’Eau inaccessible après 3 tentatives : historique inchangé'
                ) from exc

            delay = 15 * attempt
            print(f'Nouvelle tentative dans {delay} secondes', flush=True)
            time.sleep(delay)


def main():
    query = urllib.parse.urlencode({
        'code_entite': STATION,
        'grandeur_hydro': 'H',
        'sort': 'desc',
        'size': 1
    })

    req = urllib.request.Request(
        f'{API}?{query}',
        headers={
            'User-Agent': 'CAP-GRANGENT-suivi-lac/1.3',
            'Accept': 'application/json'
        }
    )

    payload = fetch_data(req)

    observations = payload.get('data') or []

    if not observations:
        raise RuntimeError(
            'Aucune observation disponible : historique inchangé'
        )

    obs = observations[0]

    if obs.get('code_station') != STATION or obs.get('grandeur_hydro') != 'H':
        raise ValueError('Station ou grandeur inattendue')

    raw = float(obs['resultat_obs'])
    level = raw / 1000

    if not 400 <= level <= 425:
        raise ValueError(f'Hauteur hors plage de contrôle : {level} m')

    stamp = dt.datetime.fromisoformat(
        obs['date_obs'].replace('Z', '+00:00')
    )

    if stamp.tzinfo is None:
        raise ValueError('Horodatage sans fuseau')

    now = dt.datetime.now(dt.timezone.utc)

    if not dt.timedelta(0) <= now - stamp <= dt.timedelta(hours=24):
        raise ValueError('Mesure trop ancienne ou future : aucune écriture')

    day = stamp.astimezone(
        ZoneInfo('Europe/Paris')
    ).date().isoformat()

    PATH.parent.mkdir(parents=True, exist_ok=True)

    rows = json.loads(
        PATH.read_text(encoding='utf-8')
    ) if PATH.exists() else []

    if not isinstance(rows, list):
        raise ValueError('Historique JSON invalide')

    # Protection des saisies manuelles
    if any(
        r.get('date') == day and r.get('origin') != 'Automatique'
        for r in rows
    ):
        print(f'Saisie manuelle conservée pour {day}; aucune modification')
        return

    rows = [
        r for r in rows
        if not (
            r.get('date') == day
            and r.get('origin') == 'Automatique'
        )
    ]

    rows.append({
        'date': day,
        'level': round(level, 3),
        'origin': 'Automatique',
        'note': 'Hub’Eau/Vigicrues — référence NGF non confirmée ; donnée brute non qualifiée',
        'date_obs': obs['date_obs'],
        'station': STATION,
        'qualification': obs.get(
            'libelle_qualification_obs',
            'Non renseignée'
        )
    })

    rows.sort(key=lambda r: r['date'])

    temp = PATH.with_suffix('.json.tmp')

    temp.write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8'
    )

    os.replace(temp, PATH)

    print(
        f'Relevé enregistré : {day} : {level:.3f} m ({obs["date_obs"]})'
    )


if __name__ == '__main__':
    main()

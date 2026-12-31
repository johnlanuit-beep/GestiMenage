"""Sonde du mode démo, exécutée dans un sous-processus par `tests/test_demo.py`.

Le mode démo se décide au démarrage (variables d'environnement lues à l'import de
`app.py`) : il ne peut donc pas être activé dans le même processus que les autres
tests. Cette sonde déroule un scénario complet contre une base démo temporaire et
écrit son résultat en JSON sur la sortie standard.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys

import app as gm


def _csrf(html: str) -> str:
    found = re.search(r'name="csrf_token" value="([^"]+)"', html)
    return found.group(1) if found else ""


def main() -> int:
    result: dict = {}
    result["db_path"] = str(gm.DB_PATH)
    result["demo_mode"] = bool(gm.app.config.get("DEMO_MODE"))
    result["db_readonly"] = bool(gm.app.config.get("DB_READONLY"))
    result["auth_required"] = bool(gm.app.config.get("AUTH_REQUIRED"))
    result["readonly_message"] = gm.DEMO_READONLY_MESSAGE

    with gm.connect_db() as db:
        result["counts"] = {
            table: db.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
            for table in ("members", "savings_accounts", "properties", "property_tenancies",
                          "loans", "loan_payments", "transactions", "household_projects",
                          "project_steps", "trips", "rent_payments", "recurring", "month_balances",
                          "household_pets", "health_practitioners", "health_records",
                          "insurance_companies", "insurance_policies", "insurance_policy_history",
                          "leisure_activities", "leisure_history", "household_events")
        }
        row = db.execute("SELECT value FROM app_settings WHERE key='demo_seed'").fetchone()
        result["seed_version"] = json.loads(row["value"]) if row else None
        # Novembre 2026 et suivants : au moins deux douzaines de mois d'historique.
        result["months_with_operations"] = db.execute(
            "SELECT COUNT(DISTINCT substr(imputation_month, 1, 7)) AS n FROM transactions"
        ).fetchone()["n"]
        current_year, current_month = gm._current_period(db)
        period = f"{current_year:04d}-{current_month:02d}"
        result["current_period"] = period
        result["current_period_ops"] = db.execute(
            "SELECT COUNT(*) AS n FROM transactions WHERE imputation_month=?", (period,)
        ).fetchone()["n"]

    # 1. La base elle-même refuse toute écriture (SQLite ouvert en lecture seule).
    try:
        with gm.connect_db() as db:
            db.execute("INSERT INTO app_settings(key, value) VALUES('sonde', '1')")
            db.commit()
        result["sqlite_write"] = "acceptee"
    except sqlite3.OperationalError as exc:
        result["sqlite_write"] = "refusee: " + str(exc)

    client = gm.app.test_client()

    # 2. Avant connexion : tout mène à l'écran de connexion.
    response = client.get("/", follow_redirects=False)
    result["root_before_login"] = {"status": response.status_code, "location": response.headers.get("Location")}
    response = client.get("/api/bootstrap")
    result["api_before_login"] = {"status": response.status_code, "body": response.get_json()}

    # 3. L'écran de connexion est l'écran démo (pas de mot de passe, pas de configuration).
    page = client.get("/login").get_data(as_text=True)
    result["login_page"] = {
        "status": 200,
        "demo_badge": "Découvrir la démo" in page,
        "demo_title": "Démo (lecture seule)" in page,
        "password_field": 'name="password"' in page,
        "setup_field": "setup_code" in page,
        "csrf": bool(_csrf(page)),
        "prod_link": gm.DEMO_PROD_URL if gm.DEMO_PROD_URL and gm.DEMO_PROD_URL in page else "",
        "prod_hint": "vitrine de démonstration" in page or "instance de production" in page,
    }

    # 4. Connexion invitée.
    response = client.post("/auth/demo", data={"csrf_token": _csrf(page)}, follow_redirects=False)
    result["guest_login"] = {"status": response.status_code, "location": response.headers.get("Location")}

    # 5. Tous les écrans sont alimentés.
    response = client.get("/api/bootstrap")
    data = response.get_json() or {}
    result["bootstrap"] = {
        "status": response.status_code,
        "auth": {key: (data.get("auth") or {}).get(key) for key in
                 ("required", "method", "email", "demo", "read_only")},
        "members": len(data.get("members") or []),
        "years": data.get("years"),
    }
    for name, url in (("projects", "/api/projects"), ("trips", "/api/trips"), ("loans", "/api/loans"),
                      ("properties", "/api/properties"), ("recurring", "/api/recurring"),
                      ("rentals", "/api/rentals"), ("pets", "/api/pets"),
                      ("health_practitioners", "/api/health/practitioners"),
                      ("health_records", "/api/health/records"),
                      ("insurance_companies", "/api/insurance/companies"),
                      ("insurance_policies", "/api/insurance/policies"),
                      ("leisures", "/api/leisures"),
                      ("household_events", "/api/household-events")):
        response = client.get(url)
        payload = response.get_json()
        result[name] = {"status": response.status_code,
                        "count": len(payload) if isinstance(payload, (list, dict)) else None}
    response = client.get(f"/api/transactions?year={period[:4]}&month={int(period[5:])}")
    payload = response.get_json()
    result["transactions_current_period"] = {"status": response.status_code,
                                             "count": len(payload) if isinstance(payload, list) else None}
    # Sauvegarde : l’état est consultable, mais tout est désactivé (base fictive, lecture seule).
    response = client.get("/api/backup")
    payload = response.get_json() or {}
    result["backup"] = {"status": response.status_code, "enabled": payload.get("enabled"),
                        "demo": payload.get("demo"), "count": payload.get("count")}
    response = client.get("/api/backup/download")
    result["backup_download"] = {"status": response.status_code,
                                 "demo_readonly": (response.get_json() or {}).get("demo_readonly")}
    # Alertes système : consultables, sans alerte de sauvegarde (la démo n’en gère pas).
    response = client.get("/api/alerts")
    payload = response.get_json() or {}
    result["alerts"] = {"status": response.status_code, "count": payload.get("count"),
                        "backup_alert": any(item.get("type") == "sauvegarde"
                                            for item in (payload.get("alerts") or []))}
    response = client.get(f"/api/dashboard?year={period[:4]}&period=year")
    result["dashboard"] = {"status": response.status_code}
    for name, url in (("insurance_overview", f"/api/insurance/overview?year={period[:4]}"),
                      ("leisure_overview", f"/api/leisures/overview?year={period[:4]}")):
        response = client.get(url)
        result[name] = {"status": response.status_code}
    response = client.get("/api/settings")
    settings = response.get_json() or {}
    result["settings"] = {"status": response.status_code,
                          "sidebar_options": settings.get("sidebar_options")}
    response = client.get("/")
    result["root_after_login"] = {"status": response.status_code, "len": len(response.get_data())}
    # Option Projets en démo : un jalon « Clôturé définitivement »
    # (fait + payé en totalité) et un acompte non verrouillé, fictifs.
    response = client.get("/api/modules/projets/projects")
    projets = (response.get_json() or {}).get("projects") or []
    jalons = [m for projet in projets for m in projet.get("milestones") or []]
    result["projets_jalons"] = {
        "status": response.status_code,
        "closed": [
            {"label": m["label"], "closed_label": m.get("closed_label"),
             "paid_amount": m.get("paid_amount"), "amount": m.get("amount"),
             "history": len(m.get("closure_history") or [])}
            for m in jalons if m.get("closed")],
        "acompte": [
            {"label": m["label"], "quote_state": m.get("quote_state")}
            for m in jalons if m.get("quote_state") == "paye_acompte"
            and not m.get("closed")],
    }
    closed_jalon = next((m for m in jalons if m.get("closed")), None)
    closed_projet = next(
        (p for p in projets
         if any(m.get("closed") for m in p.get("milestones") or [])), None)
    if closed_jalon and closed_projet:
        response = client.post(
            f"/api/modules/projets/projects/{closed_projet['id']}"
            f"/jalons/{closed_jalon['id']}/rouvrir",
            json={"confirm": True, "note": "Sonde démo"})
        result["projets_jalons"]["reopen_write"] = {
            "status": response.status_code,
            "demo_readonly": (response.get_json() or {}).get("demo_readonly"),
        }

    # Pointage en démo : jalon confirmé, rapprochées/pointées, écart construit.
    response = client.get("/api/accounts/reconciliation")
    summaries = (response.get_json() or {}).get("accounts") or []
    with_milestone = [item for item in summaries if item.get("reference_milestone")]
    result["pointage"] = {
        "status": response.status_code,
        "accounts_with_confirmed_milestone": len(with_milestone),
        "gap": with_milestone[0].get("gap") if with_milestone else None,
        "counts": with_milestone[0].get("counts") if with_milestone else None,
    }
    if with_milestone:
        account_id = with_milestone[0]["account_id"]
        milestone_id = with_milestone[0]["reference_milestone"]["id"]
        write = client.post(f"/api/milestones/{milestone_id}/reopen",
                            json={"confirm": True})
        result["pointage"]["reopen_write"] = {
            "status": write.status_code,
            "demo_readonly": (write.get_json() or {}).get("demo_readonly"),
        }
        detail = client.get(f"/api/savings/{account_id}/reconciliation")
        result["pointage"]["detail_status"] = detail.status_code
        result["pointage"]["pointed_since"] = len(
            (detail.get_json() or {}).get("pointed_since") or [])

    # 6. Aucune écriture n'est possible : 403 avec le message du mode démo.
    writes = {
        "POST /api/transactions": client.post("/api/transactions", json={
            "date": "2026-01-05", "kind": "expense", "label": "Sonde", "amount": 10}),
        "POST /api/projects": client.post("/api/projects", json={"name": "Sonde"}),
        "POST /api/trips": client.post("/api/trips", json={"destination": "Sonde"}),
        "POST /api/loans": client.post("/api/loans", json={"name": "Sonde"}),
        "POST /api/members": client.post("/api/members", json={"name": "Sonde"}),
        "PUT /api/settings": client.put("/api/settings", json={"theme": "dark"}),
        "DELETE /api/members/1": client.delete("/api/members/1"),
        "DELETE /api/projects/1": client.delete("/api/projects/1"),
        "POST /api/projects/1/automate": client.post("/api/projects/1/automate", json={"action": "loan"}),
        "POST /api/import": client.post("/api/import", data={"file": ""}),
        "POST /api/pets": client.post("/api/pets", json={"name": "Sonde", "species": "Chat"}),
        "POST /api/health/records": client.post("/api/health/records", json={"member_id": 1, "title": "Sonde"}),
        "POST /api/health/practitioners": client.post("/api/health/practitioners", json={"name": "Sonde"}),
        "POST /api/insurance/policies": client.post("/api/insurance/policies", json={"label": "Sonde"}),
        "POST /api/insurance/companies": client.post("/api/insurance/companies", json={"name": "Sonde"}),
        "POST /api/leisures": client.post("/api/leisures", json={"label": "Sonde"}),
        "POST /api/household-events": client.post("/api/household-events", json={
            "date": "2026-01-01", "kind": "Autre", "title": "Sonde"}),
        "POST /api/members/1/departure": client.post("/api/members/1/departure", json={
            "date": "2026-01-01", "kind": "Départ volontaire"}),
        "POST /api/backup": client.post("/api/backup"),
        "POST /api/backup/restore": client.post("/api/backup/restore", json={"name": "x"}),
        "DELETE /api/backup/x": client.delete("/api/backup/gestimenage-manual-20260101-000000.sqlite3"),
    }
    result["writes"] = {
        name: {"status": response.status_code, "demo_readonly": (response.get_json() or {}).get("demo_readonly")}
        for name, response in writes.items()
    }
    # Une page (hors /api/) en écriture renvoie vers l'écran de connexion avec le motif.
    response = client.post("/auth/setup", data={"setup_code": "X", "password": "y" * 12}, follow_redirects=False)
    result["post_page"] = {"status": response.status_code, "location": response.headers.get("Location")}

    # 7. La donnée n'a pas bougé après toutes ces tentatives.
    with gm.connect_db() as db:
        result["unchanged"] = {
            table: db.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
            for table in ("members", "household_projects", "trips")
        }
        result["no_password_set"] = db.execute(
            "SELECT value FROM app_settings WHERE key='auth'").fetchone() is None

    # 8. Une session « mot de passe » forgée n'ouvre aucun accès en mode démo.
    with client.session_transaction() as sess:
        sess["auth_user"] = {"method": "password", "email": "Gestionnaire"}
        sess["auth_version"] = 0
        token = sess.get("csrf_token") or ""
    response = client.get("/api/bootstrap")
    result["forged_password_session"] = {"status": response.status_code, "body": response.get_json()}

    # 9. La déconnexion fonctionne et referme l'accès.
    response = client.post("/auth/logout", headers={"X-Gesti-CSRF": token})
    result["logout"] = {"status": response.status_code, "location": response.headers.get("Location")}
    response = client.get("/api/bootstrap")
    with client.session_transaction() as sess:
        remaining = bool(sess.get("csrf_token"))
    result["after_logout"] = {"status": response.status_code, "csrf": remaining}

    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

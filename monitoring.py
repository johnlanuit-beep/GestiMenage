# -*- coding: utf-8 -*-
"""Santé / monitoring de l'installation (Administration, super-admin).

Instrumentation légère côté serveur : agrégats de temps de réponse par route
(médiane, p95, plus lentes) et erreurs récentes, en mémoire seulement,
rétention limitée, aucune donnée personnelle (ni IP, ni compte, ni contenu).
Les agrégats repartent à zéro à chaque redémarrage du processus, ce qui
marque aussi le dernier déploiement connu. Le temps mesuré ici est le temps
application ; le temps réseau/NAS de bout en bout se mesure depuis le
navigateur et n'est pas confondu avec lui.

Le rapport technique (code, routes, bases, sauvegardes, code mort candidat)
est calculé à la demande, sans écriture. Le code mort n'est jamais supprimé
automatiquement : l'inventaire liste des candidats à décider, prouvés par
recherche d'usages dans tout le code livré.
"""
from __future__ import annotations

import ast
import re
import sqlite3
import statistics
import threading
import time
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

PROCESS_STARTED_AT = datetime.now(timezone.utc)
_PROCESS_STARTED_MONOTONIC = time.monotonic()

_MAX_SAMPLES_PER_ROUTE = 200
_MAX_ERRORS = 50
_lock = threading.Lock()
_samples: dict[str, deque] = defaultdict(lambda: deque(maxlen=_MAX_SAMPLES_PER_ROUTE))
_counts: Counter = Counter()
_errors: deque = deque(maxlen=_MAX_ERRORS)


def record_request(route: str, method: str, status: int, duration_ms: float) -> None:
    """Enregistre un agrégat de temps de réponse (aucune donnée personnelle)."""
    key = f"{method} {route}"
    with _lock:
        _samples[key].append(round(float(duration_ms), 2))
        _counts[key] += 1
        if status >= 500:
            _errors.append({
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "route": key,
                "status": int(status),
            })


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((pct / 100) * (len(ordered) - 1)))))
    return ordered[index]


def timings_summary(limit: int = 15) -> dict:
    """Médiane / p95 globaux et routes les plus lentes (fenêtre récente)."""
    with _lock:
        per_route = {key: list(values) for key, values in _samples.items()}
        counts = dict(_counts)
        errors = list(_errors)
    all_values = [value for values in per_route.values() for value in values]
    routes = []
    for key, values in per_route.items():
        if not values:
            continue
        routes.append({
            "route": key,
            "count": counts.get(key, len(values)),
            "samples": len(values),
            "median_ms": round(statistics.median(values), 2),
            "p95_ms": round(_percentile(values, 95), 2),
            "max_ms": round(max(values), 2),
        })
    routes.sort(key=lambda item: item["p95_ms"], reverse=True)
    return {
        "requests_total": sum(counts.values()),
        "samples": len(all_values),
        "median_ms": round(statistics.median(all_values), 2) if all_values else 0.0,
        "p95_ms": round(_percentile(all_values, 95), 2),
        "slowest_routes": routes[:limit],
        "recent_errors": list(reversed(errors)),
        "note": ("Temps application mesuré côté serveur, agrégats en mémoire "
                 f"(max {_MAX_SAMPLES_PER_ROUTE} échantillons par route, "
                 "remis à zéro au redémarrage). Le temps réseau/NAS de bout "
                 "en bout se mesure depuis le navigateur."),
    }


def reset_for_tests() -> None:
    with _lock:
        _samples.clear()
        _counts.clear()
        _errors.clear()


# ---------------------------------------------------------------------------
# Rapport technique : code, routes, bases, sauvegardes, code mort candidat
# ---------------------------------------------------------------------------

_CODE_SUFFIXES = {".py": "Python", ".js": "JavaScript", ".css": "CSS",
                  ".html": "HTML", ".json": "JSON", ".md": "Markdown"}
_SKIP_DIRS = {"__pycache__", ".venv", "instance", "instance-demo", "node_modules"}


def _code_files(root: Path) -> list[Path]:
    files = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix not in _CODE_SUFFIXES:
            continue
        if any(part in _SKIP_DIRS or part.startswith(".") for part in path.relative_to(root).parts[:-1]):
            continue
        if path.relative_to(root).parts[0] == "tests":
            continue
        files.append(path)
    return files


def code_stats(root: Path) -> dict:
    files = []
    by_type: Counter = Counter()
    total_lines = 0
    for path in _code_files(root):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lines = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
        kind = _CODE_SUFFIXES[path.suffix]
        by_type[kind] += lines
        total_lines += lines
        files.append({
            "path": str(path.relative_to(root)),
            "type": kind,
            "lines": lines,
            "bytes": path.stat().st_size,
        })
    files.sort(key=lambda item: item["lines"], reverse=True)
    return {
        "total_lines": total_lines,
        "total_files": len(files),
        "lines_by_type": dict(sorted(by_type.items(), key=lambda item: -item[1])),
        "largest_files": files[:20],
    }


def routes_stats(url_map) -> dict:
    domains: Counter = Counter()
    total = 0
    for rule in url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        total += 1
        parts = [part for part in rule.rule.split("/") if part]
        if parts[:1] == ["api"] and len(parts) > 1:
            domain = f"/api/{parts[1]}"
        elif parts:
            domain = f"/{parts[0]}"
        else:
            domain = "/"
        domains[domain] += 1
    return {
        "total": total,
        "by_domain": dict(sorted(domains.items(), key=lambda item: -item[1])),
    }


def database_stats(db_path: Path) -> dict:
    """Taille d'une base et compteurs des tables principales (lecture seule)."""
    result = {"bytes": db_path.stat().st_size if db_path.exists() else 0, "tables": {}}
    if not db_path.exists():
        return result
    try:
        connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            names = [row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            counts = {}
            for name in names:
                counts[name] = connection.execute(
                    f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            result["tables"] = dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))
            result["tables_total"] = len(names)
            result["rows_total"] = sum(counts.values())
            if "audit_log" in counts:
                row = connection.execute(
                    "SELECT MAX(created_at) FROM audit_log WHERE domain='export'"
                ).fetchone()
                result["last_export_at"] = row[0] if row else None
        finally:
            connection.close()
    except sqlite3.Error as exc:
        result["error"] = f"Lecture impossible : {exc.__class__.__name__}"
    return result


def backups_stats(folder: Path) -> dict:
    if not folder.exists():
        return {"count": 0, "latest_at": None, "bytes": 0}
    files = [path for path in folder.rglob("*") if path.is_file()]
    latest = max((path.stat().st_mtime for path in files), default=None)
    return {
        "count": len(files),
        "bytes": sum(path.stat().st_size for path in files),
        "latest_at": (datetime.fromtimestamp(latest, timezone.utc)
                      .isoformat(timespec="seconds") if latest else None),
    }


def dead_code_candidates(root: Path, limit: int = 25) -> dict:
    """Fonctions Python définies mais jamais référencées dans le code livré.

    Candidats à décider seulement : routes Flask, hooks et points d'entrée
    connus sont exclus. Aucune suppression automatique.
    """
    corpus_parts = []
    definitions: list[tuple[str, str, int]] = []
    for path in _code_files(root):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        corpus_parts.append(text)
        if path.suffix != ".py":
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                decorators = " ".join(ast.unparse(item) for item in node.decorator_list)
                if any(marker in decorators for marker in
                       ("route", ".get(", ".post(", ".put(", ".delete(",
                        "before_request", "after_request", "errorhandler",
                        "context_processor", "template_filter", "cli.command")):
                    continue
                if node.name in {"main", "init_schema", "register", "mount"}:
                    continue
                definitions.append((node.name, str(path.relative_to(root)), node.lineno))
    word_counts = Counter(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", "\n".join(corpus_parts)))
    candidates = []
    for name, path, line in definitions:
        uses = word_counts.get(name, 0)
        if uses <= 1:  # la définition elle-même, aucun usage trouvé
            candidates.append({"name": name, "file": path, "line": line})
    return {
        "candidates": candidates[:limit],
        "candidates_total": len(candidates),
        "removed": [],
        "note": ("Inventaire seulement : aucun candidat n'est supprimé sur "
                 "simple suspicion. Suppression uniquement après preuve "
                 "d'inutilisation (recherche d'usages + tests verts), par "
                 "petits commits réversibles."),
    }


def health_report(root: Path, url_map, *, app_version: str, core_version: str,
                  plugins: list[dict], espaces: list[dict]) -> dict:
    """Rapport complet pour la page Santé / monitoring (super-admin)."""
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "app_version": app_version,
        "core_version": core_version,
        "plugins": plugins,
        "process_started_at": PROCESS_STARTED_AT.isoformat(timespec="seconds"),
        "uptime_seconds": int(time.monotonic() - _PROCESS_STARTED_MONOTONIC),
        "last_deployment_note": ("Démarrage du processus = dernier déploiement "
                                 "ou redémarrage connu de l'application."),
        "code": code_stats(root),
        "routes": routes_stats(url_map),
        "timings": timings_summary(),
        "espaces": espaces,
        "dead_code": dead_code_candidates(root),
    }


def report_markdown(report: dict) -> str:
    """Rapport technique daté, exportable en Markdown."""
    lines = [
        "# GestiMénage — rapport technique",
        "",
        f"- Généré le : {report['generated_at']}",
        f"- Version application : {report['app_version']} (cœur {report['core_version']})",
        f"- Processus démarré le : {report['process_started_at']} "
        f"(uptime {report['uptime_seconds']} s)",
        "- Plugins : " + ", ".join(
            f"{item['id']} {item['version']}" for item in report["plugins"]),
        "",
        "## Code",
        "",
        f"- {report['code']['total_lines']} lignes dans "
        f"{report['code']['total_files']} fichiers (hors tests)",
    ]
    for kind, count in report["code"]["lines_by_type"].items():
        lines.append(f"- {kind} : {count} lignes")
    lines += ["", "Plus gros fichiers :", ""]
    for item in report["code"]["largest_files"][:10]:
        lines.append(f"- `{item['path']}` : {item['lines']} lignes, {item['bytes']} octets")
    lines += ["", "## Routes / API", "",
              f"- {report['routes']['total']} routes au total"]
    for domain, count in report["routes"]["by_domain"].items():
        lines.append(f"- `{domain}` : {count}")
    timings = report["timings"]
    lines += ["", "## Temps de réponse (application, fenêtre récente)", "",
              f"- Requêtes mesurées : {timings['requests_total']} "
              f"({timings['samples']} échantillons conservés)",
              f"- Médiane : {timings['median_ms']} ms · p95 : {timings['p95_ms']} ms",
              "", "Routes les plus lentes (p95) :", ""]
    for item in timings["slowest_routes"][:10]:
        lines.append(f"- `{item['route']}` : médiane {item['median_ms']} ms, "
                     f"p95 {item['p95_ms']} ms, max {item['max_ms']} ms "
                     f"({item['count']} requêtes)")
    if timings["recent_errors"]:
        lines += ["", "Erreurs récentes (5xx, sans données sensibles) :", ""]
        for item in timings["recent_errors"]:
            lines.append(f"- {item['at']} · `{item['route']}` · {item['status']}")
    lines += ["", "## Espaces / bases / sauvegardes", ""]
    for espace in report["espaces"]:
        base = espace["database"]
        lines.append(
            f"- {espace['cle']} : base {base['bytes']} octets, "
            f"{base.get('rows_total', 0)} lignes dans "
            f"{base.get('tables_total', 0)} tables ; sauvegardes "
            f"{espace['backups']['count']} (dernière : "
            f"{espace['backups']['latest_at'] or 'aucune'}) ; "
            f"dernier export journalisé : {base.get('last_export_at') or 'aucun'}")
    dead = report["dead_code"]
    lines += ["", "## Code mort", "",
              f"- Candidats inventoriés : {dead['candidates_total']} "
              "(à décider, rien supprimé automatiquement)"]
    for item in dead["candidates"]:
        lines.append(f"- `{item['name']}` — {item['file']}:{item['line']}")
    lines += ["", dead["note"], "", timings["note"], ""]
    return "\n".join(lines)

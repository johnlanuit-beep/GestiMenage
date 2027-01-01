"""Routes du plugin Documents intégré au shell.

Fragment + API JSON ; la logique et le chiffrement vivent dans
``documents_chiffres.py`` (noyau racine). Aucune écriture directe
dans les tables du cœur : les fiches rattachées sont lues pour
valider le rattachement, jamais modifiées ici.

Gardes, dans l'ordre : module activé pour le foyer, démo en lecture
seule (aucune écriture, aucun téléchargement, aucune clé touchée),
visibilité « gestionnaire uniquement ». Écritures, téléchargement,
export et effacement sont journalisés dans le journal d'audit du
noyau (même transaction pour les écritures), sans contenu, sans
clé, sans nom de fichier sensible au-delà de l'intitulé consigné.
"""

from __future__ import annotations

import json
from pathlib import Path

from flask import Blueprint, Response, jsonify, render_template, request

import documents_chiffres as docs

MODULE_ID = "documents"


def create_blueprint(context):
    base_dir = Path(__file__).resolve().parent
    blueprint = Blueprint(
        "documents", __name__,
        template_folder=str(base_dir / "templates"),
        static_folder=str(base_dir / "static"),
        static_url_path="/modules/documents/static",
    )

    def _guard(db):
        if context.module_enabled(db, MODULE_ID):
            return None
        return jsonify(
            error="L'option Documents n'est pas activée pour ce foyer. "
                  "Activez-la dans Paramètres > Plugins.",
            module_disabled=True,
        ), 403

    def _user():
        try:
            return context.current_user() or {}
        except Exception:
            return {}

    def _role():
        return str(_user().get("role") or "")

    def _actor():
        return str(_user().get("email") or "") or "Gestionnaire"

    def _write_guard(db):
        blocked = _guard(db)
        if blocked:
            return blocked
        if context.demo_mode():
            return jsonify(
                error="Mode démo — lecture seule : aucun document "
                      "n'est déposé ni modifié dans la démonstration.",
                demo_readonly=True), 403
        return None

    def _kek(db):
        """Clé du foyer ; jamais en démo (aucune clé réelle touchée)."""
        if context.demo_mode():
            raise docs.DocumentsError(
                "Mode démo : aucun fichier réel, aucune clé utilisée.")
        key_dir = None
        getter = getattr(context, "documents_key_dir", None)
        if callable(getter):
            key_dir = getter()
        return docs.load_or_create_kek(
            key_dir,
            existing_files=docs.file_count(db, context.household_id()))

    def _audit(db, action, item, before=None, after=None):
        context.audit_log(
            db, "documents", action, "document",
            (item or {}).get("id", ""), (item or {}).get("title", ""),
            before=before, after=after)

    def _summary(item):
        if not item:
            return None
        return {key: item.get(key) for key in
                ("title", "doc_type", "reference", "expiry_date",
                 "visibility", "archived_at")}

    def _payload(db):
        household_id = context.household_id()
        demo = context.demo_mode()
        key_status = ({"available": False, "source": "démo",
                       "fingerprint": "", "error": ""}
                      if demo else docs.kek_status(
                          getattr(context, "documents_key_dir",
                                  lambda: None)(),
                          existing_files=docs.file_count(db, household_id)))
        return {
            "demo_mode": demo,
            "summary": docs.summary(db, household_id, role=_role(),
                                    demo=demo),
            "documents": docs.list_documents(
                db, household_id, role=_role(), demo=demo,
                include_archived=True),
            "doc_types": list(docs.DOC_TYPES),
            "visibilities": docs.VISIBILITIES,
            "link_options": docs.link_options(db, household_id),
            "link_types": {key: value[0]
                           for key, value in docs.LINK_TYPES.items()},
            "key_status": key_status,
            "limits": {
                "max_file_bytes": docs.MAX_FILE_BYTES,
                "quota_bytes": docs.quota_bytes(),
                "accepted": sorted(docs.FILE_TYPES),
                "algo": docs.ALGO,
            },
        }

    @blueprint.get("/api/modules/documents/view")
    def documents_view():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
        return render_template("documents/fragment.html")

    @blueprint.get("/api/modules/documents")
    def documents_list():
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            return jsonify(_payload(db))

    @blueprint.post("/api/modules/documents")
    def documents_create():
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _write_guard(db)
            if blocked:
                return blocked
            try:
                item = docs.create_document(
                    db, context.household_id(), data, actor=_actor())
            except docs.DocumentsError as exc:
                return jsonify(error=str(exc)), 400
            _audit(db, "creation", item, after=_summary(item))
            return jsonify(document=item), 201

    @blueprint.put("/api/modules/documents/<int:document_id>")
    def documents_update(document_id):
        data = request.get_json(silent=True) or {}
        with context.connect_db() as db:
            blocked = _write_guard(db)
            if blocked:
                return blocked
            before = docs.get_document(db, context.household_id(),
                                       document_id, role=_role())
            if before is None:
                return jsonify(error="Document introuvable."), 404
            try:
                item = docs.update_document(
                    db, context.household_id(), document_id, data)
            except docs.DocumentsError as exc:
                return jsonify(error=str(exc)), 400
            _audit(db, "modification", item, before=_summary(before),
                   after=_summary(item))
            return jsonify(document=item)

    @blueprint.post("/api/modules/documents/<int:document_id>/archive")
    def documents_archive(document_id):
        data = request.get_json(silent=True) or {}
        archived = data.get("archived") is not False
        with context.connect_db() as db:
            blocked = _write_guard(db)
            if blocked:
                return blocked
            if docs.get_document(db, context.household_id(), document_id,
                                 role=_role()) is None:
                return jsonify(error="Document introuvable."), 404
            item = docs.archive_document(db, context.household_id(),
                                         document_id, archived)
            _audit(db, "archivage" if archived else "desarchivage", item,
                   after=_summary(item))
            return jsonify(document=item)

    @blueprint.delete("/api/modules/documents/<int:document_id>")
    def documents_delete(document_id):
        with context.connect_db() as db:
            blocked = _write_guard(db)
            if blocked:
                return blocked
            if docs.get_document(db, context.household_id(), document_id,
                                 role=_role()) is None:
                return jsonify(error="Document introuvable."), 404
            removed = docs.delete_document(db, context.household_id(),
                                           document_id)
            _audit(db, "suppression", removed,
                   before={"title": removed["title"],
                           "doc_type": removed["doc_type"],
                           "had_file": removed["had_file"]})
            return jsonify(deleted=removed)

    @blueprint.post("/api/modules/documents/<int:document_id>/file")
    def documents_upload(document_id):
        upload = request.files.get("file") if request.files else None
        if upload is None or not upload.filename:
            return jsonify(error="Choisissez un fichier à déposer."), 400
        # Lecture bornée : limite + 1 octet pour détecter le dépassement
        # sans charger un fichier énorme en mémoire.
        content = upload.stream.read(docs.MAX_FILE_BYTES + 1)
        with context.connect_db() as db:
            blocked = _write_guard(db)
            if blocked:
                return blocked
            if docs.get_document(db, context.household_id(), document_id,
                                 role=_role()) is None:
                return jsonify(error="Document introuvable."), 404
            try:
                kek, _source = _kek(db)
                item = docs.attach_file(
                    db, context.household_id(), document_id, kek,
                    upload.filename, content, actor=_actor())
            except docs.DocumentsError as exc:
                return jsonify(error=str(exc)), 400
            _audit(db, "depot_fichier", item, after={
                "filename": item["file"]["filename"],
                "size_bytes": item["file"]["size_bytes"],
                "version": item["file"]["version"], "algo": docs.ALGO})
            return jsonify(document=item), 201

    @blueprint.get("/api/modules/documents/<int:document_id>/file")
    def documents_download(document_id):
        with context.connect_db() as db:
            blocked = _guard(db)
            if blocked:
                return blocked
            if context.demo_mode():
                return jsonify(
                    error="Mode démo : les documents sont fictifs, "
                          "aucun fichier n'est téléchargeable.",
                    demo_readonly=True), 403
            if docs.get_document(db, context.household_id(), document_id,
                                 role=_role()) is None:
                return jsonify(error="Document introuvable."), 404
            try:
                kek, _source = _kek(db)
                item, content = docs.read_file(
                    db, context.household_id(), document_id, kek)
            except docs.DocumentsError as exc:
                return jsonify(error=str(exc)), 400
            if content is None:
                return jsonify(
                    error="Ce document est au registre sans fichier "
                          "hébergé (lieu de conservation consigné)."), 404
            _audit(db, "telechargement", item, after={
                "filename": item["file"]["filename"],
                "size_bytes": item["file"]["size_bytes"]})
            db.commit()
            filename = docs.safe_filename(item["file"]["filename"])
            response = Response(content, mimetype=item["file"]["mime"])
            response.headers["Content-Disposition"] = (
                f'attachment; filename="{filename}"')
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Cache-Control"] = "no-store"
            response.headers["Content-Length"] = str(len(content))
            return response

    @blueprint.post("/api/modules/documents/export")
    def documents_export():
        data = request.get_json(silent=True) or {}
        if data.get("confirm") != "EXPORTER":
            return jsonify(
                error="Export déchiffré : confirmation explicite "
                      "requise (confirm = EXPORTER)."), 400
        with context.connect_db() as db:
            blocked = _write_guard(db)
            if blocked:
                return blocked
            try:
                kek, _source = _kek(db)
                content, manifest = docs.export_zip(
                    db, context.household_id(), kek, role=_role())
            except docs.DocumentsError as exc:
                return jsonify(error=str(exc)), 400
            _audit(db, "export", {"id": "", "title": "Export documents"},
                   after={"documents": len(manifest["documents"]),
                          "format": manifest["format"]})
            db.commit()
            response = Response(content, mimetype="application/zip")
            response.headers["Content-Disposition"] = (
                'attachment; filename="gestimenage-documents.zip"')
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Cache-Control"] = "no-store"
            response.headers["Content-Length"] = str(len(content))
            return response

    # Anciennes adresses éventuelles -> vue intégrée (jamais autonome).
    @blueprint.get("/documents")
    @blueprint.get("/documents/<path:_rest>")
    def documents_legacy(_rest=""):
        from flask import redirect
        return redirect("/#module/documents")

    return blueprint

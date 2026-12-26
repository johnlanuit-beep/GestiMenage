"""Synchronisation de l’analyse fonctionnelle avec le code.

Ces tests échouent dès qu’un écran, une route API, une table SQL, une catégorie,
une variable de courrier ou un test a changé sans que le document ait été
régénéré. Pour corriger : lancer `python tools/generer_analyse.py`.
"""

import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
MD_PATH = ROOT / "docs" / "ANALYSE-FONCTIONNELLE.md"
PDF_PATH = ROOT / "docs" / "ANALYSE-FONCTIONNELLE.pdf"
GENERATOR = ROOT / "tools" / "generer_analyse.py"


class DocumentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.markdown = MD_PATH.read_text(encoding="utf-8")

    def test_analysis_matches_source_code(self):
        """Les blocs automatiques du document correspondent au code courant."""
        self.assertTrue(GENERATOR.exists(), "Générateur de documentation manquant.")
        result = subprocess.run(
            [sys.executable, str(GENERATOR), "--check"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        self.assertEqual(
            result.returncode, 0,
            "L’analyse fonctionnelle n’est plus synchronisée avec le code.\n"
            "Lancer : python tools/generer_analyse.py\n"
            f"Sortie : {result.stdout}{result.stderr}",
        )

    def test_pdf_is_present_and_valid(self):
        self.assertTrue(PDF_PATH.exists(), "PDF de l’analyse fonctionnelle manquant.")
        content = PDF_PATH.read_bytes()
        self.assertTrue(content.startswith(b"%PDF-"), "Le fichier PDF ne commence pas par %PDF-.")
        self.assertGreater(len(content), 20_000, "Le PDF semble vide ou tronqué.")

    def test_markdown_contains_key_sections_and_glossary(self):
        for heading in (
            "# Analyse fonctionnelle de GestiMénage",
            "## 1. Présentation générale",
            "## 2. Glossaire",
            "## 5. Fonctionnalités détaillées",
            "## 6. Règles de gestion transverses",
            "## 7. Modèle de données",
            "## 8. API REST",
            "## 9. Sécurité applicative",
            "## 12. Maintenance de ce document",
            "## 13. Journal des évolutions",
            "## Annexe C — Catalogue des tests",
        ):
            self.assertIn(heading, self.markdown, f"Section absente du document : {heading}")
        # Les notions récentes (validation, édition, mois préparé) sont documentées.
        for term in (
            "**Opération à valider**", "**Validation**", "**Mois préparé**",
            "**Préparer le mois suivant**", "**Récurrence (modèle récurrent)**",
        ):
            self.assertIn(term, self.markdown, f"Terme du glossaire absent : {term}")

    def test_auto_blocks_are_filled(self):
        self.assertNotIn("Génération nécessaire", self.markdown)
        for marker in ("CONSTATS", "VIEWS", "CATEGORIES", "TABLES", "ROUTES", "VARIABLES", "TESTS"):
            start = f"<!-- AUTO:{marker}:START -->"
            end = f"<!-- AUTO:{marker}:END -->"
            self.assertIn(start, self.markdown)
            self.assertIn(end, self.markdown)
            block = self.markdown.split(start, 1)[1].split(end, 1)[0]
            self.assertGreater(len(block.strip()), 60, f"Bloc AUTO:{marker} vide.")


if __name__ == "__main__":
    unittest.main()

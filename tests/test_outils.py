"""Boîte à outils : les calculs sont EXÉCUTÉS, pas seulement relus dans le code.

Un test qui vérifie la présence d’une fonction dans `app.js` laisse passer une
fonction qui compile mais calcule faux. Ici, les fonctions de la calculatrice
sont extraites du fichier puis exécutées par Node, et leurs résultats comparés.
"""

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_JS = ROOT / "static" / "js" / "app.js"


def extract_function(source: str, name: str) -> str:
    """Texte complet d’une fonction, délimité par comptage d’accolades."""
    start = source.index(f"function {name}(")
    depth = 0
    seen = False
    position = start
    while position < len(source):
        character = source[position]
        if character == "{":
            depth += 1
            seen = True
        elif character == "}":
            depth -= 1
            if seen and depth == 0:
                return source[start:position + 1]
        position += 1
    raise AssertionError(f"Fonction {name} non fermée dans app.js")


class ToolboxCalculatorTests(unittest.TestCase):
    """La calculatrice de la boîte à outils donne le bon résultat."""

    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        source = APP_JS.read_text(encoding="utf-8")
        cls.code = "\n".join([extract_function(source, "toolNumber"),
                              extract_function(source, "toolEvaluateExpression")])

    def _run(self, expressions: list[str]) -> list:
        harness = self.code + "\n" + """
const entrees = JSON.parse(process.env.TOOL_EXPRESSIONS);
const sorties = entrees.map((texte) => {
  try {
    return { valeur: toolEvaluateExpression(texte) };
  } catch (erreur) {
    return { erreur: erreur.message };
  }
});
console.log(JSON.stringify(sorties));
"""
        environ = dict(os.environ, TOOL_EXPRESSIONS=json.dumps(expressions),
                       PYTHONIOENCODING="utf-8")
        process = subprocess.run(
            [self.node, "-e", harness],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", env=environ,
        )
        # Un rouge de montage (Node absent, code mal extrait) ressemble à un rouge
        # de logique : on lit le message avant de conclure.
        self.assertEqual(process.returncode, 0,
                         f"Le harnais Node a échoué :\n{process.stderr}\n{process.stdout}")
        sorties = json.loads(process.stdout.strip().splitlines()[-1])
        self.assertEqual(len(sorties), len(expressions), "Toutes les expressions doivent être mesurées")
        return sorties

    def setUp(self):
        if not self.node:
            self.skipTest("Node est requis pour exécuter la calculatrice")

    def test_priorites_et_parentheses(self):
        cas = ["2+3*4", "(2+3)*4", "10/4", "7-2-1", "2*(3+4)/7", " 12 ", "3×4", "9÷2", "5−3"]
        attendus = [14, 20, 2.5, 4, 2, 12, 12, 4.5, 2]
        sorties = self._run(cas)
        for expression, sortie, attendu in zip(cas, sorties, attendus):
            with self.subTest(expression=expression):
                self.assertIn("valeur", sortie, f"{expression} : {sortie}")
                self.assertAlmostEqual(sortie["valeur"], attendu, places=6)

    def test_signes_decimale_et_erreurs(self):
        sorties = self._run(["-5+2", "-(3+4)", "1,5+1,25", "abc", "", "2/0", "(2+3", "2)"])
        self.assertAlmostEqual(sorties[0]["valeur"], -3.0, places=6)
        self.assertAlmostEqual(sorties[1]["valeur"], -7.0, places=6)
        self.assertAlmostEqual(sorties[2]["valeur"], 2.75, places=6)
        # Une expression vide ne donne rien plutôt qu’un zéro trompeur.
        self.assertIsNone(sorties[4]["valeur"])
        # Les erreurs sont bien des exceptions (jamais un résultat silencieux).
        for sortie in sorties[5:]:
            self.assertIn("erreur", sortie, f"Une erreur était attendue : {sortie}")

    def test_conversion_des_saisies(self):
        harness = self.code + """
console.log(JSON.stringify([
  toolNumber('12,5'), toolNumber(' 7 '), toolNumber('abc'),
  toolNumber('abc', 3), toolNumber(null, 4), toolNumber('', 5),
]));
"""
        process = subprocess.run(
            [self.node, "-e", harness], cwd=str(ROOT),
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(process.returncode, 0, f"Harnais Node :\n{process.stderr}")
        valeurs = json.loads(process.stdout.strip().splitlines()[-1])
        # Une saisie vide ou illisible retombe sur la valeur de repli (0 par défaut).
        self.assertEqual(valeurs, [12.5, 7, 0, 3, 4, 5])

    def test_boite_a_outils_presente_et_sans_reseau(self):
        source = APP_JS.read_text(encoding="utf-8")
        for marker in ("function toolCalculatorHtml", "function toolDatesHtml",
                       "function toolSavingsHtml", "function toolPercentHtml",
                       "function toolNotesHtml", "function openToolWindow",
                       "function loadAlerts", "function renderAdvice"):
            self.assertIn(marker, source)
        # Les outils sont locaux : aucun appel à l’API depuis leurs fonctions.
        for name in ("toolCalculatorHtml", "toolDatesHtml", "toolSavingsHtml",
                     "toolPercentHtml", "toolNotesHtml"):
            body = extract_function(source, name)
            self.assertNotIn("api(", body, f"{name} ne doit pas appeler le serveur")


if __name__ == "__main__":
    unittest.main()

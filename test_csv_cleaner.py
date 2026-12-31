import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from csv_cleaner import clean, decode, normalize_header, sniff_delimiter


class CleanTests(unittest.TestCase):
    def test_semicolon_brazilian_csv_with_mess(self):
        text = (
            "Nome Completo;E-mail;Cidade\n"
            " Ana Silva ;ana@exemplo.com;Uberlândia\n"
            "Ana Silva;ana@exemplo.com;Uberlândia\n"      # duplicada após aparar
            "\n"                                          # linha vazia
            "Bruno Costa;bruno@exemplo.com\n"             # falta coluna
            "Carla Dias;carla@exemplo.com;Goiânia;extra\n"  # sobra coluna
        )
        rows, report = clean(text)
        self.assertEqual(report.delimiter, ";")
        self.assertEqual(rows[0], ["nome_completo", "e_mail", "cidade"])
        self.assertEqual(rows[1:], [
            ["Ana Silva", "ana@exemplo.com", "Uberlândia"],
            ["Bruno Costa", "bruno@exemplo.com", ""],
            ["Carla Dias", "carla@exemplo.com", "Goiânia"],
        ])
        self.assertEqual(report.duplicate_rows_removed, 1)
        self.assertEqual(report.empty_rows_removed, 1)
        self.assertEqual(report.ragged_rows_fixed, 2)
        self.assertGreaterEqual(report.cells_trimmed, 1)

    def test_quoted_field_with_delimiter_and_newline_survives(self):
        text = 'nome,obs\nAna,"pagou, atrasado\nmas pagou"\nBruno,ok\n'
        rows, report = clean(text)
        self.assertEqual(report.delimiter, ",")
        self.assertEqual(rows[1], ["Ana", "pagou, atrasado\nmas pagou"])
        self.assertEqual(report.rows_out, 2)

    def test_keep_duplicates_and_headers(self):
        text = "Nome;Nome\nAna;Ana\nAna;Ana\n"
        rows, _ = clean(text, normalize_headers=False, dedupe=False)
        self.assertEqual(rows[0], ["Nome", "Nome_2"])
        self.assertEqual(len(rows), 3)

    def test_drop_empty_columns(self):
        text = "nome,obs,apelido\nAna,,aninha\nBruno,,brunao\n"
        rows, report = clean(text, drop_empty_columns=True)
        self.assertEqual(rows[0], ["nome", "apelido"])
        self.assertEqual(report.empty_columns_dropped, ["obs"])

    def test_empty_header_gets_positional_name(self):
        rows, _ = clean("nome,,cidade\nAna,x,Uberlândia\n")
        self.assertEqual(rows[0], ["nome", "coluna_2", "cidade"])


class HelperTests(unittest.TestCase):
    def test_decode_bom_and_latin1_fallback(self):
        text, encoding = decode("nome\nJosé\n".encode("utf-8-sig"))
        self.assertEqual((text.splitlines()[1], encoding), ("José", "utf-8-sig"))
        text, encoding = decode("nome\nJosé\n".encode("latin-1"))
        self.assertEqual((text.splitlines()[1], encoding), ("José", "latin-1"))

    def test_sniff_tab_and_pipe(self):
        self.assertEqual(sniff_delimiter("a\tb\tc\n1\t2\t3\n"), "\t")
        self.assertEqual(sniff_delimiter("a|b|c\n1|2|3\n"), "|")

    def test_normalize_header_strips_accents(self):
        self.assertEqual(normalize_header("Endereço (rua)", 0), "endereco_rua")
        self.assertEqual(normalize_header("  ", 2), "coluna_3")


if __name__ == "__main__":
    unittest.main()

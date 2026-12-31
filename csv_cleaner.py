#!/usr/bin/env python3
"""Limpa um CSV bagunçado sem você abrir planilha nenhuma.

Detecta codificação e delimitador, apara espaços, remove linhas vazias e
duplicadas, conserta linha com coluna faltando ou sobrando e normaliza o
cabeçalho — com relatório do que foi mexido, para você auditar antes de
confiar no arquivo de saída.

Só biblioteca padrão. Uso:
    python csv_cleaner.py entrada.csv saida.csv
    python csv_cleaner.py entrada.csv --check --json
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import tempfile
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

DELIMITERS = [",", ";", "\t", "|"]


@dataclass
class Report:
    encoding: str = ""
    delimiter: str = ""
    rows_in: int = 0
    rows_out: int = 0
    empty_rows_removed: int = 0
    duplicate_rows_removed: int = 0
    ragged_rows_fixed: int = 0
    cells_trimmed: int = 0
    empty_columns_dropped: list[str] = field(default_factory=list)
    headers_in: list[str] = field(default_factory=list)
    headers_out: list[str] = field(default_factory=list)


def decode(raw: bytes) -> tuple[str, str]:
    """UTF-8 (com ou sem BOM) primeiro; Latin-1 como último recurso.

    Latin-1 nunca falha — todo byte é um caractere válido —, então ele é o
    fallback seguro para o CSV exportado de sistema antigo. O relatório diz
    qual codificação foi usada para você não descobrir pelo mojibake depois.
    """
    for encoding in ("utf-8-sig", "utf-8"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1"), "latin-1"


def sniff_delimiter(sample: str) -> str:
    """Escolhe o delimitador mais consistente entre as primeiras linhas.

    Conta ocorrências fora de aspas por linha e premia quem aparece o mesmo
    número de vezes em quase todas. Contar no arquivo inteiro erra quando um
    campo de texto livre está cheio de vírgulas.
    """
    lines = [line for line in sample.splitlines() if line.strip()][:20]
    if not lines:
        return ","
    try:
        dialect = csv.Sniffer().sniff("\n".join(lines), delimiters="".join(DELIMITERS))
        return dialect.delimiter
    except csv.Error:
        pass
    best, best_score = ",", -1.0
    for delimiter in DELIMITERS:
        counts = [line.count(delimiter) for line in lines]
        present = [c for c in counts if c > 0]
        if not present:
            continue
        mode, frequency = Counter(present).most_common(1)[0]
        score = frequency / len(lines) * mode
        if score > best_score:
            best, best_score = delimiter, score
    return best


def normalize_header(name: str, position: int) -> str:
    """'Nome Completo ' -> 'nome_completo'; vazio vira 'coluna_N'."""
    text = unicodedata.normalize("NFKD", name.strip().lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return text or f"coluna_{position + 1}"


def dedupe_headers(headers: list[str]) -> list[str]:
    """Cabeçalho repetido ganha sufixo: nome, nome_2, nome_3."""
    seen: Counter[str] = Counter()
    result = []
    for header in headers:
        seen[header] += 1
        result.append(header if seen[header] == 1 else f"{header}_{seen[header]}")
    return result


def clean(
    text: str,
    *,
    delimiter: str | None = None,
    normalize_headers: bool = True,
    dedupe: bool = True,
    drop_empty_columns: bool = False,
) -> tuple[list[list[str]], Report]:
    report = Report()
    report.delimiter = delimiter or sniff_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=report.delimiter)
    rows = list(reader)
    if not rows:
        return [], report

    header, body = rows[0], rows[1:]
    report.rows_in = len(body)
    report.headers_in = [h.strip() for h in header]
    width = len(header)

    cleaned: list[list[str]] = []
    seen_rows: set[tuple[str, ...]] = set()
    for row in body:
        if not row or all(not cell.strip() for cell in row):
            report.empty_rows_removed += 1
            continue
        if len(row) != width:
            report.ragged_rows_fixed += 1
            row = (row + [""] * width)[:width]
        trimmed = [cell.strip() for cell in row]
        report.cells_trimmed += sum(1 for a, b in zip(row, trimmed) if a != b)
        key = tuple(trimmed)
        if dedupe and key in seen_rows:
            report.duplicate_rows_removed += 1
            continue
        seen_rows.add(key)
        cleaned.append(trimmed)

    headers = [h.strip() for h in header]
    if normalize_headers:
        headers = [normalize_header(h, i) for i, h in enumerate(headers)]
    else:
        headers = [h or f"coluna_{i + 1}" for i, h in enumerate(headers)]
    headers = dedupe_headers(headers)

    if drop_empty_columns and cleaned:
        keep = [i for i in range(width) if any(row[i] for row in cleaned)]
        report.empty_columns_dropped = [headers[i] for i in range(width) if i not in keep]
        headers = [headers[i] for i in keep]
        cleaned = [[row[i] for i in keep] for row in cleaned]

    report.headers_out = headers
    report.rows_out = len(cleaned)
    return [headers, *cleaned], report


def write_csv(path: Path, rows: list[list[str]], delimiter: str) -> None:
    """Escrita atômica: temporário no mesmo diretório + rename.

    Se o processo morrer no meio, o arquivo de destino continua sendo o
    antigo inteiro — nunca um CSV pela metade que o próximo script lê como
    se estivesse completo.
    """
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            csv.writer(handle, delimiter=delimiter, lineterminator="\n").writerows(rows)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def render_report(report: Report) -> str:
    delimiter = {"\t": "tab"}.get(report.delimiter, report.delimiter)
    lines = [
        f"codificação: {report.encoding} · delimitador: {delimiter!r}",
        f"linhas: {report.rows_in} -> {report.rows_out}",
        f"  vazias removidas: {report.empty_rows_removed}",
        f"  duplicadas removidas: {report.duplicate_rows_removed}",
        f"  com coluna faltando/sobrando, consertadas: {report.ragged_rows_fixed}",
        f"  células com espaço aparado: {report.cells_trimmed}",
    ]
    if report.empty_columns_dropped:
        lines.append(f"  colunas vazias descartadas: {', '.join(report.empty_columns_dropped)}")
    if report.headers_in != report.headers_out:
        lines.append(f"cabeçalho: {report.headers_in} -> {report.headers_out}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Limpa um CSV bagunçado e mostra exatamente o que mexeu."
    )
    parser.add_argument("input", help="CSV de entrada")
    parser.add_argument("output", nargs="?", help="CSV de saída (omitir com --check)")
    parser.add_argument("--check", action="store_true",
                        help="só analisa e mostra o relatório, sem escrever arquivo")
    parser.add_argument("--delimiter", help="força o delimitador (padrão: detectar)")
    parser.add_argument("--keep-headers", action="store_true",
                        help="não normaliza o cabeçalho (só apara e desduplica)")
    parser.add_argument("--keep-duplicates", action="store_true",
                        help="mantém linhas duplicadas")
    parser.add_argument("--drop-empty-columns", action="store_true",
                        help="descarta coluna que está vazia em todas as linhas")
    parser.add_argument("--out-delimiter", default=",",
                        help="delimitador da saída (padrão: vírgula)")
    parser.add_argument("--force", action="store_true",
                        help="sobrescreve a saída se ela já existir")
    parser.add_argument("--json", action="store_true", help="relatório em JSON")
    args = parser.parse_args(argv)

    source = Path(args.input)
    if not source.is_file():
        print(f"erro: arquivo não encontrado: {source}", file=sys.stderr)
        return 2
    if not args.check and not args.output:
        print("erro: informe a saída ou use --check", file=sys.stderr)
        return 2
    if args.delimiter and len(args.delimiter) != 1:
        print("erro: --delimiter aceita um caractere só", file=sys.stderr)
        return 2

    text, encoding = decode(source.read_bytes())
    rows, report = clean(
        text,
        delimiter=args.delimiter,
        normalize_headers=not args.keep_headers,
        dedupe=not args.keep_duplicates,
        drop_empty_columns=args.drop_empty_columns,
    )
    report.encoding = encoding
    if not rows:
        print("erro: CSV vazio, nem cabeçalho tem", file=sys.stderr)
        return 2

    if not args.check:
        destination = Path(args.output)
        if destination.resolve() == source.resolve():
            print("erro: saída igual à entrada; o original fica intacto, "
                  "escolha outro nome", file=sys.stderr)
            return 2
        if destination.exists() and not args.force:
            print(f"erro: {destination} já existe (use --force para sobrescrever)",
                  file=sys.stderr)
            return 2
        write_csv(destination, rows, args.out_delimiter)

    print(json.dumps(asdict(report), ensure_ascii=False, indent=2)
          if args.json else render_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

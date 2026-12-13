import csv
import os
import shutil

def combine_csv_files(input_files, output_file):
    """
    Combines multiple CSV files into one, keeping only the header of the first file.

    Args:
        input_files (list): List of input CSV file paths.
        output_file (str): Path to the output CSV file.
    """
    if not input_files:
        print("No input files provided.")
        return
    
    with open(output_file, mode='w', newline='', encoding='utf-8') as outfile:
        writer = None
        for idx, file in enumerate(input_files):
            with open(file, mode='r', newline='', encoding='utf-8-sig') as infile:
                reader = csv.reader(infile)
                header = next(reader)  # Read the header from the current file
                
                # Initialize the writer with the header from the first file
                if idx == 0:
                    writer = csv.writer(outfile)
                    writer.writerow(header)
                
                # Write the remaining rows
                for row in reader:
                    writer.writerow(row)
    
    print(f"Combined files saved to {output_file}")


def append_csv_files(input_files, output_file):
    """
    Appends the rows of input CSV files to output_file, skipping any row that is
    already in it (or was appended earlier in this run). Each input's header row
    is dropped. If output_file doesn't exist or is empty, it is created with the
    first input file's header.

    Args:
        input_files (list): List of input CSV file paths.
        output_file (str): Path to the CSV file to append to.

    Returns:
        tuple: (rows_added, rows_skipped)
    """
    seen = set()
    has_content = os.path.exists(output_file) and os.path.getsize(output_file) > 0
    if has_content:
        with open(output_file, mode='r', newline='', encoding='utf-8-sig') as existing:
            reader = csv.reader(existing)
            next(reader, None)  # Skip the header
            seen.update(tuple(row) for row in reader)
        # Make sure appended rows start on a new line
        with open(output_file, mode='rb') as existing:
            existing.seek(-1, os.SEEK_END)
            needs_newline = existing.read(1) not in (b'\n', b'\r')
    else:
        needs_newline = False

    added = skipped = 0
    with open(output_file, mode='a', newline='', encoding='utf-8') as outfile:
        if needs_newline:
            outfile.write('\r\n')
        writer = csv.writer(outfile)
        for idx, file in enumerate(input_files):
            with open(file, mode='r', newline='', encoding='utf-8-sig') as infile:
                reader = csv.reader(infile)
                header = next(reader)
                if idx == 0 and not has_content:
                    writer.writerow(header)
                for row in reader:
                    key = tuple(row)
                    if key in seen:
                        skipped += 1
                        continue
                    seen.add(key)
                    writer.writerow(row)
                    added += 1

    print(f"Appended {added} row(s) to {output_file}, skipped {skipped} already present")
    return added, skipped

class _RawLines:
    """Line iterator that remembers the raw text csv.reader consumed for the current record."""

    def __init__(self, f):
        self.f = f
        self.buf = []

    def __iter__(self):
        return self

    def __next__(self):
        line = next(self.f)
        self.buf.append(line)
        return line

    def take(self):
        raw = "".join(self.buf)
        self.buf.clear()
        return raw


def _fill(old, new):
    """old with its blank cells filled from new (non-blank values in old are kept)."""
    width = max(len(old), len(new))
    old = old + [""] * (width - len(old))
    new = new + [""] * (width - len(new))
    return [o if o.strip() else n for o, n in zip(old, new)]


def append_rows(header, rows, output_file, key_cols=None, fill_blanks=False):
    """
    Appends rows (lists of values) to output_file, skipping any row that is already
    in it or repeated in rows. If output_file doesn't exist or is empty, it is created
    with header; otherwise its header must equal header (ValueError if not).

    key_cols (column names) says what makes rows the same, e.g. date/race_id/horse,
    so a re-scraped runner whose details changed slightly isn't added twice.
    By default whole rows are compared.

    fill_blanks: when a row is already there, fill its empty cells from the new row
    (e.g. a comment or rating that wasn't available before). Existing values are never
    overwritten. This rewrites output_file (via a temporary file swapped in at the end);
    rows that don't change are copied exactly as they were.

    Returns:
        tuple: (rows_added, rows_updated, rows_skipped)
    """
    output_file = os.fspath(output_file)  # a Path works too
    rows = [["" if v is None else str(v) for v in row] for row in rows]
    idx = [header.index(c) for c in key_cols] if key_cols else range(len(header))

    def key(row):
        return tuple(row[i] if i < len(row) else "" for i in idx)

    # New rows by key; a key repeated in rows is merged into its first occurrence
    incoming = {}
    for row in rows:
        k = key(row)
        incoming[k] = _fill(incoming[k], row) if k in incoming else row

    has_content = os.path.exists(output_file) and os.path.getsize(output_file) > 0
    found, needs_update = set(), False
    if has_content:
        with open(output_file, mode='r', newline='', encoding='utf-8-sig') as existing:
            reader = csv.reader(existing)
            existing_header = [h.strip() for h in next(reader, [])]
            if existing_header != [h.strip() for h in header]:
                raise ValueError(f"{output_file} has different columns:\n"
                                 f"{', '.join(existing_header)}\n\nexpected:\n{', '.join(header)}")
            for old in reader:
                k = key(old)
                if k in incoming:
                    found.add(k)
                    if fill_blanks and not needs_update and _fill(old, incoming[k]) != old:
                        needs_update = True

    to_add = [row for k, row in incoming.items() if k not in found]
    skipped = len(rows) - len(to_add)
    if needs_update:
        updated, skipped = _rewrite_filled(output_file, incoming, key, to_add, skipped)
        return len(to_add), updated, skipped

    needs_newline = False
    if has_content:
        with open(output_file, mode='rb') as existing:
            existing.seek(-1, os.SEEK_END)
            needs_newline = existing.read(1) not in (b'\n', b'\r')
    with open(output_file, mode='a', newline='', encoding='utf-8') as outfile:
        if needs_newline:
            outfile.write('\r\n')
        writer = csv.writer(outfile)
        if not has_content:
            writer.writerow(header)
        writer.writerows(to_add)
    return len(to_add), 0, skipped


def _rewrite_filled(output_file, incoming, key, to_add, skipped):
    """Rewrite output_file with blanks filled from incoming, then to_add appended."""
    output_file = os.fspath(output_file)
    size = os.path.getsize(output_file)
    folder = os.path.dirname(os.path.abspath(output_file))
    if shutil.disk_usage(folder).free < size * 1.1 + 10_000_000:
        raise OSError(f"Not enough free disk space to rewrite {output_file} "
                      f"(needs about {size // 1_000_000} MB).")
    tmp = output_file + ".updating"
    updated = 0
    try:
        with open(output_file, mode='r', newline='', encoding='utf-8-sig') as src, \
                open(tmp, mode='w', newline='', encoding='utf-8') as dst:
            lines = _RawLines(src)
            reader = csv.reader(lines)
            writer = csv.writer(dst)
            raw = ""
            for old in reader:
                raw = lines.take()
                k = key(old)
                if k in incoming:
                    merged = _fill(old, incoming[k])
                    if merged != old:
                        writer.writerow(merged)
                        updated += 1
                        raw = "\r\n"
                        continue
                dst.write(raw)
            if raw and not raw.endswith(("\n", "\r")):
                dst.write("\r\n")
            writer.writerows(to_add)
        shutil.copymode(output_file, tmp)
        os.replace(tmp, output_file)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return updated, skipped - updated


def append_csv_files_filled(input_files, output_file, key_cols):
    """
    Like append_csv_files, but rows count as already there when their key_cols match,
    and those existing rows get their blank cells filled from the inputs (see append_rows).
    All inputs and output_file (if it has content) must share the same header.

    Returns:
        tuple: (rows_added, rows_updated, rows_skipped)
    """
    header, rows = None, []
    for file in input_files:
        with open(file, mode='r', newline='', encoding='utf-8-sig') as infile:
            reader = csv.reader(infile)
            file_header = [h.strip() for h in next(reader)]
            if header is None:
                header = file_header
            elif file_header != header:
                raise ValueError(f"{os.path.basename(file)} has different columns from "
                                 f"{os.path.basename(input_files[0])}.")
            rows.extend(reader)
    missing = [c for c in key_cols if c not in header]
    if missing:
        raise ValueError(f"No column called {', '.join(missing)}.\n\nColumns are: {', '.join(header)}")
    return append_rows(header, rows, output_file, key_cols=key_cols, fill_blanks=True)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Combine multiple CSV files into one.")
    parser.add_argument(
        "input_files", nargs="+", help="Paths to input CSV files to be combined."
    )
    parser.add_argument(
        "--output", required=True, help="Path to the output CSV file."
    )
    parser.add_argument(
        "--append", action="store_true",
        help="Append to the output file instead of overwriting it, skipping rows already in it."
    )

    parser.add_argument(
        "--fill-blanks", metavar="KEY_COLUMNS",
        help="With --append: rows whose KEY_COLUMNS (comma-separated, e.g. date,race_id,horse) "
             "match a row already in the output aren't added again; instead that row's blank "
             "cells are filled in."
    )
    args = parser.parse_args()

    if any(not os.path.exists(file) for file in args.input_files):
        print("One or more input files do not exist.")
    elif args.append and args.fill_blanks:
        keys = [k.strip() for k in args.fill_blanks.split(",") if k.strip()]
        added, updated, skipped = append_csv_files_filled(args.input_files, args.output, keys)
        print(f"Added {added} row(s), filled in blanks on {updated}, skipped {skipped}")
    elif args.append:
        append_csv_files(args.input_files, args.output)
    else:
        combine_csv_files(args.input_files, args.output)

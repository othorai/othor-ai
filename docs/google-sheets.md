# Reading Google Sheets (dates and ₹ amounts)

Othor AI reads Google Sheets tabs as formatted values and detects each column's kind (`date`,
`number`, or `text`) from the cells and header. You do not need to reformat standard Indian
dates or `₹` amounts before connecting a sheet, as long as each column uses a consistent format.

## How dates are read

Othor AI recognises these date formats:

| Format | Example | Notes |
|---|---|---|
| `dd/mm/yyyy` | `25/12/2026` | Day-first slash date (also `2/1/2026`) |
| `mm/dd/yyyy` | `11/21/2026` | Month-first slash date |
| `dd-mm-yyyy` | `25-12-2026` | Day-first hyphen date |
| `yyyy-mm-dd` | `2026-12-25` | ISO date |
| `d mmm yyyy` | `21 Nov 2026` | Day, month name (first 3 letters), 4-digit year |
| `mmm yyyy` | `Nov 2026` | Month name and 4-digit year |
| `ddd d mmm` | `Sat 21 Nov` | Yearless date (year inferred from context) |
| `d mmm` | `21 Nov` | Yearless date (year inferred from context) |

### Day-first vs. month-first slash dates

A slash date like `2/1/2026` could mean 2 January (`dd/mm/yyyy`) or 1 February (`mm/dd/yyyy`).
Othor AI decides the order for the **whole column** in this order:

1. **Unambiguous cells in the column:** If any cell in the column can only be read one way (for
   example, `25/12/2026` can only be `dd/mm/yyyy`, while `11/21/2026` can only be `mm/dd/yyyy`),
   that settles all ambiguous slash dates in the column.
2. **Google Sheets locale metadata:** If every slash date in the column is ambiguous (for example,
   all days and months are `<= 12`), Othor AI checks whether Google Sheets marks the column as
   month-first. If it does, the column is read as `mm/dd/yyyy`.
3. **Day-first default:** Otherwise, ambiguous slash dates default to `dd/mm/yyyy` (day-first).

If a column mixes `dd/mm/yyyy` and `mm/dd/yyyy` (or mixes different date styles), Othor AI flags
the tab as needing a check so you can review it before it is read.

## How ₹ amounts and numbers are read

Othor AI reads numeric cells directly, including Indian currency symbols and digit grouping:

- **Currency symbols and grouping:** Leading `₹` (as well as `$` and `€`) and comma-grouped
  numbers—including Indian grouping such as `₹1,25,000` or `₹12,50,000.50`—are parsed as
  numbers.
- **Negatives:** Leading minus signs (`-₹1,25,000`, `₹-1,25,000`, Unicode `−`) and bracketed
  negatives (`(₹1,250)`, `₹(1,250)`, `-(₹1,250)`, `(12.5%)`) are read as negative numbers.
- **Blank placeholders:** Empty cells and placeholders such as `—`, `-`, `–`, `n/a`, and `na`
  (case-insensitive) are treated as blank rather than errors.

### Units in column headers

Instead of writing scale words inside every data cell, put the unit in the column header. Othor
AI detects these unit suffixes in headers:

| Header suffix | Interpreted unit | Multiplier |
|---|---|---|
| `(₹ L)`, `(₹ Lakhs)`, `(₹ in Lakhs)`, `(₹ Lacs)` | `lakh` | `100,000` |
| `(₹ Cr)`, `(₹ Crores)`, `(₹ in Crores)` | `crore` | `10,000,000` |
| `(₹ K)`, `(₹ Thousand)` | `thousand` | `1,000` |
| `(₹)`, `(INR)`, `(Rs.)` | `inr` | `1` |
| `(₹/m)` | `inr_per_m` | — |
| `($K)`, `($ thousands)` | `thousand` | `1,000` |
| `($M)`, `($ millions)` | `million` | `1,000,000` |
| `(%)` | `percent` | — |

## When a column or cell is read wrongly

Once you confirm a tab, its column kinds (`date`, `number`, `text`) stay fixed:

- **Unparseable cells:** Any cell that does not match its column's confirmed kind is read as empty
  and counted. On the **Sources** page, Othor AI reports this in plain words, for example:
  - *`N cells in <header> on the <tab> tab aren’t a date, so those rows have no date.`*
  - *`N cells in <header> on the <tab> tab aren’t a number, so they count as empty.`*
- **Changed headers:** If a column is renamed, added, or moved after confirmation, `read_tabs`
  marks the tab `needs_check` and skips reading it until you check it on the source.
- **Mixed date formats on scan:** When scanning a tab, if a date column mixes formats, Othor AI
  flags it as needing a check so you can confirm it before it is read.

### How to fix your sheet

- **Keep one date format per column:** Avoid mixing `dd/mm/yyyy` and `mm/dd/yyyy` in the same
  column. If all dates in a column have day `<= 12` (such as `02/01/2026`) and are being read
  month-first, check the spreadsheet's locale in Google Sheets (`File → Settings → Locale`) or
  use `dd-mm-yyyy` / `d mmm yyyy` (such as `21 Nov 2026`).
- **Keep numeric cells clean:** Remove stray text or unsupported suffixes from number cells, and
  place scale units like `(₹ L)` or `(₹ Cr)` in the column header.
- **Re-check after structural edits:** If you rename, add, or reorder columns on a connected
  tab, open the source in Othor AI and confirm the updated columns.

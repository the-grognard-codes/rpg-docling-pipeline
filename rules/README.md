# Rules extraction for character creation

The character creator consumes individual rule profiles. Each book has one `rules.md` reference with short sections for the mechanics we keep. Each JSON file covers one object and points to a heading in that reference and to the original book pages.

## Extract a small section

1. Pick one class block, a small group of skills, an attribute rule, or one table. Identify the PDF page range before converting it. Use the contents, existing OCR, or known page references to find the range.
2. On PDFs with readable embedded text, extract text directly from the selected pages. Use local Docling layout extraction when the order of columns or cells matters. For scanned pages, use the archived OCR as a starting point and run the local Granite comparison on pages with suspect values, omissions, or reading order.
3. Write or update the section in the book's `rules.md`. Use headings, bullets, and compact tables for the mechanics. Keep conditions and exceptions that affect creation or advancement. Skip lore, illustrations, commentary, and unrelated subsystems such as insanity and monthly pay. Starting funds can still be relevant to character creation.
4. Map the section to one or more JSON records. Use draft status for excerpts, unresolved references, and unverified values. Verify values and any exceptions against the original PDF before marking a complete record reviewed.

Use PDF page numbers starting from the cover and capture printed page numbers when known. Record the first-run Markdown filename and line range when it supplies the text. Correct damaged OCR against the PDF in the rules reference before generating JSON.

## Profiles

| Kind | Fields for the first extraction batches |
| --- | --- |
| Class | O.C.C., R.C.C., or power category. Prerequisites, fixed skill grants, skill choices, and new skill slots by character level. |
| Skill | Category, check type, base chance, and progression by skill proficiency level. |
| Attribute | Abbreviation, applicable generation rule, extra dice with exact stopping conditions, and bonus table reference. |
| Table | Named input, single output, units, and values keyed by the input score. Larger source charts can provide multiple independent lookups. |

- Use IDs scoped to the source book and edition, such as `rifts-ultimate.class.vagabond`. Resolve grants by a skill ID when its definition is available. Keep the printed name while the reference is pending.
- Skill slots are additional slots gained at the specified character level. Skill percentages are absolute chances. Bonuses and growth use percentage points. A check's `first_increase_at_level` refers to skill proficiency.
- Omit unknown fields. In `prerequisites`, an explicit empty restriction means the source gives no restriction in that category. Drafts can represent incomplete sections and stay out of the live catalog.
- Table keys describe the published lookup range. Values outside that range need their own source rule.

The examples cover [Rifts Ultimate Edition](rifts-ultimate/rules.md) from the first-run OCR and [Heroes Unlimited Second Edition](heroes-unlimited-2e/rules.md) from embedded PDF text. The Vagabond record covers a subset of the class's skill rules. New rule families can extend the schema when an extraction batch needs them.

Validate the records from the repository root with the project Python environment. The existing Docling environments supply `jsonschema`.

```powershell
.\.venv-granite\Scripts\python.exe -m src.validate_rules
```

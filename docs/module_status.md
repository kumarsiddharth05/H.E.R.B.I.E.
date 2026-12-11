# Module status

## Module 1 — completed

Implemented the repository foundation, source feasibility review, and
English Wikipedia acquisition prototype. The GitHub Actions workflow is
configured for pushes and pull requests. Hosted execution requires a
GitHub repository.

The repository display name is H.E.R.B.I.E. The installed distribution and
import package are `herbie`. Local verification after renaming passed all
19 existing tests, Ruff lint, Ruff formatting, and `herbie-acquire --help`
using CPython 3.12.16. The saved snapshot was preserved byte for byte.

## Deterministic verification

- Built and installed `herbie==0.1.0` with its
  declared development extra in a fresh CPython 3.12.16 environment.
- Pytest 9.2.0 reported 19 passed in 3.11 seconds. HTTP responses are mocked
  and the article fixture is synthetic.
- Ruff 0.17.7 lint and format checks passed. The installed
  `herbie-acquire --help` entry point exited 0.
- Git ignore checks confirmed that local environment configuration, the
  smoke snapshot, and the verification environment are excluded.

## Live source verification

On December 12, 2026 at 00:48 IST, the CLI attempted all 12 configured
Wikipedia titles, saved 12 records, reported zero duplicates and zero
failures, and exited 0. The run used approved network access after the
default sandbox could not resolve the host. A separate siteinfo probe
confirmed CC BY-SA 4.0. The ignored local snapshot is
`data/wikipedia-smoke.json`. Post-run inspection verified 12 unique IDs,
revision and attribution links on every record, and all 12 SHA-256 hashes
against the stored text. Total extracted text was 28,437 Unicode code points.

| Article | Revision |
| --- | ---: |
| Doctor Doom | 1390957490 |
| Spider-Man | 1390572926 |
| Iron Man | 1389507755 |
| Thor (Marvel Comics) | 1389051853 |
| Thanos | 1386105335 |
| Scarlet Witch | 1390701519 |
| Fantastic Four | 1390887181 |
| Secret Wars | 1390933768 |
| Secret Wars (2015 comic book) | 1390124942 |
| The Infinity Gauntlet | 1390604230 |
| Marvel Cinematic Universe | 1390834215 |
| Avengers: Infinity War | 1389725583 |

Reproduce with the acquisition command in the [README](../README.md).
Wikipedia revisions may change. The separate Wikidata probe and Marvel
developer endpoint observations are documented in
[source feasibility](source_feasibility.md).

## Limitations and Module 2 recommendations

The sample consists of article leads, with no section hierarchy or individual
inline references. The site-wide text license applies to eligible contributed
text. Scaling requires review of page-level exceptions and a process for
retaining release and attribution obligations. Exact historical reproduction
requires revision-pinned text. Character variants and canon reconciliation
remain future work.

For Module 2, define stable entities and evidence records with explicit
continuity, adaptation, and variant fields. Evaluate small Wikipedia/Wikidata
joins against named characters with both comics and MCU representations.
Keep unresolved identities or continuity unknown. Assess evidence at
section, issue or episode level, and verify that every retained passage
supports a source link, licensing information and an auditable revision.

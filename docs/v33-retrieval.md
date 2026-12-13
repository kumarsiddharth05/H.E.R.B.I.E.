# V3.3 retrieval verification

Before modification, two read-only Upstash searches reproduced the failures.
Deadpool admitted Carnage and Venom passages at RRF scores 0.03128 and
0.02817. Doom–Magneto admitted four Doom passages and two Fantastic Four
passages. The indexed registry lacked the relevant independent identities.
The prior lexical fallback could promote generic matches. RRF scores were
used as ranks and do not give confidence probabilities.

| Live query | Before | After |
| --- | --- | --- |
| Who created Deadpool? | 2 unrelated passages, 117 estimated tokens | 0 passages. All 12 returned candidates failed subject admission. |
| Compare Doctor Doom and Magneto | 4 Doom and 2 Fantastic Four passages, 1,010 estimated tokens | 4 Doom passages, about 716 estimated tokens. Magneto coverage is missing. |
| Tell me about Galactus | Not replayed at baseline | No evidence on the existing index. |
| How are Venom, Carnage and Toxin related? | Not replayed at baseline | Venom and Carnage candidates survived. Toxin coverage is missing. |

Candidate subject coverage and admitted subject coverage were both 0/1
for Deadpool and 1/2 for Doom–Magneto. Measured unrelated-subject admission
was 0 for both after the change. Topic relevance is checked separately in
the creator-evidence fixture, which rejects a subject-matched passage
without creator evidence. These small checks do not estimate corpus-wide
recall. The live artifacts in data/v33-baseline.json and
data/v33-live-retrieval.json contain candidate-level metadata and decisions.
The work used 18 read-only hybrid searches and 10 namespace checks, with
zero live generative requests.

The separate JSON registry records 22 identities with exact Wikidata
sitelinks. Revision-pinned sources support Carnage as offspring of Venom
and Toxin as offspring of Carnage. Toxin later bonded with Eddie Brock.
These facts are supplied as background and cannot create citation IDs.

The local staging batch contains 481 passages over 22 titles.
Run python -m evaluation.stage_marvel with HERBIE_WIKIMEDIA_CONTACT
configured to reproduce section staging. Revision changes can change
passage IDs. The Upstash project-level free write allowance could not be
established from available configuration and read-only index metadata.
No write was attempted. The local manifest has no inserted IDs.
The live index therefore retains its current coverage gaps.

[MediaWiki Parse](https://www.mediawiki.org/wiki/API:Parse) ·
[API etiquette](https://www.mediawiki.org/wiki/API:Etiquette) ·
[Wikimedia developer guidelines](https://foundation.wikimedia.org/wiki/Legal:Wikimedia_Developer_App_Guidelines) ·
[Upstash metadata filtering](https://upstash.com/docs/vector/features/filtering) ·
[Upstash hybrid indexes](https://upstash.com/docs/vector/features/hybridindexes) ·
[Upstash pricing](https://upstash.com/pricing/vector)

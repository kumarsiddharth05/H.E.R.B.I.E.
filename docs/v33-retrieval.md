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

## Authorized index expansion

After the owner verified the Free plan, the existing 481 staged passages
were appended in 16 batches to the active V3 namespace. Fetch verification
matched all 481 inserted records, including their original passage text,
hash, revision and license. The namespace reported no pending vectors
before the final retrieval checks. There were zero failed insertions and
zero pre-existing staged identifiers. The operation used 66 Upstash
requests across upload and verification, with zero generative requests.

All seven subjects had separate evidence coverage. Deadpool's creator query
retrieved the Lead and Creation sections as well as off-topic subject-matched
sections. The Doom–Magneto comparison covered Doom alone in the admitted
set, despite Magneto passing in the individual check. The symbiote
relationship query admitted Venom, Carnage and Toxin, including both
Carnage and Toxin lead sections with direct parentage evidence.

## Final subject balance and corpus consistency

The confirmed batch was imported into the active SQLite corpus. Its
revision-pinned passage table participates in the Upstash synchronization
target and survives document snapshot replacement. The entire local target
matched all 906 remote records, comprising 425 original records and 481
additions. The namespace verification used read-only operations.

The evidence allocator prioritizes uncovered subjects. When the first search
does not produce admitted evidence for every subject, one targeted search
uses the existing admission rules. Doom–Magneto covered both subjects in
one search with five passages and 1,572 estimated tokens. The Venom,
Carnage and Toxin comparison covered all three in two searches with five
passages and 1,085 estimated tokens.

Run `python -m evaluation.persist_marvel` from the repository root to apply
the transaction to another local copy associated with this same index.
The insertion manifest and matching local staged pack are required.

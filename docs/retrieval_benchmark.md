# Module 4 retrieval benchmark

The live run used the existing 36 lead-only chunks in the accepted Module 3
Upstash index. The 13 questions and expected chunk IDs were authored from
the local passages before submitting any benchmark queries. They cover
direct names, aliases, issue numbers, two characters, medium and universe
references, a shared title, paraphrasing, an unsupported request, and an
out-of-domain request. See [versioned labels](../evaluation/retrieval_v1.json).

Each configuration used the same query resolver and filter policy. It
requested 20 candidates and measured the first ten passages after
deduplication. Relevance metrics are macro averages over the eleven queries
with labeled evidence. Precision@5 uses five as the denominator. MRR is
truncated at rank ten. Entity resolution requires exact sets of resolved
and ambiguous candidate IDs. Continuity filtering accuracy requires the
expected medium, universe references, and filter decision. Separate live
integration tests checked that an MCU filter retained a relevant mixed
passage and an explicit Earth-616 filter selected literal matches. The
SQLite checksum was identical before and after those tests.

| Upstash mode | Recall@5 | Recall@10 | Precision@5 | MRR@10 | p50 | p95 | Query requests |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Dense only | 100% | 100% | 21.8% | 0.818 | 528 ms | 643 ms | 13 |
| Sparse only | 100% | 100% | 21.8% | 0.795 | 261 ms | 357 ms | 13 |
| Hybrid RRF | 100% | 100% | 21.8% | 0.818 | 539 ms | 644 ms | 13 |
| Hybrid DBSF | 100% | 100% | 21.8% | 0.818 | 657 ms | 975 ms | 13 |

Each mode matched all 13 entity and continuity judgments. The runner
made 52 query requests plus one shared index-info request. All requests
completed without retries. Latency includes local query processing and
remote round-trip time. Modes ran serially in the order shown, so this
single measurement does not establish a provider latency guarantee.

Both questions with no labeled evidence returned candidates in every
mode. This pipeline does not interpret nearest-neighbor rank as
evidence that an answer exists. Precision remains low because each
positive case has only one or two independently labeled passages and
the pipeline still returns additional neighbors. This small set validates
infrastructure and expected behavior for these labels. It provides no
comprehensive accuracy estimate for Marvel stories, characters or
continuities. Hybrid RRF remains the default. The experiment showed no
quality gain for DBSF on these labels.

Reproduce with `python evaluation/run_retrieval.py --output data/retrieval-benchmark-v1.json`.
The output includes per-case ranks, latencies, request counts and success
states. It does not contain credentials or passage bodies.

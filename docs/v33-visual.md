# V3.3 visual discovery

Set `HERBIE_IMAGE_PROVIDER` to `serpkite` (default), `serper`, `serpapi`,
or `wikimedia`. Search provider keys stay server-side. SerpKite can select
its own search engine. The application never rotates among search providers.
People and safe Commons opportunities retain the licensed discovery path.
Character artwork, publication references, and armor queries use independently
constructed subject searches. The app neither sends the full transcript nor
asks the model to choose visual URLs.

Candidates retain their dimensions, position, engine, source and unknown
usage-rights status. Ranking favors specific subject names and requested
variants, rejects explicitly conflicting continuities, and penalizes products,
reposts and videos when artwork was requested. The Galactus result scored
70. Mocked ranking checks place a relevant artwork above an action figure
and reject an MCU cosplay result for a Marvel Comics request.

The search adapters fetch only their configured provider endpoints and
disable redirects. Third-party candidate images and thumbnails are never
fetched by the server or embedded in the browser. Candidates with unknown
rights get an attributed source-page link. Commons results retain their
existing file-type, source-host and license checks. The selected Dribbble page
was readable, but its artwork reuse rights and direct image accessibility
were not established.

A turn schedules at most three subject searches, coalesces concurrent
identical provider searches and uses a bounded worker pool. SerpKite metadata
is cached for an hour in the existing conversation database. Set
`HERBIE_IMAGE_CACHE_PROVIDERS` only when additional providers permit local
metadata caching. No image bytes are cached. Workers do not write to past
messages. Completed eligible associations enter the current turn transaction.
Slow enrichment can miss the bounded attachment window and future lookups
can use cached metadata. No background refresh is scheduled.

A mocked language response exercised one real SerpKite search through the
chat endpoint for “Explore Galactus”. It returned Google engine, a 752 by
1,108 result and one credit used, leaving 2,493 reported credits. A second
conversation hit the SQLite cache and used no search credit. The saved reply
was loaded into Chrome and exercised the actual response renderer. No live
generative requests and no new Serper or SerpApi searches were made.

[SerpKite API](https://serpkite.com/docs/openapi) ·
[SerpKite results and usage terms](https://serpkite.com/legal/terms) ·
[Verified Galactus source page](https://dribbble.com/shots/23112088-Galactus-Marvel-Comics)

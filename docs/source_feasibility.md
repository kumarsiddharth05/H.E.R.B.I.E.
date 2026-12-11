# Source feasibility

Reviewed December 12, 2026 (Asia/Kolkata). A project approval below applies to
the specified content and access route. Copyright reuse, permission to make
automated requests, and endpoint reachability are separate checks. Public
visibility or a successful response alone grants no indexing rights.

## English Wikipedia — approved for the pilot

- **Access and rates.** The public MediaWiki Action API supports title,
  redirect, page, revision and extract queries without credentials. The
  CLI obtained 12 of 12 introductions. Wikimedia documents 200 requests
  per minute for unauthenticated clients with a compliant User-Agent and
  10 for unidentified nonbrowser clients, subject to operational limits.
  Follow the robot and API policies, identify the client, respect
  Retry-After, and submit low-volume serial requests. [Access policy](https://www.mediawiki.org/wiki/Wikimedia_APIs/Access_policy) · [Rate limits](https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits) · [TextExtracts](https://www.mediawiki.org/wiki/Extension:TextExtracts)
- **License and indexing.** The live siteinfo call reported CC BY-SA 4.0.
  Use eligible contributed article text with contributor credit through a
  source link, the license link, and an indication of extraction or changes.
  Observe share-alike when distributing adapted material. Audit individual
  pages for separately licensed material and quotations before expansion.
  Exclude media, cover art and third-party material outside the grant. Preserve
  these obligations when displaying indexed excerpts or distributing source
  artifacts. [Wikimedia terms, section 7](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
- **Depth and quality.** Strong overview coverage for major comics characters,
  events and the MCU. Leads are short and mix publication history, adaptations
  and in-universe facts. Page IDs, revision IDs, redirects, categories,
  sitelinks via Wikidata, and references in the full article are useful.
  Continuity, retcons and precise issue or episode evidence need independent
  QA. TextExtracts flattens markup and omits citation structure.

## Wikidata — approved for structured enrichment

- **Access and rates.** Use the Wikibase REST/Action API for known IDs and
  title resolution, EntityData or dumps for bulk, and narrowly scoped SPARQL
  when joins are needed. A live Action API request resolved Spider-Man to
  Q79037 and returned revision 2580242378. Action API traffic follows
  Wikimedia rate policy above. The public query service has separate
  execution budgets and documents a 60-second backend timeout ceiling for
  its v2 endpoints. No SPARQL or dump acquisition ran.
  [Data access](https://www.wikidata.org/wiki/Wikidata:Data_access) · [Query service API](https://www.wikidata.org/wiki/Wikidata:SPARQL_query_service/API)
- **License and indexing.** Main structured data is CC0. Attribution is
  appreciated and project provenance should retain QID, revision and statement
  references. External referenced material and linked images have their own
  terms. [Wikidata licensing](https://www.wikidata.org/wiki/Wikidata:Licensing)
- **Depth and quality.** Useful for aliases, identifiers, language labels,
  relationships, qualifiers, ranks, references and sitelinks. Statement depth
  varies, sources can be absent, and names and continuity variants require
  validation before merging. Use the graph for linking and filters.

## Marvel official website — restricted

- **Access and rights.** Consumer HTML contains characters, comics, news and
  title listings. No permitted public indexing API or applicable automation
  quota was identified for this website. Direct character-page browser
  retrieval was unavailable in this research environment. Disney's published
  US terms expressly restrict automated extraction for databases and AI tools
  and offer no open corpus license. Attribution cannot substitute for a grant.
  Exclude from automated acquisition and RAG indexing absent express permission.
  [Marvel](https://www.marvel.com/) · [Disney terms, section 3](https://disneytermsofuse.com/english/)
- **Depth and quality.** Publisher-authored biographies, releases, issue dates,
  credits and media listings are useful references where accessible. Promotional
  summaries, changing URLs and editorial selection leave continuity gaps.

## Marvel Comics Developer API — unverified for use

- **Access.** Historically a key-authenticated REST JSON API covering
  characters, comics, creators, series, stories and events. The official
  developer portal returned HTTP 301 to the consumer site. An unauthenticated
  HEAD request to the historical characters endpoint returned HTTP 500. A community SDK
  reports the developer portal sunset October 29, 2025 and new key registration
  ended. Existing-key service remains unverified. No authenticated request was
  attempted. Current authoritative request quotas could not be verified.
  [Official portal](https://developer.marvel.com/) · [Official gateway](https://gateway.marvel.com/v1/public/characters) · [Secondary sunset report](https://github.com/fakeheal/marvel-sdk)
- **Rights and quality.** The historical API response schema exposed a Marvel
  credit notice and requested visible attribution. No current grant covering
  persistent RAG indexing was verified. Exclude pending written permission
  and a working supported route. Legacy IDs, issue metadata, series links
  and relationships were promising for comics bibliography. Catalog fields,
  promotional descriptions and potentially stale links require checking.
  [Former official terms URL](https://developer.marvel.com/terms) · [Independent copy of legacy schema](https://developer-availability-api.ac-project.net/speca/marvel-public-api-v1)

## Marvel Database — restricted for automated ingestion

- **Access and rates.** Public HTML and a potential MediaWiki Action API or
  operator-provided export. The main page and copyright policy were readable
  in web research. No approved endpoint or export was verified, and no
  numeric read quota was established. Fandom platform restrictions on
  automated extraction and indexing must be checked independently of the
  copyright page. No ingestion or scraping probe ran.
  [Marvel Database](https://marvel.fandom.com/wiki/Marvel_Database) · [Fandom terms](https://www.fandom.com/terms-of-use) · [Terms excerpt, secondary](https://apis.io/api-terms/fandom/fandom-terms-of-service/)
- **Rights and quality.** Site policy lists eligible contributed text as CC
  BY-SA and accepts a direct article link as contributor credit. Verify the
  applicable license version, mark changes and honor share-alike. The wiki
  separately treats images and identifies protected Marvel IP. Dense
  character, universe, issue, team and event coverage plus infoboxes,
  categories and redirects are valuable but subject to fan interpretation,
  inconsistent sourcing and nested continuity. Only reconsider an expressly
  permitted export or endpoint after auditing the exact material.
  [Marvel Database copyright policy](https://marvel.fandom.com/wiki/Marvel_Database:Copyrights)

## Marvel Cinematic Universe Wiki — restricted for automated ingestion

- **Access and rates.** Search results exposed the main page and wiki
  policies. Direct web retrieval was blocked under robots rules. Potential
  access routes are an operator-approved MediaWiki API or a permitted export.
  Neither route nor a numeric quota was verified. No ingestion ran.
  [MCU Wiki](https://marvelcinematicuniverse.fandom.com/wiki/Marvel_Cinematic_Universe_Wiki) · [Fandom terms](https://www.fandom.com/terms-of-use)
- **Rights and quality.** Community pages state CC BY-SA with exceptions.
  Confirm license version and attribution (article and contributor history,
  license, changes and share-alike) for any permitted export. Exclude images,
  scripts and clips. Episode, character, timeline, universe and affiliation
  data can be detailed in templates and categories. Spoilers, conjecture,
  disputed canon and incomplete citations limit reliability. Do not index
  without confirmed automated access and a content audit.
  [Community policies](https://marvelcinematicuniverse.fandom.com/wiki/Marvel_Cinematic_Universe_Wiki:Citadel) · [Fandom community policy](https://www.fandom.com/community-creation-policy)

## Wikimedia content exports — conditional

- **Access and rates.** Wikimedia provides public content exports and a
  reachable backup index. The index documents required User-Agent, a
  three-connection per-IP cap, and the planned retirement of legacy XML
  dumps in January 2027. No corpus was downloaded. Use the supported
  snapshot format if bulk work is later authorized.
  [Official downloads and migration links](https://dumps.wikimedia.org/backup-index.html)
- **Rights and quality.** Same content-specific licensing and attribution as
  live Wikimedia pages. Snapshot parsing can preserve rich page/revision and
  category relationships but includes off-topic material, markup, redirects
  and stale or disputed claims. Permit only filtered, license-audited exports
  that preserve provenance. [Wikimedia terms](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use)

## DBpedia — conditional

- **Access and rates.** Official dataset and release documentation was
  reachable. Databus release files and public SPARQL are documented routes.
  No Marvel record, data-file download, or current endpoint quota was
  verified. Prefer versioned Databus distributions with published access
  conditions over broad queries to the shared endpoint.
  [DBpedia downloads](https://www.dbpedia.org/data-resources/downloads/) · [Official dataset catalog](https://www.dbpedia.org/resources/individual/)
- **Rights and quality.** Check and record the exact artifact's license and
  attribution before use. Wikipedia-derived text can carry share-alike and
  contributor attribution obligations. Preserve upstream page and version
  where available. Generic and mapped RDF datasets supply labels, types,
  infobox attributes, links, categories and abstracts. Marvel coverage was
  not measured. Mapping errors, version lag, entity ambiguity and redundancy
  with Wikipedia make this a secondary source for metadata. No DBpedia
  artifact is approved for indexing yet. [Databus and release FAQ](https://www.dbpedia.org/sample-page/)

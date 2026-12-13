import { useState, type ReactNode, type CSSProperties } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { AssistantResponse, Citation, EditorialImage, FrameworkBlock, Message, Segment } from "./api";
import { RobotMark } from "./Brand";
import { Icon } from "./Icon";
import styles from "./workspace.module.css";

const names: Record<string, string> = {
  mcu: "MCU", marvel_comics: "Marvel Comics", other_adaptation: "Other adaptations",
  mixed: "Mixed continuity", unresolved: "Continuity unresolved", unknown: "Continuity unknown",
};

export function scopeName(value: string) {
  return names[value] ?? value.replaceAll("_", " ");
}

export interface SourceSelection {
  messageId: string;
  response: AssistantResponse;
  sourceId?: string;
}

function CopyButton({ text }: { text: string }) {
  const [label, setLabel] = useState("Copy");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setLabel("Copied");
    } catch {
      setLabel("Copy unavailable");
    }
  }
  return <button className={styles.quietButton} onClick={copy}>
    <Icon name={label === "Copied" ? "check" : "copy"} size={15} /><span aria-live="polite">{label}</span>
  </button>;
}

const echoedBasisLabels = {
  general: /^(?:#{1,6}[ \t]+)?(?:\*\*|__)?(?:general knowledge(?:[ \t]*[·–—-][ \t]*unverified|[ \t]+\(unverified\))?|unverified general knowledge)(?:(?:\*\*|__)?[ \t]*:[ \t]*(?:\*\*|__)?|(?:\*\*|__)?[ \t]*(?=\n|$))[ \t]*\n*/i,
  speculation: /^(?:#{1,6}[ \t]+)?(?:\*\*|__)?(?:speculation|hypothetical reasoning)(?:(?:\*\*|__)?[ \t]*:[ \t]*(?:\*\*|__)?|(?:\*\*|__)?[ \t]*(?=\n|$))[ \t]*\n*/i,
};

function answerText(segment: Segment) {
  const basis = segment.basis;
  const text = segment.text.replace(/^[ \t]*\[quote(?:\|[\w -]+)?\][ \t]*$/gim, "").trimEnd();
  return basis === "general" || basis === "speculation"
    ? text.trimStart().replace(echoedBasisLabels[basis], "")
    : text;
}

function Markdown({ text, references }: { text: string; references: ReactNode }) {
  const endsInParagraph = /^(?![#]|\s*[-*+]\s|\s*\d+\.\s|\s*`{3}|\s*\|)/.test(text.trimStart());
  return <>
    <ReactMarkdown skipHtml remarkPlugins={[remarkGfm]} disallowedElements={["a", "img", "input"]} unwrapDisallowed
      components={{ p: ({ node, children }) => <p>{children}
        {endsInParagraph && node?.position?.end.offset === text.trimEnd().length && references}</p> }}>
      {text}
    </ReactMarkdown>
    {!endsInParagraph && references}
  </>;
}


function Illustration({ artwork }: { artwork: EditorialImage }) {
  const [failed, setFailed] = useState(false);

  const image = safeUrl(artwork.url);
  const source = safeUrl(artwork.source_url);
  const license = safeUrl(artwork.license_url);

  const externalPreview =
    import.meta.env.VITE_HERBIE_EXTERNAL_PREVIEWS === "true";

  const licensed = artwork.rights_status === "licensed";

  const permitted =
    licensed
      ? Boolean(
          image &&
          /^https:\/\/(upload|thumb)\.wikimedia\.org\/wikipedia\/commons\//.test(image) &&
          source?.startsWith("https://commons.wikimedia.org/wiki/File:")
        )
      : externalPreview;

  if (!source?.startsWith("https://")) return null;

  if (
    failed ||
    !image?.startsWith("https://") ||
    !permitted
  ) {
    return null;
  }

  return (
    <figure className={styles.editorialFigure}>
      <a
        href={source}
        target="_blank"
        rel="noreferrer"
        aria-label={`Open illustration source for ${artwork.caption}`}
      >
        <img
          src={image}
          alt={artwork.caption}
          loading="lazy"
          decoding="async"
          referrerPolicy="no-referrer"
          onLoad={(event) => {
          const img = event.currentTarget;

          if (img.naturalWidth < 32 || img.naturalHeight < 32) {
              setFailed(true);
          }
}}
onError={() => setFailed(true)}
        />
        <span>
          <Icon name="external" size={15} />
        </span>
      </a>

      <figcaption>
        {artwork.attribution}
        {licensed && license && (
          <>
            {" · "}
            <a href={license} target="_blank" rel="noreferrer">
              {artwork.license}
            </a>
          </>
        )}
        {!licensed && " · External preview"}
      </figcaption>
    </figure>
  );
}


export function TranscriptMessage({ message, inspect, follow, regenerate }: { message: Message; inspect: (selection: SourceSelection) => void; follow?: (question: string) => void; regenerate?: () => void }) {
  if (message.role === "user") return <div className={styles.userTurn}>
    <p>{message.text}</p>
  </div>;
  const response = message.response;
  const v2 = response?.v2;
  const citations = response?.citations ?? [];
  const segments = v2?.segments ?? [];
  const images = v2?.illustrations?.length ? v2.illustrations : v2?.illustration ? [v2.illustration] : [];
  const headline = segments.length > 1 && /^#{1,2}\s/.test(segments[0].text);
  const mediaIndex = Math.min(segments.length - 1, Number(headline) + Number(images.length > 1));
  const openSources = (sourceId?: string) => {
    if (response) inspect({ messageId: message.id, response, sourceId });
  };
  const framework = response?.framework;
  const editorial = framework?.reading_mode === "editorial";

  const editorialStyle = {
    "--subject-accent": framework?.accent ?? "var(--primary)",
  } as CSSProperties;
  const renderSegment = (index: number) => {
    const segment = segments[index];
    if (!segment) return null;
    return <div
  className={`${styles.answer} ${
    framework?.lead && index === 0
      ? styles.editorialLead
      : ""
  }`}
  key={`segment-${index}`}
>
      <Markdown text={answerText(segment)} references={segment.refs.map(ref => {
        const number = citations.findIndex(citation => citation.id === ref) + 1;
        return number > 0 && <button key={ref} className={styles.inlineSource} onClick={() => openSources(ref)} aria-label={`Inspect source ${number}`}>[{number}]</button>;
      })} />
    </div>;
  };
  const renderFrameworkBlock = (block: FrameworkBlock) => {
    const state = framework!;
    if (block.kind === "narrative") return block.segment_indices.map(renderSegment);
    if (block.kind === "subject") return <div className={styles.frameworkSubjects} key={block.id} role="region" aria-label="Resolved subjects">
      {block.subject_ids.map(id => {
        const subject = state.subjects.find(item => item.entity_id === id);
        return subject && <span className={styles.frameworkSubject} key={id}>{subject.name}
          {subject.continuity && <small>{scopeName(subject.continuity)}</small>}</span>;
      })}
    </div>;

    if (block.kind === "visual") {
      const selected = images.filter(image =>
        block.asset_ids.includes(
          image.asset_id || image.url || image.source_url
        )
      );

      if (!selected.length) return null;

      const layout = block.layout ?? "flow";

      const layoutClass =
        layout === "portrait" && selected.length === 1
          ? styles.visualPortrait
          : layout === "compact" && selected.length === 1
            ? styles.visualCompact
            : layout === "wide" && selected.length === 1
              ? styles.visualWide
              : styles.visualGallery;

      return (
        <div
          key={block.id}
          className={`${styles.adaptiveVisual} ${layoutClass}`}
          data-layout={layout}
          role="region"
          aria-label="Illustrations"
        >
          {selected.map(image => {
            const assetId =
              image.asset_id || image.url || image.source_url;

            return (
              <div className={styles.visualItem} key={assetId}>
                <Illustration artwork={image} />

                {selected.length > 1 && image.entity && (
                  <div className={styles.visualLabel}>
                    {image.entity}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      );
    }


    if (block.kind === "comparison") {
      const subjects = block.subject_ids.map(id => state.subjects.find(item => item.entity_id === id)).filter(Boolean);
      const facts = state.facts.filter(item => block.fact_ids.includes(item.id));
      const labels = [...new Set(facts.map(item => item.label))].filter(label => subjects.every(subject => facts.some(item => item.entity_id === subject!.entity_id && item.label === label)));
      if (!labels.length || !subjects.length) return null;
      return <div className={styles.frameworkTableWrap} key={block.id}><table className={styles.frameworkTable}>
        <thead><tr><th>Aspect</th>{subjects.map(subject => <th key={subject!.entity_id}>{subject!.name}</th>)}</tr></thead>
        <tbody>{labels.map(label => <tr key={label}><th>{label}</th>{subjects.map(subject => {
          const fact = facts.find(item => item.entity_id === subject!.entity_id && item.label === label)!;
          return <td key={subject!.entity_id}>{fact.value}{fact.source_id && <button className={styles.inlineSource} onClick={() => openSources(fact.source_id!)} aria-label="Inspect fact source">[source]</button>}</td>;
        })}</tr>)}</tbody>
      </table></div>;
    }
    if (block.kind === "relationship") {
      const relationships = state.relationships.filter(item => block.relationship_ids.includes(item.id));
      const name = (id: string, explicit?: string | null) => explicit ?? state.subjects.find(item => item.entity_id === id)?.name ?? id;
      return relationships.length ? <div className={styles.frameworkRelations} key={block.id} role="region" aria-label="Sourced relationships">
        {relationships.map(item => <div className={styles.frameworkRelation} key={item.id}>
          <strong>{name(item.source_entity_id, item.source_name)}</strong><span aria-label={item.predicate}>{item.predicate.replaceAll("_", " ")}</span><strong>{name(item.target_entity_id, item.target_name)}</strong>
          {item.source_id && <button className={styles.inlineSource} onClick={() => openSources(item.source_id!)} aria-label="Inspect relationship source">[source]</button>}
        </div>)}
      </div> : null;
    }
    
    if (block.kind === "facts") {
      const facts = state.facts.filter(
        item => block.fact_ids.includes(item.id)
      );

      if (!facts.length) return null;

      return (
        <aside
          className={styles.editorialFacts}
          key={block.id}
          aria-label="Supplementary facts"
        >
          <div className={styles.factEyebrow}>
            Worth knowing
          </div>

          {facts.map(fact => {
            const label = fact.label
              .replace(/_/g, " ")
              .replace(/^comics\s+/i, "")
              .replace(/^./, char => char.toUpperCase());

            return (
              <section
                className={styles.editorialFact}
                key={fact.id}
              >
                <h3>{label}</h3>
                <p>{fact.value}</p>

                {fact.source_id && (
                  <button
                    className={styles.factSource}
                    onClick={() => openSources(fact.source_id!)}
                  >
                    Source
                    <Icon name="external" size={12} />
                  </button>
                )}
              </section>
            );
          })}
        </aside>
      );
    }

    if (block.kind === "sources") {
      const sources = block.source_ids.map(id => citations.find(item => item.id === id)).filter(Boolean);
      return sources.length ? <div className={styles.frameworkSources} key={block.id} aria-label="Structured source references">
        <span>Structured references</span>{sources.map((source, index) => <button key={source!.id}
          className={styles.inlineSource} onClick={() => openSources(source!.id)}>{source!.title ?? `Source ${index + 1}`}</button>)}
      </div> : null;
    }
    return null;
  };

  return (
    <article
      className={`${styles.assistantTurn} ${
        editorial ? styles.editorialResponse : ""
      }`}
      style={editorialStyle}
      aria-label="H.E.R.B.I.E. response"
    >
      <div className={styles.byline}>
        <RobotMark />
        <strong>HERBIE</strong>
      </div>

      {framework?.headline && (
        <header className={styles.editorialHeader}>
          <h2>{framework.headline}</h2>
          <div className={styles.editorialRule} />
        </header>
      )}

      {framework ? (
        framework.blocks.map(renderFrameworkBlock)
      ) : response?.v2 ? (
        segments.map((segment, index) => (
          <div className={styles.answer} key={index}>
            {index === mediaIndex && images.length === 1 && (
              <Illustration
                key={images[0].url}
                artwork={images[0]}
              />
            )}

            {index === mediaIndex && images.length > 1 && (
              <div className={styles.comparison}>
                {images.map(image => (
                  <Illustration
                    key={image.url}
                    artwork={image}
                  />
                ))}
              </div>
            )}

            <Markdown
              text={answerText(segment)}
              references={segment.refs.map(ref => {
                const number =
                  citations.findIndex(citation => citation.id === ref) + 1;

                return number > 0 && (
                  <button
                    key={ref}
                    className={styles.inlineSource}
                    onClick={() => openSources(ref)}
                    aria-label={`Inspect source ${number}`}
                  >
                    [{number}]
                  </button>
                );
              })}
            />
          </div>
        ))
      ) : (
        <p className={styles.answer}>{message.text}</p>
      )}

      {v2?.incomplete && (
        <p className={styles.responseNote} role="status">
          My reply was cut short.
        </p>
      )}

      {!!response?.unanswered.length && (
        <div className={styles.unanswered}>
          <strong>Still unanswered</strong>
          <ul>
            {response.unanswered.map((entry, index) => (
              <li key={index}>{entry}</li>
            ))}
          </ul>
        </div>
      )}

      {!v2 && !!citations.length && (
        <div
          className={styles.citationRow}
          aria-label="Cited sources"
        >
          {citations.map((citation, index) => (
            <button
              className={styles.citationCard}
              key={citation.id}
              onClick={() => openSources(citation.id)}
            >
              <span className={styles.citationIcon}>
                <Icon name="source" size={17} />
              </span>

              <span className={styles.citationLabel}>
                <strong>{citation.title ?? citation.id}</strong>
                <small>{scopeName(citation.continuity)}</small>
              </span>

              <span
                className={styles.citationNumber}
                aria-label={`Source ${index + 1}`}
              >
                {index + 1}
              </span>
            </button>
          ))}
        </div>
      )}

      <div className={styles.messageActions}>
        <CopyButton text={message.text} />

        {regenerate && (
          <button
            className={styles.quietButton}
            onClick={regenerate}
            aria-label="Regenerate latest answer"
            title="Regenerate latest answer"
          >
            <Icon name="refresh" size={16} />
          </button>
        )}

        {!!citations.length && (
          <button
            className={styles.quietButton}
            onClick={() => openSources()}
          >
            <Icon name="layers" size={15} />
            Sources
          </button>
        )}
      </div>

      {!!v2?.followups.length && follow && (
        <div
          className={styles.followups}
          aria-label="Follow-up questions"
        >
          {v2.followups.map(question => (
            <button
              key={question}
              className={styles.quietButton}
              onClick={() => follow(question)}
            >
              <Icon name="arrow" size={15} />
              {question}
            </button>
          ))}
        </div>
      )}
    </article>
  );

}

function safeUrl(value: string | null) {
  try {
    const url = new URL(value ?? "");
    return ["https:", "http:"].includes(url.protocol) ? url.href : undefined;
  } catch {
    return undefined;
  }
}

function SourceLink({ value, label }: { value: string | null; label: string }) {
  const href = safeUrl(value);
  return href ? <a href={href} target="_blank" rel="noreferrer">{label}<Icon name="external" size={14} /></a> : <span>{label}</span>;
}

function SourceCard({ citation, index, response }: { citation: Citation; index: number; response: AssistantResponse }) {
  const claims = response.claims.filter(claim => claim.refs.includes(citation.id));
  const wikipedia = citation.source_type === "wikipedia_article"
    || /^https?:\/\/[^/]+\.wikipedia\.org\//i.test(citation.source_url);
  const knownContinuity = !["unresolved", "unknown"].includes(citation.continuity);
  return <section className={styles.sourceDetail}>
    <div className={styles.sourceHeading}><span className={styles.citationIcon}>{index + 1}</span>
      <div><h3>{citation.title ?? "Source"}</h3>
        {wikipedia && <span>Wikipedia · Secondary source</span>}
      </div>
    </div>
    {citation.excerpt && <blockquote className={styles.sourceExcerpt}>{citation.excerpt}</blockquote>}
    <dl>
      {knownContinuity && <div><dt>Continuity</dt><dd>{scopeName(citation.continuity)}</dd></div>}
      {citation.section && <div><dt>Section</dt><dd>{citation.section}</dd></div>}
      {citation.revision_id && <div><dt>Revision</dt><dd>{citation.revision_id}</dd></div>}
      {citation.attribution && <div><dt>Attribution</dt><dd><SourceLink value={citation.attribution_url} label={citation.attribution} /></dd></div>}
      {citation.license && <div><dt>License</dt><dd><SourceLink value={citation.license_url} label={citation.license} /></dd></div>}
    </dl>
    {!!claims.length && <div className={styles.claims}><h4>Linked claims</h4><ul>
      {claims.map((claim, index) => <li key={index}>{claim.kind === "inference" && <strong>Inference · </strong>}{claim.text}</li>)}
    </ul></div>}
    <div className={styles.openReference}><SourceLink value={citation.source_url} label={wikipedia ? "Open Wikipedia source" : "Open source"} /></div>
  </section>;
}

export function SourceList({ selection }: { selection: SourceSelection }) {
  return <div className={styles.sourceList}>
    {selection.response.citations.map((citation, index) =>
      (!selection.sourceId || citation.id === selection.sourceId) &&
      <SourceCard key={citation.id} citation={citation} index={index} response={selection.response} />)}
  </div>;
}

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import type { AssistantResponse, Citation, Message, Segment } from "./api";
import { Icon } from "./Icon";
import styles from "./workspace.module.css";

const names: Record<string, string> = {
  mcu: "MCU", marvel_comics: "Marvel Comics", other_adaptation: "Other adaptations",
  mixed: "Mixed continuity", unresolved: "Continuity unresolved", unknown: "Continuity unknown",
};

export function scopeName(value: string) {
  return names[value] ?? value.replaceAll("_", " ");
}

const statuses: Record<string, string> = {
  partial: "Partial coverage", insufficient: "Insufficient evidence", ambiguous: "Clarification needed",
  conflicting: "Conflicting evidence", speculative: "Speculation", out_of_domain: "Outside corpus",
  clarification_needed: "Clarification needed", technical_failure: "Answer unavailable",
};

export interface SourceSelection {
  messageId: string;
  response: AssistantResponse;
  sourceId?: string;
}

export function BrandMark({ hero = false }: { hero?: boolean }) {
  return <span className={hero ? styles.heroMark : styles.brandMark} aria-hidden="true">
    <svg viewBox="0 0 42 42" fill="none">
      <path d="M13.5 9 9 13.5v15l4.5 4.5h15l4.5-4.5v-15L28.5 9z" fill="currentColor" opacity=".22" />
      <path d="M12 9H9v3m21-3h3v3M9 30v3h3m21-3v3h-3M15.5 15v12m11-12v12m-11-6h11" stroke="currentColor" strokeWidth="2.65" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  </span>;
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

const basisNames = {
  conversation: "", sourced: "", general: "General knowledge · unverified", speculation: "Speculation",
};

const echoedBasisLabels = {
  general: /^(?:#{1,6}[ \t]+)?(?:\*\*|__)?(?:general knowledge(?:[ \t]*[·–—-][ \t]*unverified|[ \t]+\(unverified\))?|unverified general knowledge)(?:(?:\*\*|__)?[ \t]*:[ \t]*(?:\*\*|__)?|(?:\*\*|__)?[ \t]*(?=\n|$))[ \t]*\n*/i,
  speculation: /^(?:#{1,6}[ \t]+)?(?:\*\*|__)?(?:speculation|hypothetical reasoning)(?:(?:\*\*|__)?[ \t]*:[ \t]*(?:\*\*|__)?|(?:\*\*|__)?[ \t]*(?=\n|$))[ \t]*\n*/i,
};

function answerText(segment: Segment) {
  const basis = segment.basis;
  return basis === "general" || basis === "speculation"
    ? segment.text.trimStart().replace(echoedBasisLabels[basis], "")
    : segment.text;
}

function Markdown({ text }: { text: string }) {
  return <ReactMarkdown skipHtml disallowedElements={["a", "img"]} unwrapDisallowed>{text}</ReactMarkdown>;
}

export function TranscriptMessage({ message, inspect, follow }: { message: Message; inspect: (selection: SourceSelection) => void; follow?: (question: string) => void }) {
  if (message.role === "user") return <div className={styles.userTurn}>
    <p>{message.text}</p><span className={styles.userMark} aria-hidden="true">You</span>
  </div>;
  const response = message.response;
  const v2 = response?.v2;
  const showStatus = !v2 || (response.abstained && (message.status !== "clarification_needed" ||
    (v2.clarification_choices?.length ?? 0) >= 2));
  const label = message.status && showStatus ? statuses[message.status] : null;
  const scopes = response?.continuity;
  const continuity = scopes ? [...new Set([...scopes.media, ...scopes.universes, ...(scopes.explicit_filter ? [scopes.explicit_filter] : [])])] : [];
  const citations = response?.citations ?? [];
  const segments = response?.v2?.segments ?? [];
  const openSources = (sourceId?: string) => {
    if (response) inspect({ messageId: message.id, response, sourceId });
  };
  return <article className={styles.assistantTurn} aria-label="H.E.R.B.I.E. response">
    <div className={styles.byline}><BrandMark /><strong>H.E.R.B.I.E.</strong>
      {continuity.map(scope => <span key={scope} className={styles.continuityPill}>{scopeName(scope)}</span>)}
      {scopes?.status === "universe_unverified" && <span className={styles.statusPill}>Universe unverified</span>}
    </div>
    {label && <div className={styles.statusLine}><span className={styles.statusPill}>{label}</span></div>}
    {response?.v2 ? segments.map((segment, index) => <div className={styles.answer} key={index}>
      {basisNames[segment.basis] && segment.basis !== segments[index - 1]?.basis &&
        <span className={styles.basis}>{basisNames[segment.basis]}</span>}
      {segment.continuity && segment.continuity !== segments[index - 1]?.continuity &&
        !continuity.includes(segment.continuity) && <span className={styles.basis}>{scopeName(segment.continuity)}</span>}
      <Markdown text={answerText(segment)} />
      {segment.refs.map(ref => {
        const number = citations.findIndex(citation => citation.id === ref) + 1;
        return number > 0 && <button key={ref} className={styles.inlineSource} onClick={() => openSources(ref)}
          aria-label={`Inspect source ${number}`}>{number}</button>;
      })}
    </div>) : <p className={styles.answer}>{message.text}</p>}
    {v2?.incomplete && <p className={styles.basis} role="status">Response incomplete</p>}
    {response?.v2?.retrieval_unavailable && <p className={styles.basis}>Some source lookup was unavailable.</p>}
    {!!response?.unanswered.length && <div className={styles.unanswered}>
      <strong>Still unanswered</strong>
      <ul>{response.unanswered.map((entry, index) => <li key={index}>{entry}</li>)}</ul>
    </div>}
    {!!citations.length && <div className={styles.citationRow} aria-label="Cited sources">
      {citations.map((citation, index) => <button className={styles.citationCard} key={citation.id} onClick={() => openSources(citation.id)}>
        <span className={styles.citationIcon}><Icon name="source" size={17} /></span>
        <span className={styles.citationLabel}><strong>{citation.title ?? citation.id}</strong><small>{scopeName(citation.continuity)}</small></span>
        <span className={styles.citationNumber} aria-label={`Source ${index + 1}`}>{index + 1}</span>
      </button>)}
    </div>}
    <div className={styles.messageActions}>
      <CopyButton text={message.text} />
      {follow && response?.v2?.followups.map((question, index) =>
        <button key={index} className={styles.quietButton} onClick={() => follow(question)}>{question}</button>)}
      {!!citations.length && <button className={styles.quietButton} onClick={() => openSources()}>
        <Icon name="layers" size={15} /> Sources
      </button>}
    </div>
  </article>;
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
  return <section className={styles.sourceDetail}>
    <div className={styles.sourceHeading}><span className={styles.citationIcon}>{index + 1}</span>
      <div><h3>{citation.title ?? citation.id}</h3><span>{scopeName(citation.continuity)}</span></div>
    </div>
    <dl>
      {citation.section && <div><dt>Section</dt><dd>{citation.section}</dd></div>}
      <div><dt>Revision</dt><dd>{citation.revision_id ?? "Unavailable"}</dd></div>
      <div><dt>Attribution</dt><dd><SourceLink value={citation.attribution_url} label={citation.attribution ?? "Unavailable"} /></dd></div>
      <div><dt>License</dt><dd><SourceLink value={citation.license_url} label={citation.license ?? "Unavailable"} /></dd></div>
    </dl>
    {!!claims.length && <div className={styles.claims}><h4>Linked claims</h4><ul>
      {claims.map((claim, index) => <li key={index}>{claim.kind === "inference" && <strong>Inference · </strong>}{claim.text}</li>)}
    </ul></div>}
    <div className={styles.openReference}><SourceLink value={citation.source_url} label="Open source" /></div>
  </section>;
}

export function SourceList({ selection }: { selection: SourceSelection }) {
  return <div className={styles.sourceList}>
    {selection.response.citations.map((citation, index) =>
      (!selection.sourceId || citation.id === selection.sourceId) &&
      <SourceCard key={citation.id} citation={citation} index={index} response={selection.response} />)}
  </div>;
}

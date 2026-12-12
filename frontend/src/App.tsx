import * as Dialog from "@radix-ui/react-dialog";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Icon } from "./Icon";
import { providerNames } from "./api";
import { BrandMark, SourceList, TranscriptMessage, type SourceSelection } from "./Transcript";
import { conversationTitle, useWorkspace } from "./useWorkspace";
import styles from "./workspace.module.css";

type Theme = "system" | "light" | "dark";
type Panel = "history" | "sources" | "rename" | "delete";

function getTheme(): Theme {
  const value = localStorage.getItem("herbie-theme");
  return value === "dark" || value === "light" ? value : "system";
}

function useWideScreen() {
  const query = "(min-width: 1100px)";
  const [wide, setWide] = useState(() => matchMedia(query).matches);
  useEffect(() => {
    const media = matchMedia(query);
    const update = () => setWide(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return wide;
}

function Modal({ panel, title, children, close, busy, opener }: {
  panel: Panel;
  title: string;
  children: ReactNode;
  close: () => void;
  busy: boolean;
  opener: HTMLElement | null;
}) {
  return <Dialog.Root open onOpenChange={open => { if (!open && !busy) close(); }}>
    <Dialog.Portal>
      <Dialog.Overlay className={styles.overlay} />
      <Dialog.Content className={`${styles.dialog} ${styles[panel + "Dialog"] ?? ""}`}
        aria-describedby={undefined} onCloseAutoFocus={event => { event.preventDefault(); opener?.focus(); }}>
        <div className={styles.panelHeader}><Dialog.Title>{title}</Dialog.Title>
          <Dialog.Close asChild><button className={styles.iconButton} disabled={busy} aria-label="Close"><Icon name="close" /></button></Dialog.Close>
        </div>
        {children}
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>;
}

const suggestions = [
  { icon: "bolt", label: "Thor’s hammer", question: "What is Thor’s hammer called?" },
  { icon: "layers", label: "Comics vs. MCU", question: "How does Scarlet Witch differ between Marvel Comics and the MCU?" },
  { icon: "globe", label: "Earth-616", question: "What does the available evidence say about Doctor Doom in Earth-616?" },
] as const;

export function App() {
  const ws = useWorkspace();
  const wide = useWideScreen();
  const [theme, setTheme] = useState<Theme>(getTheme);
  const [panel, setPanel] = useState<Panel | null>(null);
  const [sources, setSources] = useState<SourceSelection | null>(null);
  const [renameTitle, setRenameTitle] = useState("");
  const [universe, setUniverse] = useState("");
  const opener = useRef<HTMLElement | null>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const sourceHeading = useRef<HTMLHeadingElement>(null);
  const busy = ws.work !== null;
  const currentTitle = conversationTitle(ws.current);
  const empty = !ws.messages.length && !ws.pending;

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("herbie-theme", theme);
  }, [theme]);

  const latestId = ws.messages.at(-1)?.id;
  useEffect(() => {
    const transcript = ws.transcriptRef.current;
    if (transcript && (latestId || ws.pending)) transcript.scrollTop = transcript.scrollHeight;
  }, [latestId, ws.pending]);

  useEffect(() => {
    if (sources && wide) sourceHeading.current?.focus();
  }, [sources, wide]);

  function showPanel(next: Panel) {
    opener.current = document.activeElement as HTMLElement;
    setPanel(next);
  }

  function closeSources() {
    setSources(null);
    setPanel(null);
    if (wide) opener.current?.focus();
  }

  function inspect(selection: SourceSelection) {
    opener.current = document.activeElement as HTMLElement;
    setSources(selection);
    if (!wide) setPanel("sources");
  }

  function start() {
    ws.start();
    setSources(null);
    setPanel(null);
    requestAnimationFrame(() => textarea.current?.focus());
  }

  function open(id: string) {
    setSources(null);
    setPanel(null);
    void ws.open(id);
  }

  const submit = () => void ws.send(universe);

  const history = <>
    <button className={styles.newChat} onClick={start} disabled={busy}><Icon name="plus" /> New Chat</button>
    <div className={styles.navHeader}>Conversations</div>
    <nav className={styles.history} aria-label="Saved conversations">
      {ws.list.map(conversation => <button key={conversation.id} type="button"
        title={conversationTitle(conversation)}
        aria-current={ws.current?.id === conversation.id ? "page" : undefined}
        disabled={busy} onClick={() => open(conversation.id)}>
        <Icon name="chat" size={17} /><span>{conversationTitle(conversation)}</span>
      </button>)}
      {!ws.list.length && <p className={styles.historyEmpty}>{ws.work === "opening" ? "Loading conversations…" : "New conversations appear here."}</p>}
      {ws.listOffset !== null && <button className={styles.more} disabled={busy} onClick={() => void ws.moreHistory()}>Load more</button>}
    </nav>
    <div className={styles.themeDock}>
      <span>Appearance</span>
      <div className={styles.themeGroup} role="group" aria-label="Appearance">
        {(["system", "light", "dark"] as const).map(value =>
          <button key={value} type="button" title={value} aria-label={`${value[0].toUpperCase()}${value.slice(1)} theme`}
            aria-pressed={theme === value} onClick={() => setTheme(value)}>
            <Icon name={value === "light" ? "sun" : value === "dark" ? "moon" : "system"} size={17} />
          </button>)}
      </div>
    </div>
  </>;

  return <main className={styles.appShell}>
    <aside className={styles.sidebar}>
      <div className={styles.wordmark}><BrandMark /><span>H.E.R.B.I.E.</span></div>
      {history}
    </aside>
    <section className={`${styles.workspace} ${empty ? styles.emptyWorkspace : ""}`} aria-label="Conversation">
      <header className={styles.toolbar}>
        <button className={`${styles.iconButton} ${styles.mobileOnly}`} onClick={() => showPanel("history")} aria-label="Open conversation history"><Icon name="menu" /></button>
        <div className={styles.toolbarTitle}><Icon name="chat" /><h1>{currentTitle}</h1></div>
        {!!ws.current && <div className={styles.toolbarActions}>
          <button className={styles.iconButton} disabled={busy} aria-label="Rename conversation" title="Rename conversation" onClick={() => { setRenameTitle(ws.current?.title ?? ""); showPanel("rename"); }}><Icon name="edit" size={17} /></button>
          <button className={styles.iconButton} disabled={busy} aria-label="Delete conversation" title="Delete conversation" onClick={() => showPanel("delete")}><Icon name="trash" size={17} /></button>
        </div>}
      </header>
      <div className={`${styles.transcript} ${empty ? styles.emptyTranscript : ""}`} ref={ws.transcriptRef}>
        {empty ? <section className={styles.welcome} aria-labelledby="welcome-title">
          <BrandMark hero />
          <h2 id="welcome-title">Ask <em>H.E.R.B.I.E.</em></h2>
          <p>Explore Marvel Comics, the MCU, and the continuities in between.</p>
          <div className={styles.suggestions} aria-label="Suggested questions">
            {suggestions.map(({ icon, label, question }) => <button className={styles.suggestion} key={label} disabled={busy} onClick={() => { ws.setDraft(question); textarea.current?.focus(); }}>
              <Icon name={icon} size={17} /> {label} <Icon name="arrow" size={15} />
            </button>)}
          </div>
        </section> : <div className={styles.turns}>
          {ws.messageOffset !== null && <button className={styles.quietButton} onClick={() => void ws.older()} disabled={busy}>Load earlier messages</button>}
          {ws.messages.map(message => <TranscriptMessage key={message.id} message={message} inspect={inspect} follow={busy ? undefined : question => { ws.setDraft(question); textarea.current?.focus(); }} />)}
          {ws.pending && <div className={styles.pendingTurn}><div className={styles.userTurn}>
            <p>{ws.pending}</p><span className={styles.userMark} aria-hidden="true">You</span>
          </div><p className={styles.waiting} role="status"><span /> {ws.capabilities?.engine === "v2" ? "Working on your reply…" : "Looking for supporting sources…"}</p></div>}
        </div>}
      </div>
      <div className={styles.composerDock}>
        {ws.notice && panel !== "rename" && panel !== "delete" && <div className={styles.notice} role="alert"><Icon name="help" size={18} />
          <span>{ws.notice}</span>
          {!ws.current && !ws.list.length && <button onClick={ws.refreshHistory} disabled={busy}>Refresh history</button>}
        </div>}
        <form className={styles.composer} onSubmit={(event: FormEvent) => { event.preventDefault(); submit(); }}>
          <label className={styles.srOnly} htmlFor="question">Ask a Marvel question</label>
          <textarea id="question" ref={textarea} placeholder="Ask a Marvel question…" value={ws.draft} maxLength={8191}
            readOnly={ws.work === "sending"} rows={2}
            onChange={event => ws.setDraft(event.target.value)}
            onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); if (!busy && ws.draft.trim()) submit(); } }} />
          <div className={styles.composerActions}>
            <div className={styles.scopeRow}><div className={styles.selectShell}><Icon name="layers" size={16} />
              <select aria-label="Continuity" disabled={busy} value={ws.scope} onChange={event => ws.setScope(event.target.value)}>
                <option value="">Automatic continuity</option><option value="mcu">MCU</option><option value="marvel_comics">Marvel Comics</option>
                <option value="other_adaptation">Other adaptations</option><option value="universe">Specific universe</option>
              </select><Icon name="chevron" size={14} />
            </div>
            {ws.scope === "universe" && <input className={styles.universeInput} aria-label="Universe identifier" placeholder="Earth-616"
              maxLength={18} disabled={busy} value={universe} onChange={event => setUniverse(event.target.value)} />}
            {ws.capabilities?.engine === "v2" && <div className={styles.selectShell}>
              <select aria-label="Answer provider" disabled={busy} value={ws.selection}
                aria-describedby={ws.providerOption?.reason ? "provider-state" : undefined}
                onChange={event => ws.setSelection(event.target.value)}>
                {ws.capabilities.providers.flatMap(option => {
                  const choices = option.models?.length ? option.models : [{
                    id: option.model ?? "", available: option.available,
                    availability_state: option.availability_state ?? (option.available ? "ready" : "unverified"),
                    reason: option.reason ?? "",
                  }];
                  return choices.map(choice => {
                    const value = choice.id === option.model || !choice.id ? option.id : `${option.id}|${choice.id}`;
                    const name = option.label || providerNames[option.id];
                    const state = choice.availability_state.replaceAll("_", " ");
                    return <option key={value} value={value} disabled={!choice.available} title={choice.reason}>
                      {name}{choice.id && ` · ${choice.id}`} · {state}
                    </option>;
                  });
                })}
              </select><Icon name="chevron" size={14} />
            </div>}
            </div>
            <button className={styles.send} aria-label="Send question" type="submit" disabled={busy || !ws.draft.trim() || ws.providerOption?.available === false}><Icon name="send" size={20} /></button>
          </div>
          {ws.providerOption?.reason && <small id="provider-state">{ws.providerOption.reason}</small>}
        </form>
      </div>
    </section>
    {sources && wide && <aside className={styles.sourcePanel} aria-label="Sources">
      <div className={styles.panelHeader}><h2 tabIndex={-1} ref={sourceHeading}>Sources</h2>
        <button className={styles.iconButton} onClick={closeSources} aria-label="Close sources"><Icon name="close" /></button></div>
      <SourceList selection={sources} />
    </aside>}
    {panel === "history" && <Modal panel="history" title="H.E.R.B.I.E." close={() => setPanel(null)} busy={false} opener={opener.current}>{history}</Modal>}
    {sources && !wide && <Modal panel="sources" title="Sources" close={closeSources} busy={false} opener={opener.current}><SourceList selection={sources} /></Modal>}
    {panel === "rename" && <Modal panel="rename" title="Rename conversation" close={() => setPanel(null)} busy={busy} opener={opener.current}>
      <form className={styles.modalForm} onSubmit={async event => { event.preventDefault(); if (await ws.rename(renameTitle.trim())) setPanel(null); }}>
        <label htmlFor="rename">Title</label><input id="rename" maxLength={80} required value={renameTitle} onChange={event => setRenameTitle(event.target.value)} />
        {ws.notice && <p role="alert">{ws.notice}</p>}
        <div className={styles.dialogActions}><Dialog.Close className={styles.quietButton} disabled={busy}>Cancel</Dialog.Close>
          <button className={styles.primary} disabled={busy || !renameTitle.trim()}>Save title</button></div>
      </form>
    </Modal>}
    {panel === "delete" && <Modal panel="delete" title="Delete conversation?" close={() => setPanel(null)} busy={busy} opener={opener.current}>
      <div className={styles.modalForm}><p>The conversation and its saved messages will be deleted.</p>
        {ws.notice && <p role="alert">{ws.notice}</p>}
        <div className={styles.dialogActions}><Dialog.Close className={styles.quietButton} disabled={busy}>Cancel</Dialog.Close>
          <button className={styles.danger} disabled={busy} onClick={async () => { if (await ws.remove()) { setPanel(null); setSources(null); } }}>Delete</button></div>
      </div>
    </Modal>}
  </main>;
}

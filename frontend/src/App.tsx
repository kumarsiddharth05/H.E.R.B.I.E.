import * as Dialog from "@radix-ui/react-dialog";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Icon } from "./Icon";
import { api, providerNames, type Conversation, type ModelOption } from "./api";
import { Wordmark } from "./Brand";
import { SourceList, TranscriptMessage, type SourceSelection } from "./Transcript";
import { conversationTitle, useWorkspace } from "./useWorkspace";
import styles from "./workspace.module.css";

type Theme = "system" | "light" | "dark";
type Panel = "history" | "sources" | "rename" | "delete" | "settings" | "models";

function getTheme(): Theme {
  const value = localStorage.getItem("herbie-theme");
  return value === "dark" || value === "light" || value === "system" ? value : "dark";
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

function Modal({ panel, title, children, close, busy, opener, menuOpen }: {
  panel: Panel;
  title: string;
  children: ReactNode;
  close: () => void;
  busy: boolean;
  opener: HTMLElement | null;
  menuOpen?: boolean;
}) {
  return <Dialog.Root open onOpenChange={open => { if (!open && !busy) close(); }}>
    <Dialog.Portal>
      <Dialog.Overlay className={styles.overlay} />
      <Dialog.Content className={`${styles.dialog} ${styles[panel + "Dialog"] ?? ""}`}
        onEscapeKeyDown={event => { if (menuOpen) event.preventDefault(); }}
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
  "Explore Doctor Doom’s psychology and why he believes humanity would be safer under his rule.",
  "Take me through the origins of the Marvel multiverse and the forces that govern its existence.",
  "Explore how Venom evolved from Spider-Man’s nightmare into an antihero with his own identity.",
  "Explain how the Infinity Stones differ between Marvel Comics and the MCU.",
  "Take me into the rabbit hole of Loki’s relationship with identity, destiny and free will.",
  "Explore the cosmic hierarchy of Marvel, from the Celestials to the One Above All.",
  "Why does Magneto’s idea of mutant survival put him at odds with Professor X?",
  "What does the Silver Surfer give up by becoming Galactus’s herald?",
];

type ConversationMenu = { conversation: Conversation; x: number; y: number; anchor: HTMLElement };

function HistoryMenu({ target, close, action }: {
  target: ConversationMenu;
  close: () => void;
  action: (next: "rename" | "delete") => void;
}) {
  const menu = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = menu.current!;
    element.showPopover();
    const { width, height } = element.getBoundingClientRect();
    element.style.left = `${Math.max(8, Math.min(target.x, window.innerWidth - width - 8))}px`;
    element.style.top = `${Math.max(8, Math.min(target.y, window.innerHeight - height - 8))}px`;
    element.querySelector("button")?.focus();
    const dismiss = (event: PointerEvent) => { if (!element.contains(event.target as Node)) close(); };
    const resize = () => close();
    document.addEventListener("pointerdown", dismiss, true);
    window.addEventListener("resize", resize);
    return () => {
      document.removeEventListener("pointerdown", dismiss, true);
      window.removeEventListener("resize", resize);
    };
  }, [target]);
  return <div ref={menu} popover="manual" className={styles.historyMenu} role="menu"
    aria-label={`Actions for ${conversationTitle(target.conversation)}`}
    onKeyDown={event => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        close();
        target.anchor.focus();
      } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
        event.preventDefault();
        const buttons = [...event.currentTarget.querySelectorAll("button")];
        const active = buttons.indexOf(document.activeElement as HTMLButtonElement);
        const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1
          : (active + (event.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length;
        buttons[next]?.focus();
      } else if (event.key === "Tab") {
        close();
        target.anchor.focus();
      }
    }}>
    <button role="menuitem" onClick={() => action("rename")}><Icon name="edit" size={16} />Rename conversation</button>
    <button role="menuitem" onClick={() => action("delete")}><Icon name="trash" size={16} />Delete conversation</button>
  </div>;
}

export function App() {
  const ws = useWorkspace();
  const wide = useWideScreen();
  const [theme, setTheme] = useState<Theme>(getTheme);
  const [panel, setPanel] = useState<Panel | null>(null);
  const [sources, setSources] = useState<SourceSelection | null>(null);
  const [renameTitle, setRenameTitle] = useState("");
  const [collapsed, setCollapsed] = useState(false);
  const [historySearch, setHistorySearch] = useState("");
  const [matches, setMatches] = useState<Awaited<ReturnType<typeof api.list>> | null>(null);
  const [searchFailed, setSearchFailed] = useState(false);
  const search = historySearch.trim();
  const [contextMenu, setContextMenu] = useState<ConversationMenu | null>(null);
  const [managed, setManaged] = useState<Conversation | null>(null);
  const [suggestionGroup, setSuggestionGroup] = useState(() => new Date().getDate() % 2);
  const opener = useRef<HTMLElement | null>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const followScroll = useRef(true);
  const submitted = useRef(false);
  const sourceHeading = useRef<HTMLHeadingElement>(null);
  const busy = ws.work !== null;
  const currentTitle = conversationTitle(ws.current);
  const empty = !ws.current && !ws.messages.length && !ws.pending && !ws.failed;

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("herbie-theme", theme);
  }, [theme]);

  useEffect(() => {
    setMatches(null);
    setSearchFailed(false);
    if (!search) return;
    let active = true;
    const timer = window.setTimeout(() => {
      void api.list(0, search).then(result => {
        if (active) setMatches(result);
      }).catch(() => { if (active) setSearchFailed(true); });
    }, 200);
    return () => { active = false; window.clearTimeout(timer); };
  }, [search, ws.list]);

  const latestId = ws.messages.at(-1)?.id;
  useEffect(() => {
    const transcript = ws.transcriptRef.current;
    if (transcript && followScroll.current && (latestId || ws.pending)) {
      const answer = transcript.querySelector("article:last-child");
      if (submitted.current && !ws.pending && answer) {
        const top = answer.getBoundingClientRect().top - transcript.getBoundingClientRect().top;
        transcript.scrollTop += top - 22;
      } else {
        transcript.scrollTop = transcript.scrollHeight;
      }
    }
    submitted.current = Boolean(ws.pending);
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
    followScroll.current = true;
    ws.start();
    setSuggestionGroup(group => 1 - group);
    setSources(null);
    setPanel(null);
    requestAnimationFrame(() => textarea.current?.focus());
  }

  function open(id: string) {
    setSources(null);
    setPanel(null);
    followScroll.current = true;
    void ws.open(id);
  }

  const submit = (question?: string) => void ws.send(question);
  const menu = contextMenu && <HistoryMenu target={contextMenu} close={() => setContextMenu(null)} action={next => {
    setManaged(contextMenu.conversation);
    setRenameTitle(contextMenu.conversation.title ?? "");
    opener.current = contextMenu.anchor;
    setContextMenu(null);
    setPanel(next);
  }} />;
  const showMenu = (conversation: Conversation, anchor: HTMLElement, x?: number, y?: number) => {
    const bounds = anchor.getBoundingClientRect();
    setContextMenu({ conversation, anchor, x: x ?? bounds.left, y: y ?? bounds.bottom });
  };

  const history = <>
    <button className={styles.newChat} aria-label="New Chat" onClick={start} disabled={busy}><Icon name="plus" /> <span>New conversation</span></button>
    <label className={styles.historySearch}><Icon name="search" size={16} />
      <input type="search" aria-label="Search conversations" placeholder="Search conversations"
        value={historySearch} maxLength={80} onChange={event => setHistorySearch(event.target.value)} />
    </label>
    <div className={styles.navHeader}>Conversations</div>
    <nav className={styles.history} aria-label="Saved conversations">
      {(search ? matches?.conversations ?? [] : ws.list).map(conversation => <div className={styles.historyRow} key={conversation.id}>
        <button type="button" title={conversationTitle(conversation)}
          aria-current={ws.current?.id === conversation.id ? "page" : undefined}
          aria-haspopup="menu" disabled={busy} onClick={() => open(conversation.id)}
          onContextMenu={event => {
            event.preventDefault();
            if (!busy) showMenu(conversation, event.currentTarget, event.clientX || undefined, event.clientY || undefined);
          }}
          onKeyDown={event => {
            if (event.key === "ContextMenu" || (event.key === "F10" && event.shiftKey)) {
              event.preventDefault();
              showMenu(conversation, event.currentTarget);
            }
          }}>
          <Icon name="chat" size={17} /><span>{conversationTitle(conversation)}</span>
        </button>
        <button type="button" className={styles.historyOptions} disabled={busy} aria-haspopup="menu"
          aria-label={`Actions for ${conversationTitle(conversation)}`}
          onClick={event => showMenu(conversation, event.currentTarget)}>⋯</button>
      </div>)}
      {!search && !ws.list.length && <p className={styles.historyEmpty}>{ws.work === "opening" ? "Loading conversations…" : "New conversations appear here."}</p>}
      {searchFailed && <p className={styles.historyEmpty} role="status">Conversation search is unavailable.</p>}
      {search && matches && !matches.conversations.length && <p className={styles.historyEmpty}>No matching conversations.</p>}
      {search && matches && matches.pagination.next_offset !== null && <button className={styles.more}
        onClick={() => {
          const offset = matches.pagination.next_offset;
          if (offset === null) return;
          void api.list(offset, search).then(page => setMatches(current =>
            current === matches ? { ...page, conversations: [...matches.conversations, ...page.conversations] } : current
          )).catch(() => setSearchFailed(true));
        }}>Load more results</button>}
      {!search && ws.listOffset !== null && <button className={styles.more} disabled={busy} onClick={() => void ws.moreHistory()}>Load more</button>}
    </nav>
    <button className={styles.settings} type="button" onClick={() => showPanel("settings")}>
      <Icon name="sun" size={17} /> Settings
    </button>
  </>;

  const appearance = <div className={styles.themeDock}>
      <span>Appearance</span>
      <div className={styles.themeGroup} role="group" aria-label="Appearance">
        {(["system", "light", "dark"] as const).map(value =>
          <button key={value} type="button" title={value} aria-label={`${value[0].toUpperCase()}${value.slice(1)} theme`}
            aria-pressed={theme === value} onClick={() => setTheme(value)}>
            <Icon name={value === "light" ? "sun" : value === "dark" ? "moon" : "system"} size={17} />
          </button>)}
      </div>
    </div>;

  const modelProviders = ws.capabilities?.providers.flatMap(provider => {
    const models: ModelOption[] = provider.models?.length ? provider.models : [{
      id: provider.model ?? "", available: provider.available,
      availability_state: provider.availability_state ?? (provider.available ? "ready" : "unverified"),
      reason: provider.reason ?? "",
      application_qualified: provider.available,
    }];
    const relevant = models.filter(model =>
      model.standalone_verified ?? (provider.available && !["sambanova", "inferbase", "ovhcloud"].includes(provider.id))
    );
    return relevant.length ? [{
      name: provider.label || providerNames[provider.id],
      choices: relevant.map(model => ({
        ...model, label: model.label || (model.id || providerNames[provider.id]),
        value: model.id === provider.model || !model.id ? provider.id : `${provider.id}|${model.id}`,
      })),
    }] : [];
  }) ?? [];
  const normal = (model: ModelOption) => (model.application_qualified ?? model.available) && !model.experimental;
  const currentGroup = modelProviders.find(group => group.choices.some(model => model.value === ws.selection));
  const selectedModel = currentGroup?.choices.find(model => model.value === ws.selection);
  const trials = modelProviders.filter(group => group.choices.some(model => !normal(model)));
  const modelSettings = <div className={styles.modelSettings}>
    <p>Test a free route with one saved conversation turn. Decide and Compose must both finish before the model is qualified.</p>
    {trials.map(group => <section key={group.name} aria-label={group.name}>
      <h3>{group.name}</h3>
      {group.choices.filter(model => !normal(model)).map(model => <div className={styles.modelTrial} key={model.value}>
        <div><strong>{model.label}</strong><small>{model.experimental ? "Experimental · " : ""}{
          model.application_qualified ? "Qualified" :
          model.availability_state === "qualification_pending" ? "Standalone verified · app test pending"
            : model.availability_state.replaceAll("_", " ")
        }</small>{!model.available && model.reason && <small>{model.reason}</small>}</div>
        <button className={styles.quietButton} disabled={busy || !model.available} onClick={() => {
          ws.setSelection(model.value, !model.application_qualified);
          setPanel(null);
          if (!model.application_qualified) requestAnimationFrame(() => textarea.current?.focus());
        }}>{model.application_qualified ? "Select" : "Test"}</button>
      </div>)}
    </section>)}
    {!trials.length && <p>There are no pending models.</p>}
  </div>;

  return <main className={`${styles.appShell} ${collapsed ? styles.collapsed : ""}`}>
    <aside className={styles.sidebar}>
      <div className={styles.wordmark}>
        <Wordmark />
        <button className={styles.iconButton} aria-label={collapsed ? "Expand conversation sidebar" : "Collapse conversation sidebar"}
          aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)}><Icon name="panel" size={17} /></button>
      </div>
      {history}
    </aside>
    <section className={`${styles.workspace} ${empty ? styles.emptyWorkspace : ""}`} aria-label="Conversation">
      <header className={styles.toolbar}>
        <button className={`${styles.iconButton} ${styles.mobileOnly}`} onClick={() => showPanel("history")} aria-label="Open conversation history"><Icon name="menu" /></button>
        <div className={styles.toolbarTitle}><h1>{empty ? "Marvel Intelligence" : currentTitle}</h1></div>
        {ws.capabilities?.engine === "v2" && <div className={styles.selectShell}>
          <span className={styles.providerDot} data-availability={ws.providerOption?.availability_state} aria-hidden="true" />
          <select aria-label="Answer provider" disabled={busy} value={ws.selection}
            title={selectedModel ? `${currentGroup?.name} · ${selectedModel.label}` : "Choose a model"}
            aria-describedby={ws.providerOption?.reason || ws.qualifying ? "provider-state" : undefined}
            onChange={event => ws.setSelection(event.target.value)}>
            {(!selectedModel || !normal(selectedModel)) && <option value={ws.selection} disabled>
              {selectedModel ? `${currentGroup?.name} · ${selectedModel.label}` : "Choose a qualified model"}
            </option>}
            {modelProviders.map(group => {
              const choices = group.choices.filter(normal);
              return choices.length > 0 && <optgroup key={group.name} label={group.name}>
                {choices.map(model => <option key={model.value} value={model.value} disabled={!model.available} title={model.reason}>
                  {model.value === ws.selection && model.label !== group.name ? `${group.name} · ` : ""}
                  {model.label}{model.availability_state === "rate_limited" ? " · Rate limited" : ""}
                </option>)}
              </optgroup>;
            })}
          </select><Icon name="chevron" size={14} />
        </div>}
      </header>
      <div className={`${styles.transcript} ${empty ? styles.emptyTranscript : ""}`} ref={ws.transcriptRef} onScroll={event => {
        const region = event.currentTarget;
        followScroll.current = region.scrollHeight - region.scrollTop - region.clientHeight < 100;
      }}>
        {empty ? <section className={styles.welcome} aria-labelledby="welcome-title">
          <Wordmark hero />
          <h2 id="welcome-title">Every universe has a story.</h2>
          <p>Explore the characters, worlds and stories that define Marvel.</p>
        </section> : <div className={styles.turns}>
          {ws.messageOffset !== null && <button className={styles.quietButton} onClick={() => void ws.older()} disabled={busy}>Load earlier messages</button>}
          {ws.messages.map(message => <TranscriptMessage key={message.id} message={message} inspect={inspect} follow={busy || ws.failed ? undefined : submit}
            regenerate={!busy && ws.capabilities?.engine === "v2" && message.id === latestId
              && ws.canSend && !ws.qualifying ? () => void ws.regenerate(message.id) : undefined} />)}
          {ws.work === "regenerating" && <p className={styles.waiting} role="status"><span /> Regenerating the latest reply…</p>}
          {ws.failed && !ws.pending && <div className={styles.pendingTurn}>
            <div className={styles.userTurn}><p>{ws.failed.question}</p></div>
            <div className={styles.failedActions}><span>HERBIE couldn’t finish this reply.</span>
              <button className={styles.quietButton} disabled={busy || !ws.canSend} onClick={() => void ws.retry()}>Retry message</button>
              <button className={styles.quietButton} disabled={busy} onClick={ws.dismissFailure}>Dismiss</button>
            </div>
          </div>}
          {ws.pending && <div className={styles.pendingTurn}><div className={styles.userTurn}>
            <p>{ws.pending}</p>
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
          <textarea id="question" ref={textarea} placeholder="Where should we explore next?" value={ws.draft} maxLength={8191}
            rows={1}
            onChange={event => ws.setDraft(event.target.value)}
            onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); if (!busy && ws.draft.trim()) submit(); } }} />
          <button className={styles.send} type="submit"
            disabled={busy || Boolean(ws.failed) || !ws.draft.trim() || !ws.canSend}>
            Ask HERBIE <Icon name="arrow" size={18} />
          </button>
          {(ws.qualifying || ws.providerOption?.reason) && <small id="provider-state">
            {ws.qualifying ? "The next message will test this model." : ws.providerOption?.reason}
          </small>}
        </form>
      </div>
      {empty && <div className={styles.suggestions} aria-label="Suggested requests">
        {suggestions.slice(suggestionGroup * 4, suggestionGroup * 4 + 4).map(question =>
          <button className={styles.suggestion} key={question}
            disabled={busy || !ws.canSend} onClick={() => submit(question)}>
            {question} <Icon name="arrow" size={17} />
          </button>)}
      </div>}
    </section>
    {panel !== "history" && menu}
    {sources && wide && <aside className={styles.sourcePanel} aria-label="Sources">
      <div className={styles.panelHeader}><h2 tabIndex={-1} ref={sourceHeading}>Sources</h2>
        <button className={styles.iconButton} onClick={closeSources} aria-label="Close sources"><Icon name="close" /></button></div>
      <SourceList selection={sources} />
    </aside>}
    {panel === "settings" && <Modal panel="settings" title="Settings" close={() => setPanel(null)} busy={false} opener={opener.current}>{appearance}
      {ws.capabilities?.engine === "v2" && <button className={styles.modelsLink} onClick={() => setPanel("models")}>
        Model settings
      </button>}
    </Modal>}
    {panel === "models" && <Modal panel="models" title="Model settings" close={() => setPanel(null)}
      busy={false} opener={opener.current}>{modelSettings}</Modal>}
    {panel === "history" && <Modal panel="history" title="H.E.R.B.I.E." menuOpen={Boolean(contextMenu)} close={() => { setPanel(null); setContextMenu(null); }} busy={false} opener={opener.current}>{history}{menu}</Modal>}
    {sources && !wide && <Modal panel="sources" title="Sources" close={closeSources} busy={false} opener={opener.current}><SourceList selection={sources} /></Modal>}
    {panel === "rename" && <Modal panel="rename" title="Rename conversation" close={() => setPanel(null)} busy={busy} opener={opener.current}>
      <form className={styles.modalForm} onSubmit={async event => { event.preventDefault(); if (managed && await ws.rename(managed.id, renameTitle.trim())) setPanel(null); }}>
        <label htmlFor="rename">Title</label><input id="rename" maxLength={80} required value={renameTitle} onChange={event => setRenameTitle(event.target.value)} />
        {ws.notice && <p role="alert">{ws.notice}</p>}
        <div className={styles.dialogActions}><Dialog.Close className={styles.quietButton} disabled={busy}>Cancel</Dialog.Close>
          <button className={styles.primary} disabled={busy || !renameTitle.trim()}>Save title</button></div>
      </form>
    </Modal>}
    {panel === "delete" && <Modal panel="delete" title="Delete conversation?" close={() => setPanel(null)} busy={busy} opener={opener.current}>
      <div className={styles.modalForm}><p>{managed ? `“${conversationTitle(managed)}” and its saved messages will be deleted.` : "This conversation will be deleted."}</p>
        {ws.notice && <p role="alert">{ws.notice}</p>}
        <div className={styles.dialogActions}><Dialog.Close className={styles.quietButton} disabled={busy}>Cancel</Dialog.Close>
          <button className={styles.danger} disabled={busy} onClick={async () => { if (managed && await ws.remove(managed.id)) { setPanel(null); if (ws.current?.id === managed.id) setSources(null); } }}>Delete</button></div>
      </div>
    </Modal>}
  </main>;
}

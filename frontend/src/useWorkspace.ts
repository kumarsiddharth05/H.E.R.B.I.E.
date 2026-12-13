import { useEffect, useRef, useState } from "react";
import { ApiError, api, describeError, isProvider, type Capabilities, type Conversation, type Message, type Provider, type TurnPhase } from "./api";

type Work = "opening" | "sending" | "saving" | "history" | "regenerating";
type FailedTurn = { question: string; previousId?: string; reconcile: boolean };
const failureKey = (id?: string) => `herbie-pending:${id ?? "new"}`;
function loadFailure(id?: string): FailedTurn | null {
  try { return JSON.parse(sessionStorage.getItem(failureKey(id)) ?? "null"); }
  catch { return null; }
}
export const conversationTitle = (conversation: Conversation | null) => conversation?.title ?? "New conversation";

export function useWorkspace() {
  const [list, setList] = useState<Conversation[]>([]);
  const [listOffset, setListOffset] = useState<number | null>(null);
  const [current, setCurrent] = useState<Conversation | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [messageOffset, setMessageOffset] = useState<number | null>(null);
  const [work, setWork] = useState<Work | null>(null);
  const [notice, setNotice] = useState("");
  const [draft, setDraft] = useState("");
  const [failed, setFailed] = useState<FailedTurn | null>(() => loadFailure());
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const [selection, setSelection] = useState(() => {
    const saved = localStorage.getItem("herbie-v2-provider") ?? "groq";
    return isProvider(saved.split("|")[0]) ? saved : "groq";
  });
  const [selectedProvider, model] = selection.split("|");
  const provider: Provider = isProvider(selectedProvider) ? selectedProvider : "groq";
  useEffect(() => {
    localStorage.setItem("herbie-v2-provider", selection);
  }, [selection]);
  const [pending, setPending] = useState("");
  const [interrupted, setInterrupted] = useState("");
  const latestPreview = useRef("");
  const [progress, setProgress] = useState<{ id: string; phase: TurnPhase; preview?: string } | null>(null);
  const progressId = progress?.id;
  useEffect(() => {
    if (!progressId) return;
    let active = true;
    let timer: number;
    async function poll(id: string) {
      try {
        const { phase, preview } = await api.progress(id);
        if (active) {
          latestPreview.current = preview ?? "";
          setProgress(old => old?.id === id ? { id, phase, preview } : old);
        }
      } catch { /* The turn may not be registered yet or may have finished. */ }
      if (active) timer = window.setTimeout(() => void poll(id), 900);
    }
    timer = window.setTimeout(() => void poll(progressId), 250);
    return () => { active = false; window.clearTimeout(timer); };
  }, [progressId]);

  async function cancelTurn() {
    if (!progressId) return;
    try {
      await api.cancelTurn(progressId);
      setProgress(old => old?.id === progressId ? { id: progressId, phase: "cancelling" } : old);
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 404) setNotice(describeError(error));
    }
  }

  async function chatTurn(id: string, question: string, regenerate?: string) {
    const v2 = capabilities?.engine === "v2";
    const key = v2 ? crypto.randomUUID() : undefined;
    latestPreview.current = "";
    setInterrupted("");
    if (key) setProgress({ id: key, phase: "starting" });
    try {
      return await api.chat(id, question, null, v2 ? provider : undefined, v2 ? model : undefined, regenerate, key);
    } catch (error) {
      if (key) setInterrupted(latestPreview.current);
      throw error;
    } finally {
      if (key) setProgress(null);
    }
  }

  const providerInfo = capabilities?.providers.find(option => option.id === provider);
  const activeModel = providerInfo?.models?.find(option => option.id === (model || providerInfo?.model));
  const providerOption = activeModel ?? providerInfo;
  const canSend = capabilities?.engine !== "v2" || Boolean(
    providerOption?.available && (!model || activeModel) && (activeModel?.standalone_verified ??
      !["sambanova", "inferbase", "ovhcloud"].includes(provider))
  );
  const operation = useRef(false);
  const transcriptRef = useRef<HTMLDivElement>(null);

  function selectConversation(conversation: Conversation | null) {
    setInterrupted("");
    setCurrent(conversation);
    setFailed(loadFailure(conversation?.id));
    const url = new URL(window.location.href);
    if (conversation) url.searchParams.set("conversation", conversation.id);
    else url.searchParams.delete("conversation");
    history.replaceState(null, "", url);
  }

  async function refreshList(offset = 0) {
    const page = await api.list(offset);
    setList(old => offset ? [...old, ...page.conversations.filter(row => !old.some(saved => saved.id === row.id))] : page.conversations);
    setListOffset(page.pagination.next_offset);
  }

  async function read(id: string) {
    const detail = await api.read(id);
    selectConversation(detail.conversation);
    setMessages(detail.messages);
    setMessageOffset(detail.pagination.next_offset);
  }

  async function run(kind: Work, task: () => Promise<void>) {
    if (operation.current) return;
    operation.current = true;
    setNotice("");
    setWork(kind);
    try {
      await task();
    } catch (error) {
      setNotice(describeError(error));
    } finally {
      setWork(null);
      operation.current = false;
    }
  }

  useEffect(() => {
    void api.capabilities().then(setCapabilities).catch(() => {});
    void run("opening", async () => {
      await refreshList();
      const selected = new URLSearchParams(location.search).get("conversation");
      if (selected) {
        try {
          await read(selected);
        } catch (error) {
          if (error instanceof ApiError && error.status === 404) selectConversation(null);
          else throw error;
        }
      }
    });
  }, []);

  useEffect(() => {
    const seconds = providerOption?.cooldown_seconds;
    if (!seconds) return;
    const timer = window.setTimeout(() => void api.capabilities().then(setCapabilities).catch(() => {}), Math.min(seconds + 1, 60) * 1000);
    return () => window.clearTimeout(timer);
  }, [providerOption]);

  function clearDraft() {
    setDraft("");
  }

  function start() {
    if (operation.current) return;
    selectConversation(null);
    setMessages([]);
    setMessageOffset(null);
    setNotice("");
    clearDraft();
  }

  async function open(id: string) {
    await run("opening", async () => {
      await read(id);
      clearDraft();
    });
  }

  function saveFailure(id: string | undefined, turn: FailedTurn | null) {
    try {
      if (turn) sessionStorage.setItem(failureKey(id), JSON.stringify(turn));
      else sessionStorage.removeItem(failureKey(id));
    } catch { /* The conversation still retains the request for this view. */ }
    setFailed(turn);
  }

  async function send(followup?: string, retry = false) {
    const question = (retry ? failed?.question : followup ?? draft)?.trim();
    if (!question || operation.current || (failed && !retry) || !canSend) return;
    if (new TextEncoder().encode(question).length > 8191) {
      setNotice("The question exceeds the message size limit.");
      return;
    }
    await run("sending", async () => {
      let id = current?.id;
      let previousId = retry ? failed?.previousId : messages.at(-1)?.id;
      if (retry && id && failed?.reconcile) {
        const saved = await api.read(id);
        const last = saved.messages.at(-1);
        const user = saved.messages.at(-2);
        if (last?.id !== previousId && last?.role === "assistant" && user?.text === question) {
          await read(id);
          saveFailure(id, null);
          return;
        }
        setMessages(saved.messages);
        setMessageOffset(saved.pagination.next_offset);
        previousId = last?.id;
      }
      if (!retry || draft.trim() === question) setDraft("");
      setFailed(null);
      setPending(question);
      let result;
      try {
        if (!id) {
          const created = await api.create();
          saveFailure(undefined, null);
          id = created.id;
          selectConversation(created);
          setList(old => [created, ...old]);
        }
        result = await chatTurn(id, question);
      } catch (error) {
        if (capabilities?.engine === "v2") void api.capabilities().then(setCapabilities).catch(() => {});
        saveFailure(id, { question, previousId, reconcile: !(error instanceof ApiError) || [409, 504].includes(error.status) });
        setPending("");
        throw error;
      }
      saveFailure(id, null);
      try {
        await read(id);
        await refreshList();
      } catch (error) {
        if (result?.user_message_id && result.assistant_message_id) {
          const created_at = new Date().toISOString();
          const { user_message_id, assistant_message_id, answer, ...response } = result;
          setMessages(old => old.some(row => row.id === assistant_message_id) ? old : [
            ...old,
            { id: user_message_id, role: "user", text: question, status: null, created_at, position: (old.at(-1)?.position ?? 0) + 1 },
            { id: assistant_message_id, role: "assistant", text: answer, status: response.status, response, created_at, position: (old.at(-1)?.position ?? 0) + 2 },
          ]);
        }
        throw error;
      } finally {
        setPending("");
      }
    });
  }

  async function regenerate(messageId: string) {
    const user = messages.at(-2);
    if (!current || user?.role !== "user" || messages.at(-1)?.id !== messageId
      || capabilities?.engine !== "v2" || !canSend) return;
    const id = current.id;
    await run("regenerating", async () => {
      try {
        await chatTurn(id, user.text, messageId);
      } finally {
        await read(id).catch(() => {});
        void api.capabilities().then(setCapabilities).catch(() => {});
      }
    });
  }

  async function rename(id: string, title: string) {
    let saved = false;
    await run("saving", async () => {
      const updated = await api.rename(id, title);
      setCurrent(row => row?.id === id ? updated : row);
      setList(old => old.map(row => row.id === updated.id ? updated : row));
      saved = true;
    });
    return saved;
  }

  async function remove(id: string) {
    let removed = false;
    await run("saving", async () => {
      await api.remove(id);
      try { sessionStorage.removeItem(failureKey(id)); } catch { /* Storage may be disabled. */ }
      if (current?.id === id) {
        selectConversation(null);
        setMessages([]);
        setMessageOffset(null);
        clearDraft();
      }
      setList(old => old.filter(row => row.id !== id));
      removed = true;
      await refreshList();
    });
    return removed;
  }

  async function older() {
    if (!current || messageOffset === null) return;
    await run("history", async () => {
      const region = transcriptRef.current;
      const previousHeight = region?.scrollHeight ?? 0;
      const previousTop = region?.scrollTop ?? 0;
      const page = await api.read(current.id, messageOffset);
      setMessages(existing => [...page.messages.filter(row => !existing.some(known => known.id === row.id)), ...existing]);
      setMessageOffset(page.pagination.next_offset);
      requestAnimationFrame(() => {
        if (region) region.scrollTop = previousTop + region.scrollHeight - previousHeight;
      });
    });
  }

  return {
    regenerate, list, listOffset, current, messages, messageOffset, work, notice, draft, pending, failed, transcriptRef,
    setDraft, capabilities, providerOption, selection, setSelection, progress, interrupted, cancelTurn, canSend, start, open, send, rename, remove, older,
    dismissFailure: () => { saveFailure(current?.id, null); setNotice(""); },
    retry: () => send(undefined, true),
    moreHistory: () => listOffset !== null && run("history", () => refreshList(listOffset)),
    refreshHistory: () => run("history", () => refreshList()),
  };
}

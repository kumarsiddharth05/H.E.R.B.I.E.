import { useEffect, useRef, useState } from "react";
import { ApiError, api, describeError, isProvider, type Capabilities, type Conversation, type Message, type Provider } from "./api";

type Work = "opening" | "sending" | "saving" | "history" | "regenerating";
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
  const [scope, setScope] = useState("");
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
  const providerInfo = capabilities?.providers.find(option => option.id === provider);
  const providerOption = providerInfo?.models?.find(option => option.id === (model || providerInfo?.model)) ?? providerInfo;
  const operation = useRef(false);
  const transcriptRef = useRef<HTMLDivElement>(null);

  function selectConversation(conversation: Conversation | null) {
    setCurrent(conversation);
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
    setScope("");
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

  async function send(customUniverse: string, followup?: string) {
    const question = (followup ?? draft).trim();
    if (!question || operation.current || providerOption?.available === false) return;
    const continuity = scope === "universe" ? customUniverse.trim() : scope;
    if (scope === "universe" && !/^Earth[\s\-–—‑]*[0-9]{1,7}[A-Za-z]?$/i.test(continuity)) {
      setNotice("Enter a universe such as Earth-616.");
      return;
    }
    if (new TextEncoder().encode(question).length > 8191) {
      setNotice("The question exceeds the message size limit.");
      return;
    }
    await run("sending", async () => {
      let id = current?.id;
      setPending(question);
      try {
        if (!id) {
          const created = await api.create();
          id = created.id;
          selectConversation(created);
          setList(old => [created, ...old]);
        }
        await api.chat(id, question, continuity || null, capabilities?.engine === "v2" ? provider : undefined,
          capabilities?.engine === "v2" ? model : undefined);
        setDraft("");
        // The server returns the same metadata on read, including after a reload.
        await read(id);
        await refreshList();
      } catch (error) {
        if (error instanceof ApiError && [429, 502, 503, 504].includes(error.status) && capabilities?.engine === "v2") {
          void api.capabilities().then(setCapabilities).catch(() => {});
        }
        if (id && (!(error instanceof ApiError) || [409, 504].includes(error.status))) {
          await read(id).catch(() => {});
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
      || capabilities?.engine !== "v2" || providerOption?.available === false) return;
    const id = current.id;
    await run("regenerating", async () => {
      try {
        await api.chat(id, user.text, null, provider, model, messageId);
      } finally {
        await read(id).catch(() => {});
        void api.capabilities().then(setCapabilities).catch(() => {});
      }
    });
  }

  async function rename(title: string) {
    if (!current) return false;
    let saved = false;
    await run("saving", async () => {
      const updated = await api.rename(current.id, title);
      setCurrent(updated);
      setList(old => old.map(row => row.id === updated.id ? updated : row));
      saved = true;
    });
    return saved;
  }

  async function remove() {
    if (!current) return false;
    let removed = false;
    await run("saving", async () => {
      await api.remove(current.id);
      selectConversation(null);
      setMessages([]);
      setMessageOffset(null);
      setList(old => old.filter(row => row.id !== current.id));
      clearDraft();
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
    regenerate, list, listOffset, current, messages, messageOffset, work, notice, draft, scope, pending, transcriptRef,
    setDraft, setScope, capabilities, providerOption, selection, setSelection, start, open, send, rename, remove, older,
    moreHistory: () => listOffset !== null && run("history", () => refreshList(listOffset)),
    refreshHistory: () => run("history", () => refreshList()),
  };
}

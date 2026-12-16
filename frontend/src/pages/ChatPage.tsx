import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  Activity,
  ArrowUp,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Eraser,
  FileText,
  FileUp,
  Folder,
  History,
  Loader2,
  Paperclip,
  Plus,
  RefreshCw,
  Search,
  Square,
  Trash2,
  X,
} from "lucide-react";
import { api, streamChatMessage } from "../services/api";
import { isTauriDesktop, pickLocalDocuments } from "../services/desktop";
import { useI18n } from "../i18n";
import {
  Button,
  DropdownSelect,
  StatusDot,
  type ToastItem,
} from "../components/ui";
import type {
  ChatMessageRecord,
  Conversation,
  DocumentRecord,
  KnowledgeScope,
  LinkedFolderRecord,
  ModelsStatus,
  SourceCitation,
} from "../types/api";

interface ChatPageProps {
  modelsStatus: ModelsStatus | null;
  documentsCount: number;
  onGoToModels: () => void;
  onGoToDocuments: () => void;
  onRefreshGlobal: () => void;
  onNotify: (kind: ToastItem["kind"], text: string) => void;
}

export function ChatPage({
  modelsStatus,
  documentsCount,
  onGoToModels,
  onGoToDocuments,
  onRefreshGlobal,
  onNotify,
}: ChatPageProps) {
  const { t } = useI18n();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [showHistory, setShowHistory] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth >= 1024 : true
  );
  const [messages, setMessages] = useState<ChatMessageRecord[]>([]);
  const [input, setInput] = useState("");

  // Per-conversation Knowledge Source selection (General / All / Selected docs & folders)
  const [scope, setScope] = useState<KnowledgeScope>({
    mode: "all",
    document_ids: [],
    folder_ids: [],
  });
  const [scopeMenuOpen, setScopeMenuOpen] = useState(false);
  const scopeMenuRef = useRef<HTMLDivElement | null>(null);
  const [standaloneDocs, setStandaloneDocs] = useState<DocumentRecord[]>([]);
  const [linkedFolders, setLinkedFolders] = useState<LinkedFolderRecord[]>([]);

  const [streaming, setStreaming] = useState(false);
  const [streamText, setStreamText] = useState("");
  const [streamCitations, setStreamCitations] = useState<SourceCitation[]>([]);
  const [streamRetrievalMs, setStreamRetrievalMs] = useState(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [openCitations, setOpenCitations] = useState<Record<string, boolean>>({});
  const [openMetrics, setOpenMetrics] = useState<Record<string, boolean>>({});
  const [uploading, setUploading] = useState(false);
  const [switchingModel, setSwitchingModel] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);

  const loadConversations = async (selectFirst = false) => {
    const list = await api.listConversations();
    setConversations(list);
    if (selectFirst && list.length > 0 && !activeConvId) {
      setActiveConvId(list[0].conversation_id);
    }
  };

  const loadKnowledgeSources = async () => {
    try {
      const [docsList, foldersList] = await Promise.all([
        api.listDocuments(true),
        api.listFolders(),
      ]);
      setStandaloneDocs(docsList);
      setLinkedFolders(foldersList);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    void loadConversations(true);
    void loadKnowledgeSources();
  }, [documentsCount]);

  useEffect(() => {
    if (!scopeMenuOpen) return;
    const onOutside = (e: MouseEvent) => {
      if (scopeMenuRef.current && !scopeMenuRef.current.contains(e.target as Node)) {
        setScopeMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onOutside);
    return () => document.removeEventListener("mousedown", onOutside);
  }, [scopeMenuOpen]);

  useEffect(() => {
    if (!activeConvId) {
      setMessages([]);
      return;
    }
    api
      .getMessages(activeConvId)
      .then(setMessages)
      .catch((e) => setErrorMsg(e.message));
  }, [activeConvId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamText]);

  const handleNewChat = async () => {
    const conv = await api.createConversation(t.chat.newChatTitle);
    await loadConversations(false);
    setActiveConvId(conv.conversation_id);
    setMessages([]);
    setErrorMsg(null);
    composerRef.current?.focus();
  };

  const handleDeleteConv = async (convId: string) => {
    await api.deleteConversation(convId);
    const updated = await api.listConversations();
    setConversations(updated);
    if (activeConvId === convId) {
      setActiveConvId(updated[0]?.conversation_id ?? null);
    }
  };

  const handleClearConv = async () => {
    if (!activeConvId) return;
    await api.clearConversation(activeConvId);
    setMessages([]);
    await loadConversations(false);
    onNotify("ok", t.chat.conversationCleared);
  };

  const handleQuickModelSwitch = async (modelId: string) => {
    if (!modelId) return;
    setSwitchingModel(true);
    setErrorMsg(null);
    try {
      const res = await api.loadModel(modelId);
      onRefreshGlobal();
      onNotify("ok", t.chat.loadedModelToast(modelId, res.load_time_ms.toFixed(0)));
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Failed to load model.");
    } finally {
      setSwitchingModel(false);
    }
  };

  const handleAttachClick = async () => {
    if (isTauriDesktop()) {
      const paths = await pickLocalDocuments();
      if (!paths || paths.length === 0) return;
      setUploading(true);
      setErrorMsg(null);
      try {
        for (const p of paths) {
          const res = await api.importDocumentPath(p);
          onNotify(
            res.duplicate ? "warn" : "ok",
            res.duplicate
              ? t.chat.alreadyIndexedToast(res.document.filename)
              : t.chat.indexedToast(res.document.filename, res.document.chunk_count)
          );
        }
        onRefreshGlobal();
        void loadKnowledgeSources();
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Failed to import document.");
      } finally {
        setUploading(false);
      }
      return;
    }
    fileInputRef.current?.click();
  };

  const handleFileInputChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setErrorMsg(null);
    try {
      const res = await api.uploadDocument(file);
      onRefreshGlobal();
      void loadKnowledgeSources();
      onNotify(
        res.duplicate ? "warn" : "ok",
        res.duplicate
          ? t.chat.alreadyIndexedToast(res.document.filename)
          : t.chat.indexedToast(res.document.filename, res.document.chunk_count)
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  };

  const selectedCount = scope.document_ids.length + scope.folder_ids.length;
  const ragEffectivelyActive =
    scope.mode === "all"
      ? documentsCount > 0
      : scope.mode === "selected"
      ? selectedCount > 0
      : false;

  const scopeSummaryLabel =
    scope.mode === "none"
      ? t.chat.generalChat
      : documentsCount === 0
      ? t.chat.ragUnavailable
      : scope.mode === "all"
      ? t.chat.allSources(documentsCount)
      : selectedCount === 0
      ? t.chat.selectSources
      : t.chat.selectedSources(selectedCount);

  const scopeTone: "ok" | "warn" | "neutral" =
    scope.mode === "none"
      ? "neutral"
      : ragEffectivelyActive
      ? "ok"
      : "warn";

  const executeSend = async (promptText: string, regenerate = false) => {
    const trimmed = promptText.trim();
    if (!trimmed || streaming) return;
    setErrorMsg(null);

    let convId = activeConvId;
    if (!convId) {
      const created = await api.createConversation(trimmed.slice(0, 48));
      convId = created.conversation_id;
      setActiveConvId(convId);
      await loadConversations(false);
    }

    if (!regenerate) {
      setInput("");
      const optimisticUser: ChatMessageRecord = {
        message_id: `tmp_user_${Date.now()}`,
        conversation_id: convId,
        role: "user",
        content: trimmed,
        model_id: null,
        quantization: null,
        rag_enabled: ragEffectivelyActive,
        citations: [],
        timings: null,
        resources: null,
        retrieval_ms: null,
        end_to_end_ms: null,
        created_at_utc: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, optimisticUser]);
    } else {
      setMessages((prev) =>
        prev.length > 0 && prev[prev.length - 1].role === "assistant"
          ? prev.slice(0, -1)
          : prev
      );
    }

    setStreaming(true);
    setStreamText("");
    setStreamCitations([]);
    setStreamRetrievalMs(0);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamChatMessage(
        {
          conversation_id: convId,
          message: trimmed,
          rag_enabled: ragEffectivelyActive,
          knowledge_scope: ragEffectivelyActive ? scope : { mode: "none", document_ids: [], folder_ids: [] },
          regenerate,
        },
        {
          onMeta: (meta) => {
            setStreamCitations(meta.citations);
            setStreamRetrievalMs(meta.retrieval_ms);
          },
          onToken: (tok) => setStreamText((prev) => prev + tok),
          onDone: (savedMsg) => {
            setMessages((prev) => [...prev, savedMsg]);
            setStreamText("");
            setStreamCitations([]);
            void loadConversations(false);
          },
          onError: (detail) => setErrorMsg(detail),
        },
        controller.signal
      );
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setErrorMsg(err instanceof Error ? err.message : "Streaming error.");
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  };

  const handleStop = () => {
    abortRef.current?.abort();
    setStreaming(false);
  };

  const handleRegenerate = () => {
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    if (!lastUser) return;
    void executeSend(lastUser.content, true);
  };

  const handleCopy = (id: string, text: string) => {
    void navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 1500);
  };

  const toggleScopedFolder = (folderId: string) => {
    setScope((prev) => {
      const exists = prev.folder_ids.includes(folderId);
      return {
        ...prev,
        mode: "selected",
        folder_ids: exists
          ? prev.folder_ids.filter((id) => id !== folderId)
          : [...prev.folder_ids, folderId],
      };
    });
  };

  const toggleScopedDoc = (docId: string) => {
    setScope((prev) => {
      const exists = prev.document_ids.includes(docId);
      return {
        ...prev,
        mode: "selected",
        document_ids: exists
          ? prev.document_ids.filter((id) => id !== docId)
          : [...prev.document_ids, docId],
      };
    });
  };

  const activeModel = modelsStatus?.active_model;
  const modelOptions = (modelsStatus?.models ?? []).map((m) => ({
    value: m.model_id,
    label: `${m.display_name}`,
    sublabel: `${m.quantization} · ${(m.file_size_bytes / 1024 ** 3).toFixed(2)} GB`,
  }));

  return (
    <div className="relative flex h-full min-h-0 min-w-0">
      {/* Adaptive Conversation Drawer (Inline on wide screens, frosted overlay on narrow/zoomed screens) */}
      {showHistory && (
        <aside
          aria-label="Conversations"
          className="glass-surface absolute lg:static inset-y-0 left-0 z-30 w-[216px] shrink-0 flex flex-col border-r"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <div
            className="h-12 px-3 flex items-center justify-between border-b shrink-0"
            style={{ borderColor: "var(--border-subtle)" }}
          >
            <span className="text-[12.5px] font-medium" style={{ color: "var(--fg-secondary)" }}>
              {t.chat.conversations}
            </span>
            <div className="flex items-center gap-0.5">
              <button
                type="button"
                onClick={() => void handleNewChat()}
                title={t.chat.newConversation}
                aria-label={t.chat.newConversation}
                className="p-1.5 rounded-[6px] transition-colors cursor-pointer"
                style={{ color: "var(--fg-secondary)" }}
              >
                <Plus className="w-4 h-4" strokeWidth={1.75} />
              </button>
              <button
                type="button"
                onClick={() => setShowHistory(false)}
                title={t.chat.closePanel}
                aria-label={t.chat.closePanel}
                className="lg:hidden p-1.5 rounded-[6px] cursor-pointer"
                style={{ color: "var(--fg-muted)" }}
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <div className="flex-1 overflow-y-auto p-2 space-y-0.5">
            {conversations.length === 0 ? (
              <p className="text-[12px] px-2.5 py-6" style={{ color: "var(--fg-muted)" }}>
                {t.chat.noConversations}
              </p>
            ) : (
              conversations.map((conv) => {
                const selected = conv.conversation_id === activeConvId;
                return (
                  <div
                    key={conv.conversation_id}
                    onClick={() => setActiveConvId(conv.conversation_id)}
                    className="group flex items-center justify-between rounded-[7px] px-2.5 py-1.5 text-[12.5px] cursor-pointer transition-colors"
                    style={{
                      backgroundColor: selected ? "var(--surface-selected)" : "transparent",
                      color: selected ? "var(--fg-primary)" : "var(--fg-secondary)",
                    }}
                  >
                    <span className="truncate pr-2">{conv.title}</span>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleDeleteConv(conv.conversation_id);
                      }}
                      title={t.chat.deleteConversation}
                      aria-label={t.chat.deleteConversation}
                      className="opacity-0 group-hover:opacity-100 p-1 rounded cursor-pointer"
                      style={{ color: "var(--fg-muted)" }}
                    >
                      <Trash2 className="w-3.5 h-3.5" strokeWidth={1.75} />
                    </button>
                  </div>
                );
              })
            )}
          </div>
        </aside>
      )}

      {/* Main Conversation Workspace */}
      <div className="flex-1 flex flex-col min-w-0 min-h-0">
        {/* Compact Frosted Toolbar */}
        <header
          className="glass-surface min-h-12 px-4 py-1.5 flex flex-wrap items-center justify-between gap-2 border-b shrink-0"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => setShowHistory((v) => !v)}
              title={showHistory ? t.chat.hideConversations : t.chat.showConversations}
              aria-label="Toggle conversations panel"
              className="inline-flex p-1.5 rounded-[6px] cursor-pointer"
              style={{
                color: showHistory ? "var(--fg-primary)" : "var(--fg-muted)",
                backgroundColor: showHistory ? "var(--surface-hover)" : "transparent",
              }}
            >
              <History className="w-4 h-4" strokeWidth={1.75} />
            </button>

            {/* Accessible Custom Model Selector (Zero Windows WebView2 contrast bug) */}
            <DropdownSelect
              ariaLabel={t.chat.activeModelAria}
              disabled={switchingModel || streaming}
              value={activeModel?.model_id ?? ""}
              placeholder={switchingModel ? t.chat.loadingModel : t.chat.noModelLoaded}
              options={modelOptions}
              className="min-w-[180px] max-w-[240px]"
              onChange={(val) => void handleQuickModelSwitch(val)}
            />

            {/* Per-Conversation Knowledge Source Selector */}
            <div ref={scopeMenuRef} className="relative">
              <button
                type="button"
                onClick={() => {
                  void loadKnowledgeSources();
                  setScopeMenuOpen((v) => !v);
                }}
                className="inline-flex items-center gap-1.5 rounded-[6px] px-2.5 py-1 text-[12px] border transition-colors cursor-pointer max-w-[260px]"
                style={{
                  backgroundColor: ragEffectivelyActive ? "var(--surface-selected)" : "transparent",
                  borderColor: scopeMenuOpen ? "var(--border-strong)" : "var(--border-subtle)",
                  color:
                    scopeTone === "warn"
                      ? "var(--status-warn)"
                      : ragEffectivelyActive
                      ? "var(--fg-primary)"
                      : "var(--fg-muted)",
                }}
                title={t.chat.selectKnowledgeTooltip}
              >
                <StatusDot tone={scopeTone} />
                <span className="truncate">{scopeSummaryLabel}</span>
                <ChevronDown className="w-3 h-3 shrink-0" />
              </button>

              {scopeMenuOpen && (
                <div className="glass-popover absolute left-0 mt-1.5 w-72 max-h-80 overflow-y-auto rounded-[9px] p-1.5 z-50 text-[12.5px] space-y-1">
                  {[
                    {
                      mode: "none" as const,
                      title: t.chat.noKnowledgeTitle,
                      desc: t.chat.noKnowledgeDesc,
                    },
                    {
                      mode: "all" as const,
                      title: t.chat.allAuthorizedTitle,
                      desc: t.chat.allAuthorizedDesc(documentsCount),
                    },
                  ].map((opt) => {
                    const active = scope.mode === opt.mode;
                    return (
                      <button
                        key={opt.mode}
                        type="button"
                        onClick={() => {
                          setScope((p) => ({ ...p, mode: opt.mode }));
                          setScopeMenuOpen(false);
                        }}
                        className="w-full text-left rounded-[6px] px-2.5 py-1.5 flex items-center justify-between gap-2 cursor-pointer"
                        style={{
                          backgroundColor: active ? "var(--surface-selected)" : "transparent",
                        }}
                      >
                        <div>
                          <div className="font-medium">{opt.title}</div>
                          <div className="text-[11px]" style={{ color: "var(--fg-muted)" }}>
                            {opt.desc}
                          </div>
                        </div>
                        {active && <Check className="w-3.5 h-3.5 shrink-0" />}
                      </button>
                    );
                  })}

                  {(linkedFolders.length > 0 || standaloneDocs.length > 0) && (
                    <div className="border-t pt-1.5 mt-1 space-y-1" style={{ borderColor: "var(--border-subtle)" }}>
                      <div className="px-2 py-0.5 text-[11px] font-medium" style={{ color: "var(--fg-muted)" }}>
                        {t.chat.specificSourcesHeading}
                      </div>

                      {linkedFolders.map((f) => {
                        const checked =
                          scope.mode === "selected" && scope.folder_ids.includes(f.folder_id);
                        return (
                          <label
                            key={f.folder_id}
                            className="flex items-center justify-between gap-2 rounded-[6px] px-2 py-1.5 cursor-pointer"
                            style={{
                              backgroundColor: checked ? "var(--surface-selected)" : "transparent",
                            }}
                          >
                            <span className="flex items-center gap-2 min-w-0">
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={() => toggleScopedFolder(f.folder_id)}
                              />
                              <Folder className="w-3.5 h-3.5 shrink-0" style={{ color: "var(--fg-muted)" }} />
                              <span className="truncate">{f.name}</span>
                            </span>
                            <span className="text-[11px] font-mono shrink-0" style={{ color: "var(--fg-muted)" }}>
                              {f.indexed_files_count}
                            </span>
                          </label>
                        );
                      })}

                      {standaloneDocs.map((d) => {
                        const checked =
                          scope.mode === "selected" && scope.document_ids.includes(d.document_id);
                        return (
                          <label
                            key={d.document_id}
                            className="flex items-center gap-2 rounded-[6px] px-2 py-1.5 cursor-pointer"
                            style={{
                              backgroundColor: checked ? "var(--surface-selected)" : "transparent",
                            }}
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleScopedDoc(d.document_id)}
                            />
                            <FileText className="w-3.5 h-3.5 shrink-0" style={{ color: "var(--fg-muted)" }} />
                            <span className="truncate">{d.title}</span>
                          </label>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            {!activeModel && (
              <Button variant="ghost" size="sm" onClick={onGoToModels}>
                {t.chat.loadModelBtn}
              </Button>
            )}
            {activeConvId && messages.length > 0 && (
              <button
                type="button"
                onClick={() => void handleClearConv()}
                title={t.chat.clearMessages}
                aria-label={t.chat.clearMessages}
                className="p-1.5 rounded-[6px] cursor-pointer"
                style={{ color: "var(--fg-muted)" }}
              >
                <Eraser className="w-3.5 h-3.5" strokeWidth={1.75} />
              </button>
            )}
          </div>
        </header>

        {errorMsg && (
          <div className="mx-auto mt-3 w-full max-w-[780px] px-4">
            <div
              className="rounded-[8px] px-3.5 py-2 text-[12.5px] flex items-center justify-between gap-3"
              style={{
                backgroundColor: "var(--status-err-bg)",
                color: "var(--status-err)",
              }}
            >
              <span>{errorMsg}</span>
              <button
                type="button"
                onClick={() => setErrorMsg(null)}
                className="text-[11.5px] underline cursor-pointer shrink-0"
              >
                {t.common.dismiss}
              </button>
            </div>
          </div>
        )}

        {/* Messages Reading Column */}
        <div className="flex-1 min-h-0 overflow-y-auto px-5 sm:px-6 py-6">
          {messages.length === 0 && !streaming ? (
            <div className="max-w-[520px] mx-auto mt-20 space-y-6">
              <div className="space-y-1.5">
                <h1 className="text-[23px] font-semibold tracking-[-0.02em]">
                  {t.chat.howCanIHelp}
                </h1>
                <p className="text-[13px]" style={{ color: "var(--fg-muted)" }}>
                  {activeModel
                    ? t.chat.modelReadyLocally(activeModel.display_name, activeModel.quantization)
                    : t.chat.selectModelToBegin}
                </p>
              </div>

              <div
                className="hairline-divide border-y"
                style={{ borderColor: "var(--border-subtle)" }}
              >
                <button
                  type="button"
                  onClick={() => composerRef.current?.focus()}
                  className="w-full flex items-center justify-between py-3 text-[13px] text-left transition-colors cursor-pointer"
                  style={{ color: "var(--fg-secondary)" }}
                >
                  <span className="flex items-center gap-2.5">
                    <ArrowUp className="w-4 h-4" strokeWidth={1.75} />
                    {t.chat.actionStartConv}
                  </span>
                  <span className="text-[11.5px] font-mono" style={{ color: "var(--fg-muted)" }}>
                    Enter
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleAttachClick()}
                  className="w-full flex items-center justify-between py-3 text-[13px] text-left transition-colors cursor-pointer"
                  style={{ color: "var(--fg-secondary)" }}
                >
                  <span className="flex items-center gap-2.5">
                    <FileUp className="w-4 h-4" strokeWidth={1.75} />
                    {t.chat.actionAnalyzeDoc}
                  </span>
                  <span className="text-[11.5px]" style={{ color: "var(--fg-muted)" }}>
                    PDF, DOCX, TXT
                  </span>
                </button>
                <button
                  type="button"
                  onClick={onGoToDocuments}
                  className="w-full flex items-center justify-between py-3 text-[13px] text-left transition-colors cursor-pointer"
                  style={{ color: "var(--fg-secondary)" }}
                >
                  <span className="flex items-center gap-2.5">
                    <Search className="w-4 h-4" strokeWidth={1.75} />
                    {t.chat.actionManageKb}
                  </span>
                  <span className="text-[11.5px] font-mono" style={{ color: "var(--fg-muted)" }}>
                    {t.chat.indexedCount(documentsCount)}
                  </span>
                </button>
              </div>
            </div>
          ) : (
            <div className="max-w-[780px] mx-auto space-y-7 pb-4">
              {messages.map((msg, idx) => {
                const isUser = msg.role === "user";
                const isLastAssistant = !isUser && idx === messages.length - 1;
                const citesOpen = openCitations[msg.message_id] ?? false;
                const metricsOpen = openMetrics[msg.message_id] ?? false;

                if (isUser) {
                  return (
                    <div key={msg.message_id} className="flex justify-end">
                      <div
                        className="max-w-[82%] rounded-[10px] px-4 py-2.5 text-[14px] leading-relaxed whitespace-pre-wrap break-words"
                        style={{
                          backgroundColor: "var(--bg-elevated)",
                          color: "var(--fg-primary)",
                        }}
                      >
                        {msg.content}
                      </div>
                    </div>
                  );
                }

                return (
                  <div key={msg.message_id} className="space-y-2.5">
                    <div className="desk-markdown">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
                    </div>

                    <div
                      className="flex flex-wrap items-center gap-3 text-[12px]"
                      style={{ color: "var(--fg-muted)" }}
                    >
                      <button
                        type="button"
                        onClick={() => handleCopy(msg.message_id, msg.content)}
                        className="inline-flex items-center gap-1 hover:opacity-80 cursor-pointer"
                      >
                        {copiedId === msg.message_id ? (
                          <Check className="w-3.5 h-3.5" style={{ color: "var(--status-ok)" }} />
                        ) : (
                          <Copy className="w-3.5 h-3.5" strokeWidth={1.75} />
                        )}
                        {copiedId === msg.message_id ? t.common.copied : t.common.copy}
                      </button>

                      {isLastAssistant && !streaming && (
                        <button
                          type="button"
                          onClick={handleRegenerate}
                          className="inline-flex items-center gap-1 hover:opacity-80 cursor-pointer"
                        >
                          <RefreshCw className="w-3.5 h-3.5" strokeWidth={1.75} />
                          {t.chat.regenerate}
                        </button>
                      )}

                      {msg.citations && msg.citations.length > 0 && (
                        <button
                          type="button"
                          onClick={() =>
                            setOpenCitations((p) => ({
                              ...p,
                              [msg.message_id]: !citesOpen,
                            }))
                          }
                          className="inline-flex items-center gap-1 hover:opacity-80 cursor-pointer"
                          style={{ color: citesOpen ? "var(--fg-primary)" : "var(--fg-muted)" }}
                        >
                          <BookOpen className="w-3.5 h-3.5" strokeWidth={1.75} />
                          {t.chat.sources(msg.citations.length)}
                          {citesOpen ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
                        </button>
                      )}

                      {msg.timings && (
                        <button
                          type="button"
                          onClick={() =>
                            setOpenMetrics((p) => ({
                              ...p,
                              [msg.message_id]: !metricsOpen,
                            }))
                          }
                          className="inline-flex items-center gap-1 hover:opacity-80 cursor-pointer"
                          style={{ color: metricsOpen ? "var(--fg-primary)" : "var(--fg-muted)" }}
                        >
                          <Activity className="w-3.5 h-3.5" strokeWidth={1.75} />
                          {t.chat.metrics}
                          {metricsOpen ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
                        </button>
                      )}
                    </div>

                    {citesOpen && msg.citations && msg.citations.length > 0 && (
                      <div
                        className="border-l-2 pl-3.5 space-y-2.5 text-[12px]"
                        style={{ borderColor: "var(--border-strong)" }}
                      >
                        {msg.citations.map((cit) => (
                          <div key={cit.chunk_id} className="space-y-0.5">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium" style={{ color: "var(--fg-primary)" }}>
                                [{cit.citation_index}] {cit.document_title}
                                {cit.page_number
                                  ? ` · p. ${cit.page_number}`
                                  : cit.section_title
                                  ? ` · ${cit.section_title}`
                                  : ""}
                              </span>
                              <span className="font-mono text-[11px] tabular-nums" style={{ color: "var(--fg-muted)" }}>
                                {cit.score.toFixed(3)}
                              </span>
                            </div>
                            <p className="leading-relaxed" style={{ color: "var(--fg-secondary)" }}>
                              {cit.excerpt}
                            </p>
                          </div>
                        ))}
                      </div>
                    )}

                    {metricsOpen && msg.timings && (
                      <div
                        className="rounded-[8px] border px-3 py-2 text-[11.5px] font-mono tabular-nums flex flex-wrap gap-x-4 gap-y-1"
                        style={{
                          backgroundColor: "var(--bg-surface)",
                          borderColor: "var(--border-subtle)",
                          color: "var(--fg-secondary)",
                        }}
                      >
                        <span>Quant: {msg.quantization ?? "—"}</span>
                        <span>RAG: {msg.rag_enabled ? "On" : "Off"}</span>
                        <span>Speed: {msg.timings.generation_tps?.toFixed(1) ?? "—"} tok/s</span>
                        <span>
                          TTFT: {msg.timings.ttft_ms ? `${(msg.timings.ttft_ms / 1000).toFixed(2)}s` : "—"}
                        </span>
                        <span>
                          Tokens: {msg.timings.prompt_tokens} in / {msg.timings.completion_tokens} out
                        </span>
                        {msg.rag_enabled && msg.retrieval_ms != null && (
                          <span>Retrieval: {msg.retrieval_ms.toFixed(1)} ms</span>
                        )}
                        {msg.resources?.inference_rss_peak_mb != null && (
                          <span>Model RAM: {msg.resources.inference_rss_peak_mb.toFixed(0)} MB</span>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}

              {streaming && (
                <div className="space-y-2">
                  {streamText ? (
                    <div className="desk-markdown">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{streamText}</ReactMarkdown>
                    </div>
                  ) : (
                    <div className="inline-flex items-center gap-2 text-[12.5px]" style={{ color: "var(--fg-muted)" }}>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      {ragEffectivelyActive
                        ? t.chat.retrievingAndInferring
                        : t.chat.generatingLocally}
                    </div>
                  )}
                  {streamCitations.length > 0 && (
                    <p className="text-[11.5px] font-mono" style={{ color: "var(--fg-muted)" }}>
                      {t.chat.retrievedPassages(streamCitations.length, streamRetrievalMs.toFixed(1))}
                    </p>
                  )}
                </div>
              )}
              <div ref={bottomRef} />
            </div>
          )}
        </div>

        {/* Floating Frosted Glass Composer */}
        <div className="px-5 sm:px-6 pb-5 pt-2 shrink-0">
          <div
            className="glass-surface max-w-[780px] mx-auto rounded-[10px] border p-2 flex items-end gap-2 focus-within:ring-1"
            style={{
              borderColor: "var(--border-subtle)",
              boxShadow: "var(--shadow-composer)",
            }}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.txt,.md,.csv,.json"
              className="hidden"
              onChange={(e) => void handleFileInputChange(e)}
            />
            <button
              type="button"
              onClick={() => void handleAttachClick()}
              disabled={uploading || streaming}
              title={t.chat.attachDocument}
              aria-label={t.chat.attachDocument}
              className="p-2 rounded-[7px] transition-colors cursor-pointer disabled:opacity-40"
              style={{ color: "var(--fg-secondary)" }}
            >
              {uploading ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Paperclip className="w-4 h-4" strokeWidth={1.75} />
              )}
            </button>

            <textarea
              ref={composerRef}
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void executeSend(input);
                }
              }}
              placeholder={
                ragEffectivelyActive
                  ? t.chat.placeholderRag
                  : t.chat.placeholderGeneral
              }
              className="flex-1 resize-none bg-transparent py-1.5 px-1 text-[13.5px] outline-none focus-visible:outline-none max-h-36"
              style={{ color: "var(--fg-primary)" }}
            />

            {streaming ? (
              <Button variant="danger" size="sm" onClick={handleStop} className="h-8 px-3">
                <Square className="w-3.5 h-3.5" />
                {t.chat.stop}
              </Button>
            ) : (
              <Button
                variant="primary"
                size="sm"
                onClick={() => void executeSend(input)}
                disabled={!input.trim() || !activeModel}
                className="h-8 px-3"
                aria-label={t.chat.sendMessage}
              >
                <ArrowUp className="w-4 h-4" strokeWidth={2} />
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  ExternalLink,
  FileText,
  Folder,
  FolderInput,
  FolderPlus,
  Info,
  Loader2,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  ShieldAlert,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../services/api";
import {
  isTauriDesktop,
  openFolderInExplorer,
  pickLocalDirectory,
  pickLocalDocuments,
} from "../services/desktop";
import {
  Button,
  Modal,
  SegmentedControl,
  StatusDot,
  Toggle,
  type ToastItem,
} from "../components/ui";
import type { DocumentRecord, LinkedFolderRecord, SearchHit } from "../types/api";

interface DocumentsPageProps {
  onDocumentsChanged: () => void;
  onNotify: (kind: ToastItem["kind"], text: string) => void;
}

const ALL_EXTS = [".pdf", ".docx", ".txt", ".md", ".csv", ".json"];
const DEFAULT_EXCLUDED_DIRS = ".git, node_modules, .venv, venv, __pycache__, dist, build, target, .cache";
const DEFAULT_EXCLUDED_PATTERNS = ".env, .env.*, *.pem, *.key, *secret*, *credential*, *.exe, *.dll, *.gguf, *.tmp, ~$*";

export function DocumentsPage({ onDocumentsChanged, onNotify }: DocumentsPageProps) {
  const [tab, setTab] = useState<"documents" | "folders">("documents");
  const [docs, setDocs] = useState<DocumentRecord[]>([]);
  const [folders, setFolders] = useState<LinkedFolderRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [addMenuOpen, setAddMenuOpen] = useState(false);
  const addMenuRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  // Semantic search
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [hits, setHits] = useState<SearchHit[] | null>(null);

  // Inspectors & confirmation modals
  const [detailDoc, setDetailDoc] = useState<DocumentRecord | null>(null);
  const [viewingFolder, setViewingFolder] = useState<LinkedFolderRecord | null>(null);
  const [viewingFolderDocs, setViewingFolderDocs] = useState<DocumentRecord[]>([]);
  const [editingFolder, setEditingFolder] = useState<LinkedFolderRecord | null>(null);
  const [editExcludedDirs, setEditExcludedDirs] = useState("");
  const [editExcludedPatterns, setEditExcludedPatterns] = useState("");
  const [revokingFolder, setRevokingFolder] = useState<LinkedFolderRecord | null>(null);

  // Link Folder authorization dialog state
  const [linkModalPath, setLinkModalPath] = useState<string | null>(null);
  const [linkSubfolders, setLinkSubfolders] = useState(true);
  const [linkAutoSync, setLinkAutoSync] = useState(false);
  const [linkExts, setLinkExts] = useState<string[]>([".pdf", ".docx", ".txt", ".md"]);
  const [linkMaxMb, setLinkMaxMb] = useState(50);
  const [linkExclDirs, setLinkExclDirs] = useState(DEFAULT_EXCLUDED_DIRS);
  const [linkExclPatterns, setLinkExclPatterns] = useState(DEFAULT_EXCLUDED_PATTERNS);

  // One-time Folder Import dialog state
  const [importFolderPath, setImportFolderPath] = useState<string | null>(null);
  const [importSubfolders, setImportSubfolders] = useState(true);
  const [importCopyFiles, setImportCopyFiles] = useState(false);

  const fetchAll = async () => {
    setLoading(true);
    try {
      const [standaloneDocs, linkedFolders] = await Promise.all([
        api.listDocuments(true),
        api.listFolders(),
      ]);
      setDocs(standaloneDocs);
      setFolders(linkedFolders);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load knowledge base.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void fetchAll();
  }, []);

  useEffect(() => {
    if (!addMenuOpen) return;
    const onOutside = (e: MouseEvent) => {
      if (addMenuRef.current && !addMenuRef.current.contains(e.target as Node)) {
        setAddMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onOutside);
    return () => document.removeEventListener("mousedown", onOutside);
  }, [addMenuOpen]);

  const handleImportFiles = async () => {
    setAddMenuOpen(false);
    if (!isTauriDesktop()) {
      inputRef.current?.click();
      return;
    }
    const paths = await pickLocalDocuments();
    if (!paths || paths.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      let added = 0;
      let skipped = 0;
      for (const p of paths) {
        const res = await api.importDocumentPath(p);
        if (res.duplicate) skipped += 1;
        else added += 1;
      }
      onNotify(
        "ok",
        skipped > 0
          ? `Indexed ${added} file(s); ${skipped} duplicate(s) skipped.`
          : `Indexed ${added} file(s) locally.`
      );
      await fetchAll();
      onDocumentsChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Import failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleBrowserUpload = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      let added = 0;
      let skipped = 0;
      for (const file of Array.from(files)) {
        const res = await api.uploadDocument(file);
        if (res.duplicate) skipped += 1;
        else added += 1;
      }
      onNotify(
        "ok",
        skipped > 0
          ? `Indexed ${added} file(s); ${skipped} duplicate(s) skipped.`
          : `Indexed ${added} file(s) locally.`
      );
      await fetchAll();
      onDocumentsChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleStartFolderFlow = async (mode: "link" | "import") => {
    setAddMenuOpen(false);
    const title =
      mode === "link"
        ? "Select Local Folder to Authorize (Read-Only)"
        : "Select Local Folder for One-Time Import";
    let picked = await pickLocalDirectory(title);
    if (!picked && !isTauriDesktop()) {
      picked = window.prompt(`${title} (full local path):`);
    }
    if (!picked) return;
    if (mode === "link") {
      setLinkModalPath(picked);
    } else {
      setImportFolderPath(picked);
    }
  };

  const handleConfirmLinkFolder = async () => {
    if (!linkModalPath) return;
    setBusy(true);
    setError(null);
    try {
      const summary = await api.authorizeFolder({
        root_path: linkModalPath,
        include_subfolders: linkSubfolders,
        auto_sync: linkAutoSync,
        allowed_extensions: linkExts,
        max_file_size_mb: linkMaxMb,
        excluded_dirs: linkExclDirs
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        excluded_patterns: linkExclPatterns
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setLinkModalPath(null);
      setTab("folders");
      onNotify(
        "ok",
        `Authorized "${summary.folder.name}": indexed ${summary.added_files} document(s) in ${summary.elapsed_ms.toFixed(0)} ms.`
      );
      await fetchAll();
      onDocumentsChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to authorize folder.");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmOneTimeImport = async () => {
    if (!importFolderPath) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.importFolderOneTime({
        root_path: importFolderPath,
        include_subfolders: importSubfolders,
        allowed_extensions: [".pdf", ".docx", ".txt", ".md"],
        max_file_size_mb: 50,
        copy_files: importCopyFiles,
      });
      setImportFolderPath(null);
      setTab("documents");
      onNotify(
        "ok",
        `Imported ${res.imported_files} document(s) from "${res.folder_name}" (${res.duplicate_files} duplicates skipped).`
      );
      await fetchAll();
      onDocumentsChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Folder import failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleRescanFolder = async (folder: LinkedFolderRecord) => {
    setSyncingId(folder.folder_id);
    setError(null);
    try {
      const s = await api.syncFolder(folder.folder_id);
      onNotify(
        "ok",
        `Synced "${folder.name}": +${s.added_files} new, ~${s.updated_files} updated, -${s.removed_files} removed (${s.unchanged_files} unchanged).`
      );
      await fetchAll();
      onDocumentsChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Folder sync failed.");
    } finally {
      setSyncingId(null);
    }
  };

  const handleTogglePauseFolder = async (folder: LinkedFolderRecord) => {
    try {
      await api.updateFolder(folder.folder_id, { paused: !folder.paused });
      onNotify("ok", folder.paused ? `Resumed "${folder.name}".` : `Paused "${folder.name}".`);
      await fetchAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update folder.");
    }
  };

  const handleViewFolderDocs = async (folder: LinkedFolderRecord) => {
    setViewingFolder(folder);
    try {
      setViewingFolderDocs(await api.listFolderDocuments(folder.folder_id));
    } catch {
      setViewingFolderDocs([]);
    }
  };

  const handleOpenEditExclusions = (folder: LinkedFolderRecord) => {
    setEditingFolder(folder);
    setEditExcludedDirs(folder.excluded_dirs.join(", "));
    setEditExcludedPatterns(folder.excluded_patterns.join(", "));
  };

  const handleSaveExclusions = async () => {
    if (!editingFolder) return;
    setBusy(true);
    try {
      await api.updateFolder(editingFolder.folder_id, {
        excluded_dirs: editExcludedDirs
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        excluded_patterns: editExcludedPatterns
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setEditingFolder(null);
      onNotify("ok", "Updated exclusion rules. Click Rescan to apply.");
      await fetchAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save exclusions.");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmRevoke = async () => {
    if (!revokingFolder) return;
    setBusy(true);
    try {
      await api.revokeFolder(revokingFolder.folder_id);
      onNotify(
        "ok",
        `Revoked access to "${revokingFolder.name}". Original files on disk were not modified.`
      );
      setRevokingFolder(null);
      await fetchAll();
      onDocumentsChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to revoke folder.");
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteDoc = async (doc: DocumentRecord) => {
    setError(null);
    try {
      await api.deleteDocument(doc.document_id);
      onNotify("ok", `Removed "${doc.title}" and updated FAISS index.`);
      await fetchAll();
      onDocumentsChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Delete failed.");
    }
  };

  const handleReindex = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.reindexDocuments();
      onNotify("ok", `Rebuilt FAISS index (${res.chunks_indexed} chunks in ${res.elapsed_ms.toFixed(0)} ms).`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Re-index failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) {
      setHits(null);
      return;
    }
    setSearching(true);
    setError(null);
    try {
      setHits(await api.searchDocuments(query.trim(), 5));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Semantic search failed.");
    } finally {
      setSearching(false);
    }
  };

  const totalIndexedDocs =
    docs.length + folders.reduce((sum, f) => sum + f.indexed_files_count, 0);

  return (
    <div className="h-full overflow-y-auto px-6 sm:px-8 py-6 max-w-[1000px] mx-auto space-y-6">
      <input
        ref={inputRef}
        type="file"
        multiple
        accept=".pdf,.docx,.txt,.md,.csv,.json"
        className="hidden"
        onChange={(e) => {
          void handleBrowserUpload(e.target.files);
          e.target.value = "";
        }}
      />

      {/* Header & Add Source Dropdown */}
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-baseline gap-3">
          <h1 className="text-[22px] font-semibold tracking-[-0.02em]">Knowledge Base</h1>
          <span className="text-[12px] font-mono tabular-nums" style={{ color: "var(--fg-muted)" }}>
            {totalIndexedDocs} indexed · {folders.length} linked{" "}
            {folders.length === 1 ? "folder" : "folders"}
          </span>
        </div>

        <div className="flex items-center gap-2">
          {/* Add Source Menu */}
          <div ref={addMenuRef} className="relative">
            <Button
              variant="primary"
              size="sm"
              disabled={busy}
              onClick={() => setAddMenuOpen((v) => !v)}
            >
              {busy ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Plus className="w-3.5 h-3.5" />
              )}
              Add Source
              <ChevronDown className="w-3 h-3" />
            </Button>

            {addMenuOpen && (
              <div className="glass-popover absolute right-0 mt-1.5 w-72 rounded-[9px] p-1 z-50">
                <button
                  type="button"
                  onClick={() => void handleImportFiles()}
                  className="w-full text-left rounded-[6px] px-2.5 py-2 transition-colors cursor-pointer flex items-start gap-2.5"
                  onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = "var(--surface-hover)")}
                  onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = "transparent")}
                >
                  <FileText className="w-4 h-4 mt-0.5 shrink-0" style={{ color: "var(--fg-secondary)" }} />
                  <div>
                    <div className="text-[12.5px] font-medium">Import Files</div>
                    <div className="text-[11px]" style={{ color: "var(--fg-muted)" }}>
                      Add individual PDF, DOCX, TXT, MD, CSV, or JSON files.
                    </div>
                  </div>
                </button>
                <button
                  type="button"
                  onClick={() => void handleStartFolderFlow("import")}
                  className="w-full text-left rounded-[6px] px-2.5 py-2 transition-colors cursor-pointer flex items-start gap-2.5"
                  onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = "var(--surface-hover)")}
                  onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = "transparent")}
                >
                  <FolderInput className="w-4 h-4 mt-0.5 shrink-0" style={{ color: "var(--fg-secondary)" }} />
                  <div>
                    <div className="text-[12.5px] font-medium">Import Folder (One-Time)</div>
                    <div className="text-[11px]" style={{ color: "var(--fg-muted)" }}>
                      Discover & index supported files once without linking.
                    </div>
                  </div>
                </button>
                <button
                  type="button"
                  onClick={() => void handleStartFolderFlow("link")}
                  className="w-full text-left rounded-[6px] px-2.5 py-2 transition-colors cursor-pointer flex items-start gap-2.5"
                  onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = "var(--surface-hover)")}
                  onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = "transparent")}
                >
                  <FolderPlus className="w-4 h-4 mt-0.5 shrink-0" style={{ color: "var(--fg-secondary)" }} />
                  <div>
                    <div className="text-[12.5px] font-medium">Link Local Folder</div>
                    <div className="text-[11px]" style={{ color: "var(--fg-muted)" }}>
                      Authorize read-only incremental sync in place.
                    </div>
                  </div>
                </button>
              </div>
            )}
          </div>

          <Button
            variant="ghost"
            size="sm"
            onClick={() => void handleReindex()}
            disabled={busy || totalIndexedDocs === 0}
          >
            <RefreshCw className={`w-3.5 h-3.5 ${busy ? "animate-spin" : ""}`} />
            Rebuild Index
          </Button>
        </div>
      </header>

      {/* Tabs + Search Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SegmentedControl<"documents" | "folders">
          value={tab}
          onChange={setTab}
          options={[
            { value: "documents", label: `Documents (${docs.length})` },
            { value: "folders", label: `Linked Folders (${folders.length})` },
          ]}
        />

        <form onSubmit={(e) => void handleSearch(e)} className="flex-1 min-w-[240px] max-w-md flex items-center gap-2">
          <div
            className="flex-1 flex items-center gap-2 rounded-[7px] border px-2.5 py-1"
            style={{
              backgroundColor: "var(--bg-input)",
              borderColor: "var(--border-subtle)",
            }}
          >
            <Search className="w-3.5 h-3.5 shrink-0" style={{ color: "var(--fg-muted)" }} />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Semantic search across indexed sources..."
              className="flex-1 bg-transparent text-[12.5px] outline-none"
            />
            {query && (
              <button
                type="button"
                onClick={() => {
                  setQuery("");
                  setHits(null);
                }}
                aria-label="Clear search"
                className="p-0.5 cursor-pointer"
                style={{ color: "var(--fg-muted)" }}
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
          <Button type="submit" variant="secondary" size="sm" disabled={searching || totalIndexedDocs === 0}>
            {searching ? "..." : "Search"}
          </Button>
        </form>
      </div>

      {error && (
        <div
          className="rounded-[8px] px-3.5 py-2.5 text-[12.5px] flex items-center justify-between gap-3"
          style={{ backgroundColor: "var(--status-err-bg)", color: "var(--status-err)" }}
        >
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setError(null)}
            className="text-[11.5px] underline cursor-pointer shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Semantic Search Results */}
      {hits !== null && (
        <section className="border-y py-4 space-y-3" style={{ borderColor: "var(--border-subtle)" }}>
          <div className="flex items-center justify-between">
            <h2 className="text-[13px] font-medium">Search Results ({hits.length})</h2>
            <button
              type="button"
              onClick={() => setHits(null)}
              className="text-[12px] cursor-pointer"
              style={{ color: "var(--fg-muted)" }}
            >
              Close
            </button>
          </div>
          {hits.length === 0 ? (
            <p className="text-[12.5px]" style={{ color: "var(--fg-muted)" }}>
              No matching passages found.
            </p>
          ) : (
            <div className="hairline-divide">
              {hits.map((h) => (
                <div key={h.citation.chunk_id} className="py-2.5 space-y-1 text-[12.5px]">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">
                      {h.citation.document_title}
                      {h.citation.page_number
                        ? ` · p. ${h.citation.page_number}`
                        : h.citation.section_title
                        ? ` · ${h.citation.section_title}`
                        : ""}
                    </span>
                    <span className="font-mono text-[11.5px] tabular-nums" style={{ color: "var(--fg-muted)" }}>
                      cos {h.citation.score.toFixed(4)}
                    </span>
                  </div>
                  <p className="leading-relaxed" style={{ color: "var(--fg-secondary)" }}>
                    {h.full_text}
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* TAB 1: Individual Documents */}
      {tab === "documents" && (
        <section>
          {loading ? (
            <p className="py-10 text-[13px]" style={{ color: "var(--fg-muted)" }}>
              Loading documents...
            </p>
          ) : docs.length === 0 ? (
            <div className="py-14 text-center space-y-2 border-y" style={{ borderColor: "var(--border-subtle)" }}>
              <p className="text-[14px] font-medium">No individually imported documents</p>
              <p className="text-[12.5px] max-w-md mx-auto" style={{ color: "var(--fg-muted)" }}>
                Use <strong>Add Source</strong> to import individual files, perform a one-time folder
                import, or authorize a linked local folder.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr
                    className="border-b text-[11.5px]"
                    style={{ borderColor: "var(--border-subtle)", color: "var(--fg-muted)" }}
                  >
                    <th className="py-2 pr-4 font-medium">Name</th>
                    <th className="py-2 px-3 font-medium">Type</th>
                    <th className="py-2 px-3 font-medium">Size</th>
                    <th className="py-2 px-3 font-medium">Chunks</th>
                    <th className="py-2 px-3 font-medium">Status</th>
                    <th className="py-2 px-3 font-medium">Imported</th>
                    <th className="py-2 pl-3 text-right font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="hairline-divide text-[13px]">
                  {docs.map((doc) => (
                    <tr key={doc.document_id}>
                      <td className="py-2.5 pr-4">
                        <div className="flex items-center gap-2.5 min-w-0">
                          <FileText
                            className="w-4 h-4 shrink-0"
                            strokeWidth={1.75}
                            style={{ color: "var(--fg-muted)" }}
                          />
                          <span className="font-medium truncate max-w-[280px]" title={doc.title}>
                            {doc.title}
                          </span>
                        </div>
                      </td>
                      <td className="py-2.5 px-3 font-mono text-[11.5px] uppercase" style={{ color: "var(--fg-secondary)" }}>
                        {doc.file_type}
                      </td>
                      <td className="py-2.5 px-3 font-mono text-[12px] tabular-nums" style={{ color: "var(--fg-secondary)" }}>
                        {(doc.file_size_bytes / 1024).toFixed(1)} KB
                      </td>
                      <td className="py-2.5 px-3 font-mono text-[12px] tabular-nums" style={{ color: "var(--fg-secondary)" }}>
                        {doc.chunk_count}
                      </td>
                      <td className="py-2.5 px-3 text-[12px]">
                        <span className="inline-flex items-center gap-1.5">
                          <StatusDot tone="ok" />
                          <span style={{ color: "var(--fg-secondary)" }}>Indexed</span>
                        </span>
                      </td>
                      <td className="py-2.5 px-3 font-mono text-[11.5px] tabular-nums" style={{ color: "var(--fg-muted)" }}>
                        {doc.created_at_utc.slice(0, 10)}
                      </td>
                      <td className="py-2.5 pl-3 text-right">
                        <div className="inline-flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => setDetailDoc(doc)}
                            title="Document metadata"
                            className="p-1.5 rounded-[6px] cursor-pointer"
                            style={{ color: "var(--fg-muted)" }}
                          >
                            <Info className="w-3.5 h-3.5" strokeWidth={1.75} />
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleDeleteDoc(doc)}
                            title="Delete document"
                            className="p-1.5 rounded-[6px] cursor-pointer"
                            style={{ color: "var(--fg-muted)" }}
                          >
                            <Trash2 className="w-3.5 h-3.5" strokeWidth={1.75} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* TAB 2: Linked Authorized Folders */}
      {tab === "folders" && (
        <section>
          {folders.length === 0 ? (
            <div className="py-14 text-center space-y-2 border-y" style={{ borderColor: "var(--border-subtle)" }}>
              <p className="text-[14px] font-medium">No linked folders authorized</p>
              <p className="text-[12.5px] max-w-md mx-auto" style={{ color: "var(--fg-muted)" }}>
                DeskLLM never scans your computer automatically. Authorize a specific local folder
                (read-only) to index documents in place with incremental synchronization.
              </p>
              <div className="pt-2">
                <Button variant="secondary" size="sm" onClick={() => void handleStartFolderFlow("link")}>
                  <FolderPlus className="w-3.5 h-3.5" />
                  Link Local Folder
                </Button>
              </div>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr
                    className="border-b text-[11.5px]"
                    style={{ borderColor: "var(--border-subtle)", color: "var(--fg-muted)" }}
                  >
                    <th className="py-2 pr-4 font-medium">Folder</th>
                    <th className="py-2 px-3 font-medium">Indexed / Found</th>
                    <th className="py-2 px-3 font-medium">Status</th>
                    <th className="py-2 px-3 font-medium">Last Scan</th>
                    <th className="py-2 pl-3 text-right font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="hairline-divide text-[13px]">
                  {folders.map((fld) => {
                    const isSyncing = syncingId === fld.folder_id;
                    const statusTone =
                      fld.status === "synced"
                        ? "ok"
                        : fld.status === "paused"
                        ? "warn"
                        : fld.status === "missing" || fld.status === "error"
                        ? "err"
                        : "neutral";
                    return (
                      <tr key={fld.folder_id}>
                        <td className="py-3 pr-4">
                          <div className="flex items-start gap-2.5 min-w-0">
                            <Folder
                              className="w-4 h-4 mt-0.5 shrink-0"
                              strokeWidth={1.75}
                              style={{ color: "var(--fg-muted)" }}
                            />
                            <div className="min-w-0">
                              <div className="font-medium truncate max-w-[200px]">{fld.name}</div>
                              <div
                                className="text-[11px] font-mono truncate max-w-[220px]"
                                style={{ color: "var(--fg-muted)" }}
                                title={fld.root_path}
                              >
                                {fld.root_path}
                              </div>
                            </div>
                          </div>
                        </td>
                        <td className="py-3 px-3 font-mono text-[12px] tabular-nums" style={{ color: "var(--fg-secondary)" }}>
                          {fld.indexed_files_count} / {fld.supported_files_count}
                        </td>
                        <td className="py-3 px-3 text-[12px]">
                          <span className="inline-flex items-center gap-1.5">
                            <StatusDot tone={statusTone} />
                            <span className="capitalize" style={{ color: "var(--fg-secondary)" }}>
                              {isSyncing ? "Syncing" : fld.status}
                            </span>
                          </span>
                        </td>
                        <td className="py-3 px-3 font-mono text-[11.5px] tabular-nums" style={{ color: "var(--fg-muted)" }}>
                          {fld.last_scan_utc ? fld.last_scan_utc.replace("T", " ").slice(0, 16) : "—"}
                        </td>
                        <td className="py-3 pl-3 text-right">
                          <div className="inline-flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => void handleRescanFolder(fld)}
                              disabled={isSyncing}
                              title="Incremental rescan"
                              className="p-1.5 rounded-[6px] cursor-pointer"
                              style={{ color: "var(--fg-secondary)" }}
                            >
                              <RefreshCw className={`w-3.5 h-3.5 ${isSyncing ? "animate-spin" : ""}`} />
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleTogglePauseFolder(fld)}
                              title={fld.paused ? "Resume sync" : "Pause sync"}
                              className="p-1.5 rounded-[6px] cursor-pointer"
                              style={{ color: "var(--fg-muted)" }}
                            >
                              {fld.paused ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleViewFolderDocs(fld)}
                              title="View indexed documents"
                              className="p-1.5 rounded-[6px] cursor-pointer"
                              style={{ color: "var(--fg-muted)" }}
                            >
                              <FileText className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => handleOpenEditExclusions(fld)}
                              title="Configure exclusions"
                              className="p-1.5 rounded-[6px] cursor-pointer"
                              style={{ color: "var(--fg-muted)" }}
                            >
                              <Settings2 className="w-3.5 h-3.5" />
                            </button>
                            {isTauriDesktop() && (
                              <button
                                type="button"
                                onClick={() => void openFolderInExplorer(fld.root_path)}
                                title="Open folder in file explorer"
                                className="p-1.5 rounded-[6px] cursor-pointer"
                                style={{ color: "var(--fg-muted)" }}
                              >
                                <ExternalLink className="w-3.5 h-3.5" />
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => setRevokingFolder(fld)}
                              title="Revoke authorization"
                              className="p-1.5 rounded-[6px] cursor-pointer"
                              style={{ color: "var(--status-err)" }}
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* Modal: Explicit Folder Authorization Confirmation */}
      <Modal
        open={linkModalPath !== null}
        title="Authorize Local Folder"
        subtitle="Grant read-only local indexing access to DeskLLM"
        onClose={() => setLinkModalPath(null)}
      >
        <div className="space-y-4 text-[12.5px]">
          <div className="space-y-1">
            <div style={{ color: "var(--fg-muted)" }}>Selected Directory</div>
            <div
              className="rounded-[7px] p-2.5 font-mono text-[11.5px] break-all"
              style={{ backgroundColor: "var(--bg-elevated)" }}
            >
              {linkModalPath}
            </div>
          </div>

          <p className="leading-relaxed" style={{ color: "var(--fg-secondary)" }}>
            DeskLLM will request <strong>read-only</strong> access to scan and locally index
            supported documents inside this folder. Original files stay in place and are never
            modified or deleted. Unrelated sibling directories are not accessed.
          </p>

          <div className="hairline-divide border-y" style={{ borderColor: "var(--border-subtle)" }}>
            <div className="py-2.5 flex items-center justify-between">
              <span>Include subfolders</span>
              <Toggle checked={linkSubfolders} onChange={setLinkSubfolders} label="Include subfolders" />
            </div>
            <div className="py-2.5 flex items-center justify-between">
              <span>Automatic change detection (or manual sync only)</span>
              <Toggle checked={linkAutoSync} onChange={setLinkAutoSync} label="Auto sync" />
            </div>
            <div className="py-2.5 flex items-center justify-between gap-4">
              <span>Maximum file size (MB)</span>
              <input
                type="number"
                min={1}
                max={200}
                value={linkMaxMb}
                onChange={(e) => setLinkMaxMb(Number(e.target.value))}
                className="w-20 rounded-[6px] border px-2 py-1 font-mono text-right"
                style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <div style={{ color: "var(--fg-muted)" }}>Supported File Types</div>
            <div className="flex flex-wrap gap-1.5">
              {ALL_EXTS.map((ext) => {
                const active = linkExts.includes(ext);
                return (
                  <button
                    key={ext}
                    type="button"
                    onClick={() =>
                      setLinkExts((prev) =>
                        active ? prev.filter((x) => x !== ext) : [...prev, ext]
                      )
                    }
                    className="rounded-[5px] border px-2 py-0.5 font-mono text-[11.5px] cursor-pointer"
                    style={{
                      backgroundColor: active ? "var(--surface-selected)" : "transparent",
                      borderColor: "var(--border-subtle)",
                      color: active ? "var(--fg-primary)" : "var(--fg-muted)",
                    }}
                  >
                    {ext}
                  </button>
                );
              })}
            </div>
          </div>

          <label className="block space-y-1">
            <span style={{ color: "var(--fg-muted)" }}>Excluded Directories (comma-separated)</span>
            <input
              type="text"
              value={linkExclDirs}
              onChange={(e) => setLinkExclDirs(e.target.value)}
              className="w-full rounded-[6px] border px-2.5 py-1.5 font-mono text-[11.5px]"
              style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
            />
          </label>

          <label className="block space-y-1">
            <span style={{ color: "var(--fg-muted)" }}>Excluded File Patterns (secrets & binaries blocked by default)</span>
            <input
              type="text"
              value={linkExclPatterns}
              onChange={(e) => setLinkExclPatterns(e.target.value)}
              className="w-full rounded-[6px] border px-2.5 py-1.5 font-mono text-[11.5px]"
              style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
            />
          </label>

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" size="sm" onClick={() => setLinkModalPath(null)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              size="sm"
              disabled={busy || linkExts.length === 0}
              onClick={() => void handleConfirmLinkFolder()}
            >
              {busy ? "Indexing..." : "Authorize & Index Folder"}
            </Button>
          </div>
        </div>
      </Modal>

      {/* Modal: One-Time Folder Import */}
      <Modal
        open={importFolderPath !== null}
        title="One-Time Folder Import"
        subtitle="Discover and index supported documents once without keeping the folder linked"
        onClose={() => setImportFolderPath(null)}
      >
        <div className="space-y-4 text-[12.5px]">
          <div
            className="rounded-[7px] p-2.5 font-mono text-[11.5px] break-all"
            style={{ backgroundColor: "var(--bg-elevated)" }}
          >
            {importFolderPath}
          </div>
          <div className="hairline-divide border-y" style={{ borderColor: "var(--border-subtle)" }}>
            <div className="py-2.5 flex items-center justify-between">
              <span>Include subfolders</span>
              <Toggle checked={importSubfolders} onChange={setImportSubfolders} label="Include subfolders" />
            </div>
            <div className="py-2.5 flex items-center justify-between gap-4">
              <div>
                <div>Copy files into DeskLLM storage</div>
                <div className="text-[11px]" style={{ color: "var(--fg-muted)" }}>
                  Off keeps references without duplicating large files on disk.
                </div>
              </div>
              <Toggle checked={importCopyFiles} onChange={setImportCopyFiles} label="Copy files" />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={() => setImportFolderPath(null)}>
              Cancel
            </Button>
            <Button variant="primary" size="sm" disabled={busy} onClick={() => void handleConfirmOneTimeImport()}>
              {busy ? "Importing..." : "Import Folder"}
            </Button>
          </div>
        </div>
      </Modal>

      {/* Modal: View Indexed Documents Inside Linked Folder */}
      <Modal
        open={viewingFolder !== null}
        title={viewingFolder ? `${viewingFolder.name} — Indexed Documents` : "Folder Documents"}
        subtitle={viewingFolder?.root_path}
        onClose={() => setViewingFolder(null)}
      >
        {viewingFolderDocs.length === 0 ? (
          <p className="text-[12.5px]" style={{ color: "var(--fg-muted)" }}>
            No supported documents indexed in this folder.
          </p>
        ) : (
          <div className="hairline-divide text-[12.5px]">
            {viewingFolderDocs.map((d) => (
              <div key={d.document_id} className="py-2 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="font-medium truncate">{d.title}</div>
                  <div className="text-[11px] font-mono" style={{ color: "var(--fg-muted)" }}>
                    {d.file_type.toUpperCase()} · {(d.file_size_bytes / 1024).toFixed(1)} KB · {d.chunk_count} chunks
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </Modal>

      {/* Modal: Edit Folder Exclusions */}
      <Modal
        open={editingFolder !== null}
        title="Folder Exclusion Rules"
        subtitle={editingFolder?.root_path}
        onClose={() => setEditingFolder(null)}
      >
        <div className="space-y-4 text-[12.5px]">
          <label className="block space-y-1">
            <span style={{ color: "var(--fg-muted)" }}>Excluded Directories</span>
            <input
              type="text"
              value={editExcludedDirs}
              onChange={(e) => setEditExcludedDirs(e.target.value)}
              className="w-full rounded-[6px] border px-2.5 py-1.5 font-mono text-[11.5px]"
              style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
            />
          </label>
          <label className="block space-y-1">
            <span style={{ color: "var(--fg-muted)" }}>Excluded File Patterns</span>
            <input
              type="text"
              value={editExcludedPatterns}
              onChange={(e) => setEditExcludedPatterns(e.target.value)}
              className="w-full rounded-[6px] border px-2.5 py-1.5 font-mono text-[11.5px]"
              style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
            />
          </label>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={() => setEditingFolder(null)}>
              Cancel
            </Button>
            <Button variant="primary" size="sm" disabled={busy} onClick={() => void handleSaveExclusions()}>
              Save Rules
            </Button>
          </div>
        </div>
      </Modal>

      {/* Modal: Revoke Linked Folder Confirmation */}
      <Modal
        open={revokingFolder !== null}
        title="Revoke Folder Authorization?"
        subtitle={revokingFolder?.name}
        onClose={() => setRevokingFolder(null)}
      >
        <div className="space-y-4 text-[12.5px]">
          <div className="flex items-start gap-2.5 leading-relaxed" style={{ color: "var(--fg-secondary)" }}>
            <ShieldAlert className="w-4 h-4 mt-0.5 shrink-0" style={{ color: "var(--status-warn)" }} />
            <div>
              Revoking removes DeskLLM&apos;s stored authorization, indexed chunks, and embeddings
              for this folder. <strong>Your original files on disk will not be deleted or modified.</strong>{" "}
              Past chat messages that already cited passages remain in your local conversation history.
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={() => setRevokingFolder(null)}>
              Cancel
            </Button>
            <Button variant="danger" size="sm" disabled={busy} onClick={() => void handleConfirmRevoke()}>
              Revoke Access
            </Button>
          </div>
        </div>
      </Modal>

      {/* Modal: Individual Document Metadata */}
      <Modal
        open={detailDoc !== null}
        title={detailDoc?.title ?? "Document Details"}
        subtitle={detailDoc?.filename}
        onClose={() => setDetailDoc(null)}
      >
        {detailDoc && (
          <dl className="hairline-divide text-[12.5px]">
            {[
              ["File Type", detailDoc.file_type.toUpperCase()],
              ["File Size", `${(detailDoc.file_size_bytes / 1024).toFixed(1)} KB`],
              ["Pages", String(detailDoc.page_count)],
              ["Characters", detailDoc.char_count.toLocaleString()],
              ["Indexed Chunks", String(detailDoc.chunk_count)],
              ["Source", detailDoc.source || "Local Import"],
              ["SHA-256", detailDoc.sha256],
            ].map(([label, val]) => (
              <div key={label} className="py-2 flex justify-between gap-4">
                <dt style={{ color: "var(--fg-muted)" }}>{label}</dt>
                <dd className="font-mono text-right break-all text-[11.5px]">{val}</dd>
              </div>
            ))}
            <div className="py-2 space-y-1">
              <dt style={{ color: "var(--fg-muted)" }}>File Location</dt>
              <dd
                className="font-mono text-[11px] break-all rounded-[6px] p-2"
                style={{ backgroundColor: "var(--bg-elevated)", color: "var(--fg-secondary)" }}
              >
                {detailDoc.file_path}
              </dd>
            </div>
          </dl>
        )}
      </Modal>
    </div>
  );
}

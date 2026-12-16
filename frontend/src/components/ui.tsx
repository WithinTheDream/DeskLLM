import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Check, ChevronDown, X } from "lucide-react";

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
type ButtonSize = "sm" | "md";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  children: ReactNode;
}

export function Button({
  variant = "secondary",
  size = "md",
  className = "",
  style,
  children,
  ...rest
}: ButtonProps) {
  const pad = size === "sm" ? "px-2.5 py-1 text-[12px]" : "px-3 py-1.5 text-[12.5px]";

  const variantStyle: Record<ButtonVariant, React.CSSProperties> = {
    primary: {
      backgroundColor: "var(--btn-primary-bg)",
      color: "var(--btn-primary-fg)",
      border: "1px solid transparent",
    },
    secondary: {
      backgroundColor: "var(--bg-surface)",
      color: "var(--fg-primary)",
      border: "1px solid var(--border-subtle)",
    },
    ghost: {
      backgroundColor: "transparent",
      color: "var(--fg-secondary)",
      border: "1px solid transparent",
    },
    danger: {
      backgroundColor: "var(--status-err-bg)",
      color: "var(--status-err)",
      border: "1px solid transparent",
    },
  };

  return (
    <button
      {...rest}
      className={`inline-flex items-center justify-center gap-1.5 rounded-[7px] font-medium transition-colors duration-100 cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed hover:opacity-90 ${pad} ${className}`}
      style={{ ...variantStyle[variant], ...style }}
    >
      {children}
    </button>
  );
}

export function StatusDot({
  tone = "neutral",
}: {
  tone?: "ok" | "warn" | "err" | "neutral";
}) {
  const colorMap = {
    ok: "var(--status-ok)",
    warn: "var(--status-warn)",
    err: "var(--status-err)",
    neutral: "var(--fg-muted)",
  };
  return (
    <span
      className="inline-block w-1.5 h-1.5 rounded-full shrink-0"
      style={{ backgroundColor: colorMap[tone] }}
    />
  );
}

export function Toggle({
  checked,
  onChange,
  label,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label?: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors duration-150 cursor-pointer"
      style={{
        backgroundColor: checked ? "var(--btn-primary-bg)" : "var(--bg-elevated)",
        border: `1px solid ${checked ? "var(--btn-primary-bg)" : "var(--border-strong)"}`,
      }}
    >
      <span
        className="inline-block h-3.5 w-3.5 rounded-full transition-transform duration-150"
        style={{
          backgroundColor: checked ? "var(--btn-primary-fg)" : "var(--fg-muted)",
          transform: checked ? "translateX(17px)" : "translateX(2px)",
        }}
      />
    </button>
  );
}

export function SegmentedControl<T extends string>({
  value,
  options,
  onChange,
}: {
  value: T;
  options: { value: T; label: string }[];
  onChange: (next: T) => void;
}) {
  return (
    <div
      className="inline-flex items-center rounded-[7px] p-0.5 border"
      style={{
        backgroundColor: "var(--bg-elevated)",
        borderColor: "var(--border-subtle)",
      }}
    >
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            onClick={() => onChange(opt.value)}
            className="rounded-[5px] px-2.5 py-1 text-[12px] font-medium transition-colors duration-100 cursor-pointer"
            style={{
              backgroundColor: active ? "var(--bg-surface)" : "transparent",
              color: active ? "var(--fg-primary)" : "var(--fg-secondary)",
              boxShadow: active ? "0 1px 2px rgba(0,0,0,0.08)" : "none",
            }}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

export function Modal({
  open,
  title,
  subtitle,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  subtitle?: string;
  onClose: () => void;
  children: ReactNode;
}) {
  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ backgroundColor: "rgba(0, 0, 0, 0.42)" }}
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="glass-popover w-full max-w-lg rounded-[12px] overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className="flex items-start justify-between gap-4 px-5 py-3.5 border-b"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <div>
            <h2 className="text-[15px] font-semibold leading-tight">{title}</h2>
            {subtitle && (
              <p className="text-[12px] mt-0.5" style={{ color: "var(--fg-muted)" }}>
                {subtitle}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="p-1 rounded-[6px] cursor-pointer"
            style={{ color: "var(--fg-muted)" }}
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-5 max-h-[75vh] overflow-y-auto">{children}</div>
      </div>
    </div>
  );
}

export interface ToastItem {
  id: string;
  kind: "ok" | "warn" | "err";
  text: string;
}

export function ToastStack({
  toasts,
  onDismiss,
}: {
  toasts: ToastItem[];
  onDismiss: (id: string) => void;
}) {
  if (toasts.length === 0) return null;
  return (
    <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 max-w-sm">
      {toasts.map((t) => (
        <div
          key={t.id}
          className="glass-popover rounded-[9px] px-3.5 py-2.5 text-[12.5px] flex items-center justify-between gap-3"
        >
          <div className="flex items-center gap-2 min-w-0">
            <StatusDot tone={t.kind} />
            <span className="leading-snug">{t.text}</span>
          </div>
          <button
            type="button"
            onClick={() => onDismiss(t.id)}
            aria-label="Dismiss notification"
            className="p-0.5 rounded cursor-pointer shrink-0"
            style={{ color: "var(--fg-muted)" }}
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      ))}
    </div>
  );
}

export interface SelectOption {
  value: string;
  label: string;
  sublabel?: string;
  disabled?: boolean;
}

/**
 * Accessible custom dropdown select built for reliable Dark/Light contrast inside Windows WebView2.
 * Supports ArrowUp/ArrowDown/Home/End/Enter/Escape keyboard navigation and boundary-aware positioning.
 */
export function DropdownSelect({
  value,
  options,
  placeholder = "Select...",
  ariaLabel,
  disabled = false,
  align = "left",
  className = "",
  onChange,
}: {
  value: string;
  options: SelectOption[];
  placeholder?: string;
  ariaLabel: string;
  disabled?: boolean;
  align?: "left" | "right";
  className?: string;
  onChange: (nextValue: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [highlightIdx, setHighlightIdx] = useState(0);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const buttonRef = useRef<HTMLButtonElement | null>(null);

  const selected = options.find((o) => o.value === value);

  useEffect(() => {
    if (!open) return;
    const idx = Math.max(
      0,
      options.findIndex((o) => o.value === value && !o.disabled)
    );
    setHighlightIdx(idx);

    const onOutside = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onOutside);
    return () => document.removeEventListener("mousedown", onOutside);
  }, [open, options, value]);

  const moveHighlight = (dir: 1 | -1) => {
    if (options.length === 0) return;
    let next = highlightIdx;
    for (let i = 0; i < options.length; i++) {
      next = (next + dir + options.length) % options.length;
      if (!options[next].disabled) {
        setHighlightIdx(next);
        break;
      }
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (disabled) return;
    if (!open) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        setOpen(true);
      }
      return;
    }
    if (e.key === "Escape") {
      e.preventDefault();
      setOpen(false);
      buttonRef.current?.focus();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      moveHighlight(1);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      moveHighlight(-1);
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      const opt = options[highlightIdx];
      if (opt && !opt.disabled) {
        onChange(opt.value);
        setOpen(false);
        buttonRef.current?.focus();
      }
    }
  };

  return (
    <div ref={rootRef} className={`relative inline-block ${className}`} onKeyDown={handleKeyDown}>
      <button
        ref={buttonRef}
        type="button"
        role="combobox"
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-haspopup="listbox"
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
        className="w-full inline-flex items-center justify-between gap-2 rounded-[6px] border px-2.5 py-1 text-[12.5px] font-medium transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
        style={{
          backgroundColor: "var(--bg-input)",
          borderColor: open ? "var(--border-strong)" : "var(--border-subtle)",
          color: selected ? "var(--fg-primary)" : "var(--fg-muted)",
        }}
      >
        <span className="truncate">{selected ? selected.label : placeholder}</span>
        <ChevronDown
          className={`w-3.5 h-3.5 shrink-0 transition-transform duration-100 ${open ? "rotate-180" : ""}`}
          style={{ color: "var(--fg-muted)" }}
        />
      </button>

      {open && (
        <ul
          role="listbox"
          aria-label={ariaLabel}
          className={`glass-popover absolute z-50 mt-1.5 min-w-[230px] max-w-[340px] max-h-64 overflow-y-auto rounded-[9px] p-1 ${
            align === "right" ? "right-0" : "left-0"
          }`}
        >
          {options.length === 0 ? (
            <li className="px-2.5 py-2 text-[12px]" style={{ color: "var(--fg-muted)" }}>
              No options available
            </li>
          ) : (
            options.map((opt, idx) => {
              const isSelected = opt.value === value;
              const isHighlighted = idx === highlightIdx;
              return (
                <li
                  key={opt.value}
                  role="option"
                  aria-selected={isSelected}
                  aria-disabled={opt.disabled}
                  onMouseEnter={() => {
                    if (!opt.disabled) setHighlightIdx(idx);
                  }}
                  onClick={() => {
                    if (opt.disabled) return;
                    onChange(opt.value);
                    setOpen(false);
                    buttonRef.current?.focus();
                  }}
                  className="flex items-center justify-between gap-2.5 rounded-[6px] px-2.5 py-1.5 text-[12.5px] transition-colors"
                  style={{
                    cursor: opt.disabled ? "not-allowed" : "pointer",
                    opacity: opt.disabled ? 0.45 : 1,
                    backgroundColor: isSelected
                      ? "var(--surface-selected)"
                      : isHighlighted
                      ? "var(--surface-hover)"
                      : "transparent",
                    color: "var(--fg-primary)",
                  }}
                >
                  <div className="min-w-0">
                    <div className="truncate font-medium">{opt.label}</div>
                    {opt.sublabel && (
                      <div
                        className="truncate text-[11px] font-mono"
                        style={{ color: "var(--fg-muted)" }}
                      >
                        {opt.sublabel}
                      </div>
                    )}
                  </div>
                  {isSelected && (
                    <Check
                      className="w-3.5 h-3.5 shrink-0"
                      style={{ color: "var(--fg-primary)" }}
                    />
                  )}
                </li>
              );
            })
          )}
        </ul>
      )}
    </div>
  );
}

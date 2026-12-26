import { useEffect, useState } from "react";
import Icon from "./Icon.jsx";

export function Button({ children, variant = "primary", className = "", loading = false, disabled = false, type = "button", ...props }) {
  const variants = {
    primary: "bg-brand text-brand-ink hover:brightness-110",
    secondary: "border border-line bg-panel-high text-ink hover:bg-panel",
    ghost: "text-muted hover:bg-panel-high hover:text-ink",
    danger: "bg-error-bg text-error-ink hover:brightness-110",
  };

  return (
    <button
      className={`focus-ring inline-flex min-h-10 items-center justify-center gap-2 rounded-md px-4 py-2 text-sm font-semibold transition-colors duration-150 disabled:cursor-not-allowed ${variants[variant]} ${className}`}
      disabled={loading || disabled}
      type={type}
      {...props}
    >
      {loading && <Icon name="loader" size={16} className="animate-spin" />}
      {children}
    </button>
  );
}

export function IconButton({ label, children, className = "", ...props }) {
  return (
    <button
      aria-label={label}
      className={`focus-ring inline-flex h-10 w-10 items-center justify-center rounded-md border border-line bg-panel text-muted transition-colors hover:bg-panel-high hover:text-ink ${className}`}
      type="button"
      {...props}
    >
      {children}
    </button>
  );
}

export function ThemeToggle() {
  const [light, setLight] = useState(() => document.documentElement.classList.contains("light"));
  return (
    <IconButton
      label={light ? "Switch to dark theme" : "Switch to light theme"}
      onClick={() => {
        const nextTheme = light ? "dark" : "light";
        document.documentElement.classList.toggle("light", nextTheme === "light");
        document.documentElement.classList.toggle("dark", nextTheme === "dark");
        localStorage.setItem("eventflow-theme", nextTheme);
        window.dispatchEvent(new Event("eventflow:theme-change"));
        setLight(nextTheme === "light");
      }}
    >
      <Icon name={light ? "moon" : "sun"} size={17} />
    </IconButton>
  );
}

export function PageHeader({ title, description, actions }) {
  return (
    <div className="mb-7 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
      <div>
        <h1 className="font-display text-3xl font-semibold tracking-tight text-ink sm:text-[2rem]">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-sm leading-6 text-muted">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Field({ label, error, hint, className = "", ...props }) {
  const id = props.id || props.name;
  return (
    <label className={`block ${className}`} htmlFor={id}>
      <span className="mb-1.5 block text-xs font-medium text-ink">{label}</span>
      <input
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
        className={`focus-ring min-h-10 w-full rounded-md border bg-field px-3 py-2 text-sm text-ink placeholder:text-subtle ${error ? "border-error-ink" : "border-line"}`}
        id={id}
        {...props}
      />
      {error && <span className="mt-1 block text-xs text-error-ink" id={`${id}-error`}>{error}</span>}
      {!error && hint && <span className="mt-1 block text-xs text-muted" id={`${id}-hint`}>{hint}</span>}
    </label>
  );
}

export function PasswordField({ label = "Password", error, ...props }) {
  const [visible, setVisible] = useState(false);
  const id = props.id || props.name;
  return (
    <label className="block" htmlFor={id}>
      <span className="mb-1.5 block text-xs font-medium text-ink">{label}</span>
      <span className={`flex min-h-10 items-center rounded-md border bg-field pr-2 ${error ? "border-error-ink" : "border-line"}`}>
        <input
          aria-invalid={Boolean(error)}
          className="focus-ring min-w-0 flex-1 rounded-md bg-transparent px-3 py-2 text-sm text-ink placeholder:text-subtle"
          id={id}
          type={visible ? "text" : "password"}
          {...props}
        />
        <button aria-label={visible ? "Hide password" : "Show password"} className="focus-ring rounded p-1.5 text-muted hover:text-ink" onClick={() => setVisible((value) => !value)} type="button">
          <Icon name="eye" size={16} />
        </button>
      </span>
      {error && <span className="mt-1 block text-xs text-error-ink">{error}</span>}
    </label>
  );
}

export function TextareaField({ label, error, hint, className = "", ...props }) {
  const id = props.id || props.name;
  return (
    <label className={`block ${className}`} htmlFor={id}>
      <span className="mb-1.5 block text-xs font-medium text-ink">{label}</span>
      <textarea
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
        className={`focus-ring min-h-32 w-full resize-y rounded-md border bg-field px-3 py-2 text-sm text-ink placeholder:text-subtle ${error ? "border-error-ink" : "border-line"}`}
        id={id}
        {...props}
      />
      {error && <span className="mt-1 block text-xs text-error-ink" id={`${id}-error`}>{error}</span>}
      {!error && hint && <span className="mt-1 block text-xs text-muted" id={`${id}-hint`}>{hint}</span>}
    </label>
  );
}

export function Alert({ children, tone = "error", className = "" }) {
  const styles = {
    error: "border-error-ink/30 bg-error-bg text-error-ink",
    success: "border-success-ink/30 bg-success-bg text-success-ink",
    info: "border-brand/30 bg-brand/10 text-ink",
    warning: "border-warning-ink/30 bg-warning-bg text-warning-ink",
  };
  return <div className={`rounded-md border px-3 py-2.5 text-sm ${styles[tone]} ${className}`} role={tone === "error" ? "alert" : "status"}>{children}</div>;
}

export function Spinner({ label = "Loading", className = "" }) {
  return (
    <div aria-live="polite" className={`flex items-center gap-2 text-sm text-muted ${className}`} role="status">
      <Icon className="animate-spin" name="loader" size={17} />
      <span>{label}</span>
    </div>
  );
}

export function EmptyState({ title, description, action, icon = "overview" }) {
  return (
    <div className="flex min-h-52 flex-col items-center justify-center rounded-lg border border-dashed border-line bg-panel-low px-6 py-10 text-center">
      <span className="mb-3 grid h-10 w-10 place-items-center rounded-full bg-panel-high text-muted"><Icon name={icon} /></span>
      <h2 className="font-display text-lg font-semibold text-ink">{title}</h2>
      {description && <p className="mt-1 max-w-md text-sm text-muted">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Card({ children, className = "", ...props }) {
  return <section className={`rounded-lg border border-line bg-panel ${className}`} {...props}>{children}</section>;
}

export function Modal({ title, description, onClose, children, width = "max-w-lg" }) {
  useEffect(() => {
    const onKeyDown = (event) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 p-0 sm:items-center sm:p-4" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <section aria-describedby={description ? "modal-description" : undefined} aria-labelledby="modal-title" aria-modal="true" className={`w-full ${width} rounded-t-xl border border-line bg-panel p-5 shadow-2xl sm:rounded-xl sm:p-6`} role="dialog">
        <div className="mb-5 flex items-start justify-between gap-4">
          <div>
            <h2 className="font-display text-xl font-semibold text-ink" id="modal-title">{title}</h2>
            {description && <p className="mt-1 text-sm text-muted" id="modal-description">{description}</p>}
          </div>
          <IconButton label="Close dialog" onClick={onClose}><Icon name="close" /></IconButton>
        </div>
        {children}
      </section>
    </div>
  );
}

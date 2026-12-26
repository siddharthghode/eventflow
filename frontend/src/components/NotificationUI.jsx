import { Link } from "react-router";
import Icon from "./Icon.jsx";
import { EmptyState, IconButton, Spinner } from "./UI.jsx";
import { formatDate, shortId } from "../utils.js";

const statusClasses = {
  pending: "bg-warning-bg text-warning-ink",
  processing: "bg-warning-bg text-warning-ink",
  delivered: "bg-success-bg text-success-ink",
  failed: "bg-error-bg text-error-ink",
};

export function StatusBadge({ status }) {
  const normalized = status?.toLowerCase() || "pending";
  const icon = normalized === "delivered" ? "check" : normalized === "failed" ? "error" : "clock";
  const label = normalized.charAt(0).toUpperCase() + normalized.slice(1);
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded px-2 py-1 text-xs font-medium ${statusClasses[normalized] || "bg-panel-high text-muted"}`}>
      <Icon name={icon} size={13} /> {label}
    </span>
  );
}

export function NotificationTable({ notifications, onSelect, compact = false }) {
  if (!notifications.length) {
    return <EmptyState title="No notifications yet" description="Create a notification to see its request and delivery status here." icon="bell" action={<Link className="inline-flex min-h-10 items-center rounded-md bg-brand px-4 py-2 text-sm font-semibold text-brand-ink hover:brightness-110" to="/notifications/new">Create notification</Link>} />;
  }

  return (
    <div className="overflow-hidden rounded-lg border border-line bg-panel">
      <div className="scrollbar-thin overflow-x-auto">
        <table className="w-full min-w-[760px] border-collapse text-left text-sm">
          <thead className="bg-panel-low text-xs font-medium text-muted">
            <tr>
              <th className="whitespace-nowrap px-4 py-3">Notification ID</th>
              <th className="whitespace-nowrap px-4 py-3">Recipient</th>
              <th className="px-4 py-3">Subject</th>
              <th className="whitespace-nowrap px-4 py-3">Status</th>
              <th className="whitespace-nowrap px-4 py-3">Created date</th>
              {onSelect && <th className="px-4 py-3 text-right">Details</th>}
            </tr>
          </thead>
          <tbody>
            {notifications.map((notification) => (
              <tr className="border-t border-line transition-colors hover:bg-panel-high/60" key={notification.id}>
                <td className="px-4 py-3 font-mono text-xs text-muted" title={notification.id}>{shortId(notification.id)}</td>
                <td className="max-w-56 truncate px-4 py-3 text-ink">{notification.recipient}</td>
                <td className="max-w-sm px-4 py-3 text-ink">
                  <span className={compact ? "block truncate" : "line-clamp-2"}>{notification.subject}</span>
                </td>
                <td className="px-4 py-3"><StatusBadge status={notification.status} /></td>
                <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-muted">{formatDate(notification.created_at)}</td>
                {onSelect && <td className="px-4 py-3 text-right"><button className="focus-ring rounded px-2 py-1 text-xs font-medium text-ink hover:text-brand" onClick={() => onSelect(notification)} type="button">Inspect</button></td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function NotificationDrawer({ notification, loading, error, onClose }) {
  if (!notification && !loading && !error) return null;
  return (
    <div className="fixed inset-0 z-40 bg-black/50" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <aside aria-label="Notification details" aria-modal="true" className="absolute inset-y-0 right-0 flex w-full max-w-md flex-col border-l border-line bg-panel-high p-5 shadow-2xl sm:p-6" role="dialog">
        <div className="mb-6 flex items-start justify-between gap-4">
          <div><h2 className="font-display text-xl font-semibold">Notification details</h2><p className="mt-1 text-xs text-muted">Full request data from the active tenant.</p></div>
          <IconButton label="Close notification details" onClick={onClose}><Icon name="close" /></IconButton>
        </div>
        {loading && <Spinner label="Loading notification" />}
        {error && <p className="rounded-md bg-error-bg p-3 text-sm text-error-ink" role="alert">{error}</p>}
        {notification && !loading && (
          <dl className="space-y-5 overflow-y-auto text-sm">
            <Detail label="Notification ID"><span className="break-all font-mono text-xs">{notification.id}</span></Detail>
            <Detail label="Status"><StatusBadge status={notification.status} /></Detail>
            <Detail label="Recipient">{notification.recipient}</Detail>
            <Detail label="Subject">{notification.subject}</Detail>
            <Detail label="Message"><pre className="whitespace-pre-wrap break-words font-body text-sm">{notification.message}</pre></Detail>
            <Detail label="Idempotency key"><span className="break-all font-mono text-xs">{notification.idempotency_key}</span></Detail>
            <Detail label="Created date"><span className="font-mono text-xs">{formatDate(notification.created_at)}</span></Detail>
            <Detail label="Updated date"><span className="font-mono text-xs">{formatDate(notification.updated_at)}</span></Detail>
          </dl>
        )}
      </aside>
    </div>
  );
}

function Detail({ label, children }) {
  return <div className="border-b border-line pb-4"><dt className="mb-1.5 text-xs font-medium text-muted">{label}</dt><dd className="break-words text-ink">{children}</dd></div>;
}


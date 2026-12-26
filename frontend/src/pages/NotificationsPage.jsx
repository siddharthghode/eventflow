import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { useTenants } from "../auth/TenantContext.jsx";
import Icon from "../components/Icon.jsx";
import { Alert, Button, EmptyState, IconButton, PageHeader, Spinner } from "../components/UI.jsx";
import { NotificationDrawer, NotificationTable } from "../components/NotificationUI.jsx";
import { notificationApi } from "../services/api.js";

const filters = ["all", "pending", "processing", "delivered", "failed"];

export default function NotificationsPage() {
  const { activeTenant } = useTenants();
  const tenantId = activeTenant?.id;
  const [statusFilter, setStatusFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [reload, setReload] = useState(0);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    notificationApi.list({ tenantId, status: statusFilter, page }).then((result) => {
      if (active) setData(result);
    }).catch((requestError) => {
      if (active) setError(requestError.message || "Could not load notifications.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [tenantId, statusFilter, page, reload]);

  const visibleNotifications = useMemo(() => {
    const search = query.trim().toLowerCase();
    if (!search) return data?.results || [];
    return (data?.results || []).filter((item) => [item.id, item.recipient, item.subject].some((value) => value.toLowerCase().includes(search)));
  }, [data, query]);

  async function inspect(notification) {
    setDetail(null);
    setDetailError("");
    setDetailLoading(true);
    try {
      setDetail(await notificationApi.get(tenantId, notification.id));
    } catch (requestError) {
      setDetailError(requestError.message || "Could not load notification details.");
    } finally {
      setDetailLoading(false);
    }
  }

  const pageCount = Math.max(1, Math.ceil((data?.count || 0) / 20));
  const showEmpty = !loading && !error && visibleNotifications.length === 0;

  return (
    <>
      <PageHeader
        title="Notification history"
        description="Inspect requests, filter by delivery status, and view full notification payloads."
        actions={<Link className="inline-flex min-h-10 items-center gap-2 rounded-md bg-brand px-4 py-2 text-sm font-semibold text-brand-ink transition hover:brightness-110" to="/notifications/new"><Icon name="plus" size={17} /> Create notification</Link>}
      />

      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center">
        <label className="relative min-w-0 flex-1 sm:max-w-md">
          <span className="sr-only">Search current page</span>
          <Icon className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" name="search" size={17} />
          <input className="focus-ring min-h-10 w-full rounded-md border border-line bg-field pl-10 pr-3 text-sm text-ink placeholder:text-subtle" onChange={(event) => setQuery(event.target.value)} placeholder="Search this page by ID, recipient, or subject…" value={query} />
        </label>
        <label className="sr-only" htmlFor="notification-status">Filter by status</label>
        <select className="focus-ring min-h-10 rounded-md border border-line bg-panel px-3 text-sm text-ink" id="notification-status" onChange={(event) => { setStatusFilter(event.target.value); setPage(1); }} value={statusFilter}>
          {filters.map((filter) => <option key={filter} value={filter}>{filter === "all" ? "All statuses" : `${filter[0].toUpperCase()}${filter.slice(1)}`}</option>)}
        </select>
        {query && <IconButton label="Clear search" onClick={() => setQuery("")}><Icon name="close" size={16} /></IconButton>}
      </div>

      {error && <Alert className="mb-4">{error} <button className="ml-2 font-semibold underline" onClick={() => setReload((value) => value + 1)} type="button">Retry</button></Alert>}
      {loading ? <div className="rounded-lg border border-line bg-panel p-8"><Spinner label="Loading notifications" /></div> : showEmpty ? (
        data?.count === 0 && !query && statusFilter === "all" ? (
          <EmptyState title="No notifications yet" description="Create a request to populate this tenant’s notification history." icon="bell" action={<Link className="inline-flex min-h-10 items-center rounded-md bg-brand px-4 py-2 text-sm font-semibold text-brand-ink" to="/notifications/new">Create notification</Link>} />
        ) : (
          <EmptyState title="No notifications found" description="No records on this page match the current search and status filter." icon="search" action={<Button onClick={() => { setQuery(""); setStatusFilter("all"); setPage(1); }} variant="secondary">Clear filters</Button>} />
        )
      ) : (
        <>
          <NotificationTable notifications={visibleNotifications} onSelect={inspect} />
          <div className="mt-4 flex flex-col gap-3 text-sm text-muted sm:flex-row sm:items-center sm:justify-between">
            <span>Showing page {page} of {pageCount} · {data?.count || 0} notifications</span>
            <div className="flex items-center gap-2">
              <Button disabled={page <= 1} onClick={() => setPage((value) => value - 1)} variant="secondary">Previous</Button>
              <span className="min-w-14 text-center font-mono text-xs tabular-nums">{page} / {pageCount}</span>
              <Button disabled={page >= pageCount} onClick={() => setPage((value) => value + 1)} variant="secondary">Next</Button>
            </div>
          </div>
        </>
      )}
      <NotificationDrawer error={detailError} loading={detailLoading} notification={detail} onClose={() => { setDetail(null); setDetailError(""); }} />
    </>
  );
}

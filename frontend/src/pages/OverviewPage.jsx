import { useEffect, useState } from "react";
import { Link } from "react-router";
import { useTenants } from "../auth/TenantContext.jsx";
import Icon from "../components/Icon.jsx";
import { Alert, Button, Card, EmptyState, PageHeader, Spinner } from "../components/UI.jsx";
import { NotificationTable } from "../components/NotificationUI.jsx";
import { notificationApi } from "../services/api.js";

const statusCards = [
  { key: "total", label: "Total notifications", icon: "overview", tone: "text-brand" },
  { key: "pending", label: "Pending", icon: "clock", tone: "text-warning-ink" },
  { key: "processing", label: "Processing", icon: "loader", tone: "text-warning-ink" },
  { key: "delivered", label: "Delivered", icon: "check", tone: "text-success-ink" },
  { key: "failed", label: "Failed", icon: "error", tone: "text-error-ink" },
];

export default function OverviewPage() {
  const { activeTenant } = useTenants();
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const tenantId = activeTenant?.id;

  useEffect(() => {
    let active = true;
    if (!tenantId) return () => { active = false; };
    setLoading(true);
    setError("");
    Promise.all([
      notificationApi.list({ tenantId, page: 1 }),
      ...["pending", "processing", "delivered", "failed"].map((status) => notificationApi.list({ tenantId, status, page: 1 })),
    ]).then((responses) => {
      if (!active) return;
      setSummary({
        total: responses[0].count,
        pending: responses[1].count,
        processing: responses[2].count,
        delivered: responses[3].count,
        failed: responses[4].count,
        recent: responses[0].results.slice(0, 5),
      });
    }).catch((requestError) => {
      if (active) setError(requestError.message || "Could not load notification data.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [tenantId, reload]);

  return (
    <>
      <PageHeader
        title="Notification overview"
        description={`Delivery status summary for ${activeTenant?.name || "the active tenant"}.`}
        actions={<Link className="inline-flex min-h-10 items-center gap-2 rounded-md bg-brand px-4 py-2 text-sm font-semibold text-brand-ink transition hover:brightness-110" to="/notifications/new"><Icon name="plus" size={17} /> Create notification</Link>}
      />
      {error && <Alert className="mb-5">{error} <button className="ml-2 font-semibold underline" onClick={() => setReload((value) => value + 1)} type="button">Retry</button></Alert>}
      {loading ? <Spinner label="Loading notification summary" className="py-6" /> : summary && (
        <>
          <div className="mb-8 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
            {statusCards.map((card) => (
              <Card className="p-4" key={card.key}>
                <div className="flex items-center justify-between gap-3 text-sm text-muted">
                  <span>{card.label}</span>
                  <span className={`grid h-8 w-8 place-items-center rounded-md bg-panel-high ${card.tone}`}><Icon name={card.icon} size={16} /></span>
                </div>
                <div className="mt-3 font-display text-2xl font-semibold tabular-nums text-ink">{summary[card.key].toLocaleString()}</div>
              </Card>
            ))}
          </div>
          <div className="mb-3 flex items-center justify-between gap-3">
            <h2 className="font-display text-xl font-semibold">Recent notifications</h2>
            {summary.total > 0 && <Link className="focus-ring rounded text-sm font-medium text-muted hover:text-ink" to="/notifications">View all <span aria-hidden="true">→</span></Link>}
          </div>
          {summary.total === 0 ? (
            <EmptyState title="No notifications yet" description="Send a request to start tracking notification status for this tenant." icon="bell" action={<Link className="inline-flex min-h-10 items-center rounded-md bg-brand px-4 py-2 text-sm font-semibold text-brand-ink" to="/notifications/new">Create notification</Link>} />
          ) : <NotificationTable compact notifications={summary.recent} />}
        </>
      )}
    </>
  );
}

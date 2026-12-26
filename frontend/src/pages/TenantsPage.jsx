import { useState } from "react";
import Icon from "../components/Icon.jsx";
import { Alert, Button, Card, EmptyState, Field, Modal, PageHeader, Spinner } from "../components/UI.jsx";
import { useTenants } from "../auth/TenantContext.jsx";
import { formatDate, shortId } from "../utils.js";

export default function TenantsPage() {
  const { tenants, activeTenant, selectTenant, createTenant, refreshTenants, loading, error } = useTenants();
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setFormError("");
    if (!name.trim()) {
      setFormError("Enter a tenant name.");
      return;
    }
    setBusy(true);
    try {
      await createTenant(name.trim());
      setName("");
      setShowCreate(false);
    } catch (requestError) {
      setFormError(requestError.message || "Could not create tenant.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Tenant management"
        description="Switch between organizations and create a tenant for an isolated notification workspace."
        actions={<Button onClick={() => { setFormError(""); setShowCreate(true); }}><Icon name="plus" size={16} /> Create tenant</Button>}
      />
      {error && <Alert className="mb-4">{error} <button className="ml-2 font-semibold underline" onClick={() => refreshTenants().catch(() => {})} type="button">Retry</button></Alert>}
      {loading ? <Spinner className="py-10" label="Loading tenants" /> : tenants.length === 0 ? (
        <EmptyState title="No tenants yet" description="Create a tenant to start a separate workspace for notifications and API keys." icon="buildings" action={<Button onClick={() => setShowCreate(true)}><Icon name="plus" size={16} /> Create tenant</Button>} />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {tenants.map((tenant) => {
            const isActive = tenant.id === activeTenant?.id;
            return (
              <Card className={`flex min-h-52 flex-col p-5 transition-colors ${isActive ? "border-brand" : ""}`} key={tenant.id}>
                <div className="flex items-start justify-between gap-3">
                  <h2 className="font-display text-lg font-semibold text-ink">{tenant.name}</h2>
                  {isActive && <span className="inline-flex shrink-0 items-center gap-1 rounded bg-success-bg px-2 py-1 text-xs font-medium text-success-ink"><Icon name="check" size={13} /> Active</span>}
                </div>
                <p className="mt-2 font-mono text-xs text-muted" title={tenant.id}>{shortId(tenant.id, 12)}…</p>
                <p className="mt-3 text-xs text-muted">Created {formatDate(tenant.created_at)}</p>
                <div className="mt-auto flex justify-end border-t border-line pt-4">
                  <Button disabled={isActive} onClick={() => selectTenant(tenant.id)} variant="secondary">{isActive ? "Current tenant" : "Switch tenant"}</Button>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      {showCreate && (
        <Modal description="New tenants are created with your account as the owner." onClose={() => !busy && setShowCreate(false)} title="Create tenant">
          {formError && <Alert className="mb-4">{formError}</Alert>}
          <form className="space-y-5" onSubmit={submit}>
            <Field autoFocus label="Tenant name" name="tenant-name" onChange={(event) => setName(event.target.value)} placeholder="Acme Production" required value={name} />
            <div className="flex justify-end gap-2">
              <Button disabled={busy} onClick={() => setShowCreate(false)} variant="secondary">Cancel</Button>
              <Button loading={busy} type="submit">Create tenant</Button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}

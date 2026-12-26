import { useEffect, useState } from "react";
import { useTenants } from "../auth/TenantContext.jsx";
import Icon from "../components/Icon.jsx";
import { Alert, Button, Card, EmptyState, Field, IconButton, Modal, PageHeader, Spinner } from "../components/UI.jsx";
import { apiKeyApi } from "../services/api.js";
import { formatDate } from "../utils.js";

export default function ApiKeysPage() {
  const { activeTenant } = useTenants();
  const tenantId = activeTenant?.id;
  const [apiKeys, setApiKeys] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [createError, setCreateError] = useState("");
  const [busy, setBusy] = useState(false);
  const [issuedKey, setIssuedKey] = useState(null);
  const [copyState, setCopyState] = useState("");
  const [pendingRevoke, setPendingRevoke] = useState(null);
  const [revokeError, setRevokeError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    apiKeyApi.list(tenantId).then((result) => {
      if (active) setApiKeys(result);
    }).catch((requestError) => {
      if (active) setError(requestError.message || "Could not load API keys.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [tenantId, reload]);

  async function generate(event) {
    event.preventDefault();
    setCreateError("");
    if (!name.trim()) {
      setCreateError("Enter a name for this API key.");
      return;
    }
    setBusy(true);
    try {
      const response = await apiKeyApi.create(tenantId, name.trim());
      setIssuedKey(response);
      setCopyState("");
      setName("");
      setShowCreate(false);
      setReload((value) => value + 1);
    } catch (requestError) {
      setCreateError(requestError.message || "Could not generate API key.");
    } finally {
      setBusy(false);
    }
  }

  async function copyKey() {
    try {
      await navigator.clipboard.writeText(issuedKey.key);
      setCopyState("Copied to clipboard.");
    } catch {
      setCopyState("Clipboard access failed. Select and copy the key above.");
    }
  }

  async function revoke() {
    setBusy(true);
    setRevokeError("");
    try {
      await apiKeyApi.revoke(tenantId, pendingRevoke.id);
      setPendingRevoke(null);
      setReload((value) => value + 1);
    } catch (requestError) {
      setRevokeError(requestError.message || "Could not revoke this API key.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="API key management"
        description={`Create and revoke credentials for ${activeTenant?.name || "the active tenant"}. API key secrets are shown once.`}
        actions={<Button onClick={() => { setCreateError(""); setShowCreate(true); }}><Icon name="plus" size={16} /> Generate API key</Button>}
      />
      {error && <Alert className="mb-4">{error} <button className="ml-2 font-semibold underline" onClick={() => setReload((value) => value + 1)} type="button">Retry</button></Alert>}
      {loading ? <Spinner className="py-8" label="Loading API keys" /> : apiKeys.length === 0 ? (
        <EmptyState title="No API keys yet" description="Generate a key for a client that should submit notifications to this tenant." icon="key" action={<Button onClick={() => setShowCreate(true)}><Icon name="plus" size={16} /> Generate API key</Button>} />
      ) : (
        <Card className="overflow-hidden">
          <div className="scrollbar-thin overflow-x-auto">
            <table className="w-full min-w-[720px] border-collapse text-left text-sm">
              <thead className="bg-panel-low text-xs font-medium text-muted"><tr><th className="px-4 py-3">Key name</th><th className="px-4 py-3">Key prefix</th><th className="px-4 py-3">Created date</th><th className="px-4 py-3">Status</th><th className="px-4 py-3 text-right">Actions</th></tr></thead>
              <tbody>
                {apiKeys.map((apiKey) => (
                  <tr className="border-t border-line" key={apiKey.id}>
                    <td className="px-4 py-3 font-semibold text-ink">{apiKey.name}</td>
                    <td className="px-4 py-3 font-mono text-xs text-muted">ef_{apiKey.prefix}••••</td>
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-muted">{formatDate(apiKey.created_at)}</td>
                    <td className="px-4 py-3"><span className={`rounded px-2 py-1 text-xs ${apiKey.revoked_at ? "bg-panel-high text-muted" : "bg-success-bg text-success-ink"}`}>{apiKey.revoked_at ? "Revoked" : "Active"}</span></td>
                    <td className="px-4 py-3 text-right">
                      {!apiKey.revoked_at && <Button className="min-h-8 px-2.5 py-1 text-xs" onClick={() => { setRevokeError(""); setPendingRevoke(apiKey); }} variant="danger"><Icon name="trash" size={14} /> Revoke</Button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {showCreate && (
        <Modal description="The secret will be visible only once. Store it in your client’s secret manager." onClose={() => !busy && setShowCreate(false)} title="Generate API key">
          {createError && <Alert className="mb-4">{createError}</Alert>}
          <form className="space-y-5" onSubmit={generate}>
            <Field autoFocus label="Key name" name="key-name" onChange={(event) => setName(event.target.value)} placeholder="Production webhook client" required value={name} />
            <div className="flex justify-end gap-2"><Button disabled={busy} onClick={() => setShowCreate(false)} variant="secondary">Cancel</Button><Button loading={busy} type="submit">Generate key</Button></div>
          </form>
        </Modal>
      )}

      {issuedKey && (
        <Modal description="Copy this secret now. EventFlow does not keep a plaintext copy after this dialog closes." onClose={() => { setIssuedKey(null); setCopyState(""); }} title="New API key generated">
          <Alert className="mb-4" tone="warning">This key is displayed once. If you lose it, revoke it and generate another.</Alert>
          <div className="flex items-center gap-2 rounded-md border border-line bg-field p-2">
            <code className="min-w-0 flex-1 break-all font-mono text-xs text-ink">{issuedKey.key}</code>
            <IconButton label="Copy API key" onClick={copyKey}><Icon name="copy" size={16} /></IconButton>
          </div>
          {copyState && <p className="mt-2 text-xs text-muted" role="status">{copyState}</p>}
          <div className="mt-5 flex justify-end"><Button onClick={() => { setIssuedKey(null); setCopyState(""); }}>I copied the key</Button></div>
        </Modal>
      )}

      {pendingRevoke && (
        <Modal description={`Requests using “${pendingRevoke.name}” will be rejected after revocation.`} onClose={() => !busy && setPendingRevoke(null)} title="Revoke API key?">
          {revokeError && <Alert className="mb-4">{revokeError}</Alert>}
          <div className="flex justify-end gap-2"><Button disabled={busy} onClick={() => setPendingRevoke(null)} variant="secondary">Cancel</Button><Button loading={busy} onClick={revoke} variant="danger">Revoke key</Button></div>
        </Modal>
      )}
    </>
  );
}

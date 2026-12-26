import { useState } from "react";
import { Link } from "react-router";
import { useTenants } from "../auth/TenantContext.jsx";
import Icon from "../components/Icon.jsx";
import { Alert, Button, Card, Field, PageHeader, TextareaField } from "../components/UI.jsx";
import { notificationApi } from "../services/api.js";
import { createIdempotencyKey } from "../utils.js";

const emptyForm = () => ({ recipient: "", subject: "", message: "", idempotencyKey: createIdempotencyKey() });

export default function CreateNotificationPage() {
  const { activeTenant } = useTenants();
  const [form, setForm] = useState(emptyForm);
  const [fieldErrors, setFieldErrors] = useState({});
  const [error, setError] = useState("");
  const [created, setCreated] = useState(null);
  const [busy, setBusy] = useState(false);

  function update(field) {
    return (event) => setForm((current) => ({ ...current, [field]: event.target.value }));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setFieldErrors({});
    setCreated(null);
    setBusy(true);
    try {
      const notification = await notificationApi.create(activeTenant.id, form);
      setCreated(notification);
    } catch (requestError) {
      setError(requestError.message || "Could not create this notification.");
      if (requestError.payload && typeof requestError.payload === "object") {
        setFieldErrors(Object.fromEntries(Object.entries(requestError.payload).map(([key, value]) => [key, Array.isArray(value) ? value[0] : value])));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title="Create notification" description={`Create a pending request for ${activeTenant?.name || "the active tenant"}. Email delivery is not enabled in this phase.`} />
      <Card className="max-w-3xl p-5 sm:p-6">
        {created && <Alert className="mb-5" tone="success">Notification request saved with status <strong>{created.status}</strong>. <Link className="ml-1 underline" to={`/notifications`}>View notification history</Link></Alert>}
        {error && <Alert className="mb-5">{error}</Alert>}
        <form className="space-y-5" onSubmit={handleSubmit}>
          <Field autoComplete="email" error={fieldErrors.recipient} label="Recipient email" name="recipient" onChange={update("recipient")} placeholder="ops@example.test" required type="email" value={form.recipient} />
          <Field error={fieldErrors.subject} label="Subject" maxLength={255} name="subject" onChange={update("subject")} placeholder="Notification subject" required value={form.subject} />
          <TextareaField error={fieldErrors.message} label="Message" name="message" onChange={update("message")} placeholder="Enter the notification message…" required value={form.message} />
          <div>
            <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
              <label className="text-xs font-medium text-ink" htmlFor="idempotency-key">Idempotency key <span className="text-error-ink">required</span></label>
              <button className="focus-ring rounded text-xs font-medium text-brand hover:underline" onClick={() => setForm((current) => ({ ...current, idempotencyKey: createIdempotencyKey() }))} type="button">Generate new key</button>
            </div>
            <input aria-invalid={Boolean(fieldErrors["Idempotency-Key"])} className="focus-ring min-h-10 w-full rounded-md border border-line bg-field px-3 font-mono text-xs text-ink" id="idempotency-key" onChange={update("idempotencyKey")} required value={form.idempotencyKey} />
            <p className="mt-1.5 text-xs text-muted">Reuse this key when retrying the same request to avoid duplicate records.</p>
            {fieldErrors["Idempotency-Key"] && <p className="mt-1 text-xs text-error-ink">{fieldErrors["Idempotency-Key"]}</p>}
          </div>
          <div className="flex flex-col-reverse gap-2 border-t border-line pt-4 sm:flex-row sm:justify-end">
            <Link className="focus-ring inline-flex min-h-10 items-center justify-center rounded-md border border-line bg-panel-high px-4 py-2 text-sm font-medium text-ink hover:bg-panel" to="/notifications">Cancel</Link>
            <Button loading={busy} type="submit"><Icon name="send" size={16} /> Create notification</Button>
          </div>
        </form>
      </Card>
    </>
  );
}

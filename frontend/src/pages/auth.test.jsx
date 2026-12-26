import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext.jsx";
import { TenantProvider } from "../auth/TenantContext.jsx";
import App from "../App.jsx";
import LoginPage from "./LoginPage.jsx";
import RegisterPage from "./RegisterPage.jsx";

function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } });
}

function renderAuthPage(page) {
  return render(
    <MemoryRouter>
      <AuthProvider>{page}</AuthProvider>
    </MemoryRouter>,
  );
}

describe("authentication pages", () => {
  beforeEach(() => {
    sessionStorage.clear();
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => vi.unstubAllGlobals());

  it("submits the backend username/password contract for login", async () => {
    fetch.mockResolvedValueOnce(jsonResponse({ access: "access-token", refresh: "refresh-token" }));
    const user = userEvent.setup();
    renderAuthPage(<LoginPage />);

    await user.type(screen.getByLabelText("Username"), "alice");
    await user.type(screen.getByLabelText("Password"), "password-value");
    await user.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => expect(JSON.parse(sessionStorage.getItem("eventflow.session.v1"))).toMatchObject({ username: "alice", access: "access-token" }));
    expect(fetch.mock.calls[0][0]).toBe("/api/auth/token/");
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ username: "alice", password: "password-value" });
  });

  it("registers through Django and then obtains a JWT", async () => {
    fetch
      .mockResolvedValueOnce(jsonResponse({ id: 1, username: "alice_dev", email: "alice@example.test" }, 201))
      .mockResolvedValueOnce(jsonResponse({ access: "access-token", refresh: "refresh-token" }));
    const user = userEvent.setup();
    renderAuthPage(<RegisterPage />);

    await user.type(screen.getByLabelText("Username"), "alice_dev");
    await user.type(screen.getByLabelText("Work email"), "alice@example.test");
    await user.type(screen.getByLabelText("Password", { selector: "input" }), "a-long-local-password-583!");
    await user.type(screen.getByLabelText("Confirm password", { selector: "input" }), "a-long-local-password-583!");
    await user.click(screen.getByRole("button", { name: /create account/i }));

    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    expect(fetch.mock.calls[0][0]).toBe("/api/auth/register/");
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ username: "alice_dev", email: "alice@example.test", password: "a-long-local-password-583!" });
    expect(fetch.mock.calls[1][0]).toBe("/api/auth/token/");
  });

  it("validates confirmation before making a registration request", async () => {
    const user = userEvent.setup();
    renderAuthPage(<RegisterPage />);
    await user.type(screen.getByLabelText("Username"), "alice_dev");
    await user.type(screen.getByLabelText("Work email"), "alice@example.test");
    await user.type(screen.getByLabelText("Password", { selector: "input" }), "one-password");
    await user.type(screen.getByLabelText("Confirm password", { selector: "input" }), "another-password");
    await user.click(screen.getByRole("button", { name: /create account/i }));

    expect(await screen.findByText("Passwords do not match.")).toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("redirects unauthenticated routes to sign in", async () => {
    render(
      <MemoryRouter initialEntries={["/notifications"]}>
        <AuthProvider>
          <TenantProvider><App /></TenantProvider>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByRole("heading", { name: "Sign in to EventFlow" })).toBeInTheDocument();
  });
});

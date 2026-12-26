import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StatusBadge } from "./NotificationUI.jsx";

describe("StatusBadge", () => {
  it.each(["pending", "processing", "delivered", "failed"])("renders the %s state", (status) => {
    render(<StatusBadge status={status} />);
    expect(screen.getByText(status[0].toUpperCase() + status.slice(1))).toBeInTheDocument();
  });
});

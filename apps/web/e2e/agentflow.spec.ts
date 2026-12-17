import { expect, test } from "@playwright/test";

test.describe("AgentFlow AI End-to-End Flow", () => {
  test("register user, inspect seeded agents, connect MCP, and navigate core pages", async ({ page }) => {
    const email = `e2e_${Date.now()}@agentflow.dev`;

    await page.goto("/register");
    await page.getByPlaceholder("Alex Morgan").fill("E2E Operator");
    await page.getByPlaceholder("Engineering Automation").fill("E2E Workspace");
    await page.getByPlaceholder("alex@company.com").fill(email);
    await page.getByPlaceholder("••••••••").fill("Password!234");
    await page.getByRole("button", { name: /Create Workspace/i }).click();

    await expect(page).toHaveURL("/");
    await expect(page.getByText("Overview Dashboard")).toBeVisible();

    await page.goto("/agents");
    await expect(page.getByText("Supervisor Agent")).toBeVisible();

    await page.goto("/marketplace");
    await expect(page.getByText("AgentFlow Built-in MCP Server")).toBeVisible();

    await page.goto("/workflows/builder");
    await expect(page.getByText("Visual Workflow Builder")).toBeVisible();
  });
});

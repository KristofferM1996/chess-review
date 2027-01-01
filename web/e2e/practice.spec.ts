import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import type { PracticePuzzle, PuzzleDataset } from "../src/types";

const dataset = JSON.parse(
  readFileSync(new URL("../public/puzzles.json", import.meta.url), "utf-8")
) as PuzzleDataset;
const [first] = dataset.puzzles;

function square(page: Page, name: string) {
  return page.locator(`[data-square="${name}"]`);
}

/** Moves a piece by pressing, moving and letting go, like a mouse or a finger. */
async function drag(page: Page, uci: string): Promise<void> {
  const from = (await square(page, uci.slice(0, 2)).boundingBox())!;
  const to = (await square(page, uci.slice(2, 4)).boundingBox())!;
  const start = { x: from.x + from.width / 2, y: from.y + from.height / 2 };
  const end = { x: to.x + to.width / 2, y: to.y + to.height / 2 };
  if (!test.info().project.use.hasTouch) {
    await page.mouse.move(start.x, start.y);
    await page.mouse.down();
    await page.mouse.move(end.x, end.y, { steps: 5 });
    await page.mouse.up();
    return;
  }
  const touch = await page.context().newCDPSession(page);
  await touch.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [start] });
  for (let i = 1; i <= 5; i++) {
    const x = start.x + ((end.x - start.x) * i) / 5;
    const y = start.y + ((end.y - start.y) * i) / 5;
    await touch.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y }] });
  }
  await touch.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
}

async function choosePromotion(page: Page, uci: string): Promise<void> {
  const names: Record<string, string> = { q: "Queen", r: "Rook", b: "Bishop", n: "Knight" };
  if (uci.length === 5) {
    await page.getByRole("button", { name: `Promote to ${names[uci[4]]}` }).click();
  }
}

async function solve(page: Page, puzzle: PracticePuzzle): Promise<void> {
  await square(page, puzzle.bestMoveUci.slice(0, 2)).click();
  await square(page, puzzle.bestMoveUci.slice(2, 4)).click();
  await choosePromotion(page, puzzle.bestMoveUci);
}

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(square(page, "a1")).toBeVisible();
});

test("opens at the top with the whole board inside the screen width", async ({ page }) => {
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
  const width = page.viewportSize()!.width;
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  const board = (await page.locator(".chess-board").boundingBox())!;
  expect(board.x).toBeGreaterThanOrEqual(0);
  expect(board.x + board.width).toBeLessThanOrEqual(width);
});

test("a piece can be dragged, and progress is still there after a reload", async ({ page }) => {
  await square(page, "a1").scrollIntoViewIfNeeded();
  await drag(page, first.mistakeUci);
  await choosePromotion(page, first.mistakeUci);
  await expect(page.getByText("That was the actual game mistake")).toBeVisible();

  await page.getByRole("button", { name: "Try again" }).click();
  await drag(page, first.bestMoveUci);
  await choosePromotion(page, first.bestMoveUci);
  await expect(page.getByText(`Correct — ${first.bestMoveSan}!`)).toBeVisible();

  await page.reload();
  const summary = page.getByLabel("Practice session summary");
  await expect(summary.getByText(`1 / ${dataset.puzzleCount}`)).toBeVisible();
  await expect(summary.getByText("0%")).toBeVisible();
});

test("all puzzles can be solved one after another", async ({ page }) => {
  for (const puzzle of dataset.puzzles) {
    await solve(page, puzzle);
    await expect(page.getByText(`Correct — ${puzzle.bestMoveSan}!`)).toBeVisible();
    await page.getByRole("button", { name: "Next puzzle" }).click();
  }
  const summary = page.getByLabel("Practice session summary");
  const count = dataset.puzzleCount;
  await expect(summary.getByText(`${count} / ${count}`)).toBeVisible();
  await expect(summary.getByText("100%")).toBeVisible();
});

test("a solved puzzle comes back when it is time to repeat it", async ({ page }) => {
  await solve(page, first);
  await page.getByLabel("To repeat (0)").check();
  await expect(page.getByText("Nothing to repeat right now")).toBeVisible();

  await page.evaluate(() => {
    const key = "chess-review-practice-progress-v3";
    const state = JSON.parse(localStorage.getItem(key)!);
    Object.values<{ dueAt: number }>(state.entries).forEach((entry) => (entry.dueAt = 1));
    localStorage.setItem(key, JSON.stringify(state));
  });
  await page.reload();
  await page.getByLabel("To repeat (1)").check();
  await expect(page.getByText("1 puzzle", { exact: true })).toBeVisible();
});

test("the page can be used with only the keyboard", async ({ page }) => {
  await page.keyboard.press("h");
  await expect(page.getByText("look at the highlighted piece on")).toBeVisible();
  await page.keyboard.press("r");
  await square(page, first.bestMoveUci.slice(0, 2)).focus();
  await page.keyboard.press("Enter");
  await square(page, first.bestMoveUci.slice(2, 4)).focus();
  await page.keyboard.press("Space");
  await expect(page.getByText(`Correct — ${first.bestMoveSan}!`)).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page.getByText(`#2 / ${dataset.puzzleCount}`)).toBeVisible();
});

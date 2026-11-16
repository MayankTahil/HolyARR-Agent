import assert from "node:assert/strict";
import { mkdtemp, writeFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { applyResponseInstructions } from "../pi/response-style.ts";

const folder = await mkdtemp(join(tmpdir(), "agent-response-prompt-"));
const file = join(folder, "preferences.txt");
try {
  await writeFile(file, "Current preference: keep it casual.", {mode: 0o600});
  const base = "Core rules and trusted project instructions.\nRemembered preferences: be detailed.";
  const result = await applyResponseInstructions(base, file);
  assert.equal(result, base + "\n\nCurrent preference: keep it casual.");
  assert.equal(await applyResponseInstructions(base), base);
  await writeFile(file, "A revised preference: be formal.");
  assert.equal(await applyResponseInstructions(base, file), base + "\n\nA revised preference: be formal.");
  await assert.rejects(applyResponseInstructions(base, join(folder, "missing.txt")));
  console.log("Conversational prompt preserves existing context; replacing and clearing take effect.");
} finally {
  await rm(folder, {recursive: true, force: true});
}

import { readFile } from "node:fs/promises";

/** Keep Pi's resolved context intact; a cleared prompt adds nothing. */
export async function applyResponseInstructions(systemPrompt: string, file?: string): Promise<string> {
  return file ? systemPrompt + "\n\n" + await readFile(file, "utf8") : systemPrompt;
}

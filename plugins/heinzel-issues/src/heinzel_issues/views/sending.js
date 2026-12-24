// What is sent with a report: the text, its kind, and at most one file as text. No React, no DOM.
export const MAX_FILE_BYTES = 2 * 1024 * 1024;

// The same words as `guessed_kind` in `_schema.py`: question 2 is preselected from what the person typed.
const WRONG = /\b(bug|broken|break[s]?|crash\w*|error\w*|fail\w*|wrong|cannot|can't|can not|doesn't|does not|don't|won't|isn't|not work\w*|stuck|free(?:ze|zes|zing)|frozen|hang[s]?|missing|lose[s]?|lost|disappear\w*)\b/i;

/** Question 2 preselected from the text: `bug` when it sounds like something is wrong, else `feature`. */
export function guessKind(text) {
  return WRONG.test(text || "") ? "bug" : "feature";
}

/** Question 3 for a bug, "Can you still use it?", as the `usable` the server takes. */
export const USABLE = [["no", "Not at all"], ["workaround", "With a workaround"], ["looks", "It only looks wrong"]];

/** What the `send` action sends: the text, the kind (chosen or preselected) and, for a bug, the answer to question 3. */
export function sendValues(text, chosen, usable) {
  const kind = chosen || guessKind(text);
  return { text, kind, ...(kind === "bug" && usable ? { usable } : {}) };
}

/** A chosen file as the `send` action takes it: its name and base64 content. Refuses one over 2 MiB. */
export async function encodeFile(file) {
  if (file.size > MAX_FILE_BYTES) throw new Error(`${file.name} is larger than 2 MiB.`);
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let start = 0; start < bytes.length; start += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(start, start + 0x8000));
  }
  return { file_name: file.name, file_data: btoa(binary) };
}

/** Whether this Heinzel shows a long form value shortened in its confirmation, so a file can be sent from here. */
export function takesFiles(sdk) {
  return Array.isArray(sdk.features) && sdk.features.includes("form-long-values");
}

import { readFileSync } from "node:fs";
import { webcrypto } from "node:crypto";
import { apply, newEvent, scores, standings, visible } from "./chess.mjs";

globalThis.crypto ??= webcrypto;
const { operation, event, action, user } = JSON.parse(readFileSync(0, "utf8"));
try {
  let value;
  if (operation === "create") {
    if (!user) throw Error("Sign in to create a tournament.");
    value = newEvent(action, user);
  } else if (operation === "change") {
    value = apply(event, action, user);
  } else if (operation === "view") {
    const view = visible(event, user);
    const results = Object.keys(scores).filter(score => !["Bye", "Rest"].includes(score));
    value = { ...view, standings: standings(view), results };
  } else {
    throw Error("Unknown operation.");
  }
  process.stdout.write(JSON.stringify({ value }));
} catch (error) {
  process.stdout.write(JSON.stringify({ error: error.message }));
}

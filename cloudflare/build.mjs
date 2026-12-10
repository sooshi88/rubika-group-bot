// Copy the shared bot code into the Worker bundle before wrangler builds it.
//
// The Worker project root is cloudflare/, so `app/` (one level up) is outside
// the bundle. This script copies it to src/app and skips the copy when the
// source did not change, which keeps `wrangler dev` from rebuilding in a loop.

import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

const source = path.resolve("..", "app");
const target = path.resolve("src", "app");
const marker = path.join(target, ".source-hash");

function digest(dir) {
  const hash = createHash("sha256");
  const walk = (current) => {
    const entries = fs
      .readdirSync(current, { withFileTypes: true })
      .sort((a, b) => a.name.localeCompare(b.name));
    for (const entry of entries) {
      if (entry.name === "__pycache__") continue;
      const full = path.join(current, entry.name);
      if (entry.isDirectory()) {
        walk(full);
      } else {
        hash.update(path.relative(source, full));
        hash.update(fs.readFileSync(full));
      }
    }
  };
  walk(dir);
  return hash.digest("hex");
}

const expected = digest(source);
try {
  if (fs.readFileSync(marker, "utf8").trim() === expected) process.exit(0);
} catch {
  // No marker yet: copy below.
}

fs.rmSync(target, { recursive: true, force: true });
fs.cpSync(source, target, {
  recursive: true,
  filter: (file) => !file.includes("__pycache__"),
});
fs.writeFileSync(marker, `${expected}\n`);
console.log("copied app/ into src/app");

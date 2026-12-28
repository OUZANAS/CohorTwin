import { copyFileSync } from "node:fs";

// Only browser assets may enter the public directory. Workspace HTML requires a session.
for (const asset of ["brand.svg", "style.css", "app.js", "ask.js", "ask.css"]) {
  copyFileSync("cohortwin/web/" + asset, "public/" + asset);
}

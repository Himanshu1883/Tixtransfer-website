import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const frontend = fileURLToPath(new URL(".", import.meta.url));
const root = existsSync(resolve(frontend, "node_modules/next/package.json"))
  ? frontend
  : resolve(frontend, "..");

export default { turbopack: { root } };

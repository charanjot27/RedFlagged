// ESM entry: import { protect } from "@redflagged/shield";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const shield = require("./src/index.js");

export const { DataLeakBlocked, isActive, protect, protectFromEnv } = shield;
export const { scanText, scanRequest } = require("./src/detectors.js");
export default shield;

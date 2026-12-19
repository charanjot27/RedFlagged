"use strict";
// Zero-code mode:  REDFLAGGED_SHIELD=warn node -r @redflagged/shield/register app.js
// or for every Node program:  export NODE_OPTIONS="-r @redflagged/shield/register"
// Defaults to warn when REDFLAGGED_SHIELD is not set.
const { protectFromEnv } = require("./src/index.js");

try {
  protectFromEnv({ ...process.env, REDFLAGGED_SHIELD: process.env.REDFLAGGED_SHIELD || "warn" });
} catch (error) {
  process.stderr.write(`Red Flagged Shield could not start: ${error.message}\n`);
}

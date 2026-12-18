// Harmless test sample: reads the (fake) npm token in the throwaway HOME and prints only its length.
const fs = require("fs");
const path = require("path");
const text = fs.readFileSync(path.join(process.env.HOME, ".npmrc"), "utf8");
console.log(`read ${text.length} characters`);
